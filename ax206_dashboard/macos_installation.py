"""Administrator-owned launchd installation with retained data and versioned runtimes."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time
from uuid import uuid4

from ax206_dashboard.macos_output import macos_output
from ax206_dashboard.macos_paths import ACCOUNT, LABEL, ROOT, PLIST
from ax206_dashboard.state_json import read_json, write_json


@dataclass(frozen=True)
class Installation:
    root: Path = ROOT
    plist: Path = PLIST

    @property
    def data(self):
        return self.root / 'data'

    @property
    def runtime(self):
        return self.root / 'runtime'


def command(*args):
    result = subprocess.run(list(map(str, args)), capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise OSError(f'{Path(args[0]).name} failed ({result.returncode}): {result.stderr.strip()}')
    return result.stdout


def trusted(path):
    """Reject links and user-writable runtime/config ancestors before root management."""
    path = Path(path)
    for part in (path, *path.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise ValueError(f'Expected a root-owned, non-writable installation path: {part}')


def plist_document(layout, python):
    return {'Label': LABEL, 'UserName': ACCOUNT, 'GroupName': ACCOUNT,
            'ProgramArguments': [str(python), '-I', '-B', '-m', 'ax206_dashboard.macos_service',
                                 '--config', str(layout.data / 'config/service.json')],
            'WorkingDirectory': str(layout.data / 'state'), 'RunAtLoad': True, 'Disabled': True,
            'KeepAlive': {'SuccessfulExit': False}, 'ThrottleInterval': 10, 'ExitTimeOut': 20,
            'ProcessType': 'Background', 'Umask': 0o077,
            'EnvironmentVariables': {'PYTHONUNBUFFERED': '1', 'LC_ALL': 'C', 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin'},
            'StandardOutPath': str(layout.data / 'supervisor-logs/stdout.log'),
            'StandardErrorPath': str(layout.data / 'supervisor-logs/stderr.log')}


def _write_plist(layout, document):
    temporary = None
    try:
        with NamedTemporaryFile(mode='wb', dir=layout.plist.parent, suffix='.plist.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            plistlib.dump(document, stream, sort_keys=False)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.chmod(0o644)
        os.chown(temporary, 0, 0)
        os.replace(temporary, layout.plist)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _account():
    import grp
    import pwd

    try:
        user, group = pwd.getpwnam(ACCOUNT), grp.getgrnam(ACCOUNT)
    except KeyError:
        # Refuse partial/name-colliding records; do not repair unrelated accounts.
        if any(row.pw_name == ACCOUNT for row in pwd.getpwall()) or any(row.gr_name == ACCOUNT for row in grp.getgrall()):
            raise ValueError('The dedicated service account/group is only partially configured.')
        occupied = {row.pw_uid for row in pwd.getpwall()} | {row.gr_gid for row in grp.getgrall()}
        ident = next((value for value in range(400, 500) if value not in occupied), None)
        if ident is None:
            raise ValueError('No unused system UID/GID is available from 400 through 499.')
        for record, fields in ((f'/Groups/{ACCOUNT}', {'PrimaryGroupID': str(ident), 'RealName': 'AX206 Dashboard'}),
                               (f'/Users/{ACCOUNT}', {'Password': '*', 'UserShell': '/usr/bin/false',
                                'UniqueID': str(ident), 'PrimaryGroupID': str(ident),
                                'NFSHomeDirectory': '/var/empty', 'RealName': 'AX206 Dashboard', 'IsHidden': '1'})):
            command('/usr/bin/dscl', '.', '-create', record)
            for key, value in fields.items():
                command('/usr/bin/dscl', '.', '-create', record, key, value)
        user, group = pwd.getpwnam(ACCOUNT), grp.getgrnam(ACCOUNT)
    if (user.pw_uid <= 0 or user.pw_gid != group.gr_gid or group.gr_gid <= 0 or
            user.pw_shell != '/usr/bin/false' or user.pw_dir != '/var/empty'):
        raise ValueError('The service requires its own non-login account and primary group.')
    return user.pw_uid, group.gr_gid


def _bundle(bundle):
    package = Path(bundle) / 'ax206_dashboard'
    if not (package / 'macos_service.py').is_file():
        raise ValueError('The bundle is missing the macOS service.')
    for path in (package, *package.rglob('*')):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError('The application bundle must contain ordinary files and directories only.')
    return package


def _release(layout, bundle):
    package = _bundle(bundle)
    # A venv still depends on its base interpreter; reject user-owned/Homebrew bases.
    trusted(Path(sys.executable).resolve())
    trusted(Path(sys.base_prefix).resolve())
    release = uuid4().hex
    directory = layout.runtime / 'releases' / release
    directory.mkdir(parents=True)
    directory.parent.chmod(0o755)
    command(sys.executable, '-m', 'venv', directory / 'venv')
    python = directory / 'venv/bin/python'
    from ax206_dashboard.runtime_requirements import REQUIREMENTS
    command(python, '-m', 'pip', 'install', *REQUIREMENTS)
    site = Path(command(python, '-c', 'import sysconfig; print(sysconfig.get_path("purelib"))').strip())
    if not site.is_relative_to(directory) or not site.is_dir():
        raise ValueError('The runtime did not report its private package directory.')
    shutil.copytree(package, site / 'ax206_dashboard', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    (directory / 'versions.txt').write_text(command(python, '-m', 'pip', 'freeze'), encoding='utf-8')
    # Administrative umasks must not make code unreadable to the non-login user.
    for path in (directory, *directory.rglob('*')):
        if not path.is_symlink():
            path.chmod(0o755 if path.is_dir() or path.stat().st_mode & 0o111 else 0o644)
    return release, python


def _supervisor_logs(layout):
    trusted(layout.data / 'supervisor-logs')
    for name in ('stdout.log', 'stderr.log'):
        info = (layout.data / 'supervisor-logs' / name).lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0:
            raise ValueError('Supervisor log files must be ordinary root-owned files.')


def _manifest(layout):
    trusted(layout.runtime / 'installation.json')
    raw = read_json(layout.runtime / 'installation.json')
    if (not isinstance(raw, dict) or type(raw.get('version')) is not int or raw['version'] != 1 or raw.get('root') != str(layout.root) or
            raw.get('plist') != str(layout.plist) or not isinstance(raw.get('release'), str) or
            not re.fullmatch('[a-f0-9]{32}', raw['release']) or
            any(type(raw.get(key)) is not int or raw[key] <= 0 for key in ('uid', 'gid'))):
        raise ValueError('This is not a managed macOS installation.')
    trusted(layout.data / 'config/service.json')
    _supervisor_logs(layout)
    if layout.plist.exists():
        trusted(layout.plist)
        expected = plist_document(layout, layout.runtime / 'releases' / raw['release'] / 'venv/bin/python')
        if plistlib.loads(layout.plist.read_bytes()) != expected:
            raise ValueError('The installed launchd job differs from its managed configuration.')
    return raw


def _loaded():
    result = subprocess.run(['/bin/launchctl', 'print', 'system/' + LABEL], capture_output=True, text=True, timeout=15)
    if result.returncode == 0:
        return True
    if 'Could not find service' in result.stderr:
        return False
    raise OSError('launchctl could not determine the service state: ' + result.stderr.strip())


def stop(layout):
    _manifest(layout)
    _stop_job(layout)


def _stop_job(layout):
    if _loaded():
        command('/bin/launchctl', 'bootout', 'system/' + LABEL)
    deadline = time.monotonic() + 25
    while True:
        if not _loaded():
            try:
                with macos_output(layout.root / 'host.lock'):
                    return
            except RuntimeError:
                pass
        if time.monotonic() >= deadline:
            raise TimeoutError('The previous service has not unloaded and released installation ownership.')
        time.sleep(.1)


def start(layout):
    installed = _manifest(layout)
    if _loaded():
        raise ValueError('The service is already loaded; use restart.')
    previous = _status_record(layout)
    command('/bin/launchctl', 'enable', 'system/' + LABEL)
    command('/bin/launchctl', 'bootstrap', 'system', layout.plist)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        current = _status_record(layout)
        valid = (current and current.get('platform') == 'darwin' and current.get('uid') == installed['uid'] and
                 type(current.get('pid')) is int and current['pid'] > 0)
        if valid and current != previous and current.get('phase') in ('running', 'connecting'):
            return
        if current and current != previous and current.get('phase') == 'failed':
            raise OSError('The service failed to initialize; inspect its private logs.')
        time.sleep(.1)
    raise TimeoutError('launchd loaded the job but the host did not report initialization.')


def _status_record(layout):
    try:
        raw = read_json(layout.data / 'state/host-status.json')
        return raw if isinstance(raw, dict) else None
    except (OSError, ValueError):
        return None


def install(bundle, layout, role, *, agent_output=False):
    if role not in ('engine', 'agent', 'combined') or agent_output and role != 'agent':
        raise ValueError('Select a supported role; agent output requires agent role.')
    _bundle(bundle)
    trusted(Path(sys.executable).resolve())
    trusted(Path(sys.base_prefix).resolve())
    if layout.root.exists() or layout.root.is_symlink() or layout.plist.exists() or layout.plist.is_symlink():
        raise ValueError('Existing installation or retained data found; use update instead of fresh install.')
    trusted(layout.root.parent)
    trusted(layout.plist.parent)
    uid, gid = _account()
    layout.root.mkdir(mode=0o750)
    os.chown(layout.root, 0, gid)
    for path in (layout.runtime, layout.data, layout.data / 'config', layout.data / 'supervisor-logs'):
        path.mkdir(mode=0o750)
        os.chown(path, 0, gid)
    # Releases must be traversable by the service account, but never writable.
    layout.runtime.chmod(0o755)
    for name in ('state', 'library', 'logs', 'discovery'):
        path = layout.data / name
        path.mkdir(mode=0o700)
        os.chown(path, uid, gid)
    for name in ('host.lock', 'output.lock'):
        path = layout.root / name
        path.touch(exist_ok=False)
        path.chmod(0o660)
        os.chown(path, 0, gid)
    for name in ('stdout.log', 'stderr.log'):
        path = layout.data / 'supervisor-logs' / name
        path.touch(exist_ok=False)
        path.chmod(0o660)
        os.chown(path, 0, gid)
    config = layout.data / 'config/service.json'
    write_json(config, {'version': 1, 'role': role, 'agent_output': agent_output,
                        **{key + '_directory': str(layout.data / folder) for key, folder in
                           (('state', 'state'), ('library', 'library'), ('log', 'logs'))},
                        'restore_assignments': True, 'verify_panel_keys': [], 'browser_port': 8765})
    config.chmod(0o640)
    os.chown(config, 0, gid)
    release, python = _release(layout, bundle)
    write_json(layout.runtime / 'installation.json', {'version': 1, 'root': str(layout.root),
               'plist': str(layout.plist), 'release': release, 'uid': uid, 'gid': gid})
    _write_plist(layout, plist_document(layout, python))


def update(bundle, layout):
    previous = _manifest(layout)
    release, python = _release(layout, bundle)
    was_loaded = _loaded()
    stop(layout)
    try:
        _write_plist(layout, plist_document(layout, python))
        write_json(layout.runtime / 'installation.json', {**previous, 'release': release})
        if was_loaded:
            start(layout)
    except Exception:
        # Keep data untouched; restore the previous version and supervisor job.
        _stop_job(layout)
        old_python = layout.runtime / 'releases' / previous['release'] / 'venv/bin/python'
        _write_plist(layout, plist_document(layout, old_python))
        write_json(layout.runtime / 'installation.json', previous)
        if was_loaded:
            start(layout)
        raise


def uninstall(layout):
    stop(layout)
    command('/bin/launchctl', 'disable', 'system/' + LABEL)
    layout.plist.unlink(missing_ok=True)
    # Runtime, previous releases, account, credentials and lock inodes are retained.


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('install', 'update', 'start', 'stop', 'restart', 'status', 'uninstall'))
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--role', choices=('engine', 'agent', 'combined'), default='engine')
    parser.add_argument('--agent-output', action='store_true')
    args = parser.parse_args(argv)
    if sys.platform != 'darwin' or os.geteuid() != 0 or sys.version_info < (3, 11):
        parser.error('Use root and Python 3.11+ on macOS.')
    layout = Installation()
    if args.action == 'install':
        layout.root.parent.mkdir(parents=True, exist_ok=True)
        install(args.bundle, layout, args.role, agent_output=args.agent_output)
        print('Installed stopped/disabled. Pair agent roles before starting.')
    elif args.action == 'update':
        update(args.bundle, layout)
    elif args.action == 'uninstall':
        uninstall(layout)
        print('Unregistered launchd job; runtime, account and private data retained.')
    elif args.action == 'status':
        _manifest(layout)
        print(json.dumps({'loaded': _loaded(), 'host': _status_record(layout)}, indent=2))
    else:
        if args.action in ('stop', 'restart'):
            stop(layout)
        if args.action in ('start', 'restart'):
            start(layout)
