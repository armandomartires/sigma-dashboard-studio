"""Root-run Linux venv replacement with unchanged systemd registration."""

import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys
from uuid import uuid4

from ax206_dashboard.integrity import ordinary, verify
from ax206_dashboard.posix_permissions import protect_runtime
from ax206_dashboard.release import CONTRACTS, check
from ax206_dashboard.runtime_requirements import REQUIREMENTS
from ax206_dashboard.service_data import read_json


def command(*args):
    return subprocess.run(list(map(str, args)), check=True, capture_output=True, text=True, timeout=180).stdout.strip()


class LinuxUpdate:
    platform = 'Linux'
    runtime = Path('/opt/ax206-dashboard/venv')
    data = Path('/var/lib/ax206-dashboard')
    history = Path('/var/lib/.ax206-updates')
    runtime_history = Path('/opt/.ax206-runtime-updates')
    unit = Path('/etc/systemd/system/ax206-dashboard.service')

    def field(self, name):
        return command('systemctl', 'show', 'ax206-dashboard', '-p', name, '--value')

    def guard(self, *, recovery=False):
        if sys.platform != 'linux' or os.geteuid() != 0:
            raise PermissionError('Linux package management requires root.')
        if Path(sys.executable).absolute().is_relative_to(self.runtime):
            raise ValueError('Run management from the separate source bundle with system Python.')
        for root in (self.runtime, self.data / 'config', self.unit):
            if recovery and root != self.unit and not root.exists():
                root = root.parent
            for part in (root, *root.parents):
                info = ordinary(part)
                if info.st_uid != 0 or info.st_mode & 0o022:
                    raise ValueError('The managed runtime/configuration must be root-owned and non-writable.')
        expected = f'ExecStart={self.runtime}/bin/python -I -B -m ax206_dashboard.linux_service --config {self.data}/config/service.json'
        if (expected not in self.unit.read_text().splitlines() or self.field('DropInPaths')
                or self.field('FragmentPath') != str(self.unit) or self.field('User') != 'ax206-dashboard'
                or self.field('ActiveState') not in ('active', 'inactive', 'failed')):
            raise ValueError('The systemd registration does not match the managed installation.')
        self.account = pwd.getpwnam('ax206-dashboard')

    def secure(self, path, *, new=False):
        for part in (path, *path.parents):
            if part.exists() or part.is_symlink():
                info = ordinary(part)
                if info.st_uid != 0 or info.st_mode & 0o022:
                    raise ValueError('Update history must be below root-owned, non-writable directories.')
        path.mkdir(mode=0o700, parents=True, exist_ok=not new)
        path.chmod(0o700)

    def running(self):
        return self.field('ActiveState') == 'active'

    def stop(self):
        command('systemctl', 'stop', 'ax206-dashboard')
        if self.field('ActiveState') not in ('inactive', 'failed'):
            raise ValueError('The service did not stop; refusing runtime replacement.')

    def start(self):
        reset = subprocess.run(['systemctl', 'reset-failed', 'ax206-dashboard'],
                               capture_output=True, text=True, timeout=30)
        if reset.returncode:
            # systemd may garbage-collect a disabled inactive unit between calls.
            # Loading its verified unit afresh is safe; a failed/unloadable unit
            # still requires a successful reset before recovery startup.
            if self.field('LoadState') != 'loaded' or self.field('ActiveState') != 'inactive':
                reset.check_returncode()
        command('systemctl', 'start', 'ax206-dashboard')

    def prepare(self, package, workspace, wheelhouse):
        release = check(package)
        if release['kind'] != 'linux-source' or release['source_dirty']:
            raise ValueError('Select a verified clean Linux source bundle.')
        if release.get('contracts') != CONTRACTS:
            raise ValueError('The package requires an unsupported data/protocol contract.')
        expected = {name[len('ax206_dashboard/'):]: value for name, value in release['files'].items()
                    if name.startswith('ax206_dashboard/')}
        shutil.copytree(package / 'ax206_dashboard', workspace / 'application')
        verify(workspace / 'application', expected)
        version_code = 'import sys; print(sys.version_info[:2])'
        self.base_python = Path(sys._base_executable).resolve()
        if command(self.runtime / 'bin/python', '-I', '-B', '-c', version_code) != command(self.base_python, '-I', '-B', '-c', version_code):
            raise ValueError('System Python and the installed runtime must use the same major/minor version.')
        options = [] if wheelhouse is None else ['--no-index', '--find-links', str(wheelhouse.resolve(strict=True))]
        command(self.runtime / 'bin/python', '-I', '-B', '-m', 'pip', 'download', '--only-binary=:all:',
                '--dest', workspace / 'wheels', *options, *REQUIREMENTS)
        return release

    def promote(self, workspace):
        ordinary(self.runtime)
        self.runtime.rename(workspace / 'previous')
        command(self.base_python, '-I', '-B', '-m', 'venv', self.runtime)
        python = self.runtime / 'bin/python'
        command(python, '-I', '-B', '-m', 'pip', 'install', '--no-index', '--find-links', workspace / 'wheels', *REQUIREMENTS)
        site = Path(command(python, '-I', '-B', '-c', 'import sysconfig; print(sysconfig.get_path("purelib"))'))
        shutil.copytree(workspace / 'application', site / 'ax206_dashboard')
        protect_runtime(self.runtime)

    def restore_runtime(self, workspace):
        previous = workspace / 'previous'
        if previous.exists():
            ordinary(previous)
            if self.runtime.exists():
                ordinary(self.runtime)
                self.runtime.rename(workspace / ('failed-' + uuid4().hex))
            previous.rename(self.runtime)

    def permissions(self):
        for name in ('config', 'state', 'library', 'logs', 'discovery'):
            root = self.data / name
            for path in (root, *root.rglob('*')):
                ordinary(path)
                owner = 0 if name == 'config' else self.account.pw_uid
                os.chown(path, owner, self.account.pw_gid)
                path.chmod(0o750 if path.is_dir() else 0o640 if name == 'config' else 0o600)

    def ready(self, identity):
        pid = int(self.field('MainPID'))
        if not self.running() or pid <= 0 or read_json(self.data / 'state/agent-identity.json') != identity:
            raise ValueError('The updated service did not retain its running identity.')
        uid = int(next(row for row in Path(f'/proc/{pid}/status').read_text().splitlines() if row.startswith('Uid:')).split()[1])
        if uid != self.account.pw_uid:
            raise ValueError('The service is running as the wrong account.')
        if read_json(self.data / 'config/service.json')['role'] != 'agent':
            report = read_json(self.data / 'state/service-verification.json')
            if (report['phase'] != 'running' or not report['read_write_check']
                    or read_json(self.data / 'discovery/browser.json')['pid'] != pid):
                raise ValueError('The updated engine did not publish current readiness.')
