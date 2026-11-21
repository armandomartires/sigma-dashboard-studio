"""Isolated real-systemd runtime upgrade/rollback; existing Linux services stay untouched."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import pwd
import shutil
import socket
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ax206_dashboard.assignments import Assignments
from ax206_dashboard.compatibility import local_agent_id
from ax206_dashboard.integrity import inventory
from ax206_dashboard.release import check
from ax206_dashboard.runtime_requirements import REQUIREMENTS
from ax206_dashboard.service_backup import backup, restore
from ax206_dashboard.service_data import load_service_data, read_json, write_json
from ax206_dashboard.session import SessionStore
from rehearse_browser_cutover import Operator
from service_upgrade_steps import exercise


SOURCE = Path(__file__).resolve().parents[1]
ORIGINAL = Path('/var/lib/ax206-dashboard')
PREVIOUS = Path('/opt/ax206-dashboard/venv/bin/python')


def command(*args, check=True):
    return subprocess.run(list(map(str, args)), capture_output=True, text=True,
                          check=check, timeout=90)


def property_of(unit, field):
    return command('systemctl', 'show', unit, '-p', field, '--value').stdout.strip()


def durable(root):
    return {f'{tree}/{name}': value for tree in ('config', 'state', 'library')
            for name, value in inventory(root / tree).items()
            if name not in ('service-verification.json', 'host-status.json')}


class Linux:
    def __init__(self, bundle, summary):
        self.bundle, self.summary = bundle.resolve(), summary.absolute()
        self.run = uuid4().hex
        self.root = Path('/var/lib/ax206-dashboard-verification') / self.run
        self.output = self.root / 'evidence'
        self.data = self.root / 'data'
        self.payload = Path('/opt/ax206-dashboard-verification') / self.run
        self.candidate = self.payload / 'venv/bin/python'
        self.unit = 'ax206-s006-upgrade-' + self.run + '.service'
        self.unit_file = Path('/run/systemd/system') / self.unit
        self.pids = []

    def prepare(self):
        if sys.platform != 'linux' or os.geteuid() != 0:
            raise ValueError('Run as root on the isolated Linux test host.')
        if self.summary.exists() or self.root.exists() or self.payload.exists() or self.unit_file.exists():
            raise ValueError('Use fresh runtime and evidence paths.')
        if property_of('ax206-dashboard.service', 'ActiveState') != 'inactive':
            raise ValueError('The existing Linux test service must already be stopped.')
        self.original_state = self.original_snapshot()
        release = check(self.bundle)
        if release['kind'] != 'linux-source' or release['source_dirty']:
            raise ValueError('Use a verified clean Linux source bundle.')
        self.account = pwd.getpwnam('ax206-dashboard')
        self.root.mkdir(parents=True, mode=0o750)
        self.root.chmod(0o750)
        os.chown(self.root, 0, self.account.pw_gid)
        self.output.mkdir(mode=0o700)
        self.payload.mkdir(parents=True, mode=0o755)
        with (self.output / 'runtime-install.log').open('w') as log:
            subprocess.run([sys.executable, '-m', 'venv', str(self.payload / 'venv')],
                           check=True, stdout=log, stderr=subprocess.STDOUT, timeout=60)
            subprocess.run([str(self.candidate), '-m', 'pip', 'install', *REQUIREMENTS],
                           check=True, stdout=log, stderr=subprocess.STDOUT, timeout=240)
        site = command(self.candidate, '-c', 'import sysconfig; print(sysconfig.get_path("purelib"))').stdout.strip()
        shutil.copytree(self.bundle / 'ax206_dashboard', Path(site) / 'ax206_dashboard')
        shutil.copyfile(self.bundle / 'release.json', self.payload / 'source-release.json')
        command(self.candidate, '-I', '-B', '-c', 'from ax206_dashboard.release import check_dependencies; check_dependencies()')
        self.app_path = Path(site) / 'ax206_dashboard'
        self.payload_hash = inventory(self.app_path)
        write_json(self.output / 'recovery.json', {'unit': self.unit, 'unit_file': str(self.unit_file),
                   'original_checkpoint': self.original_state, 'copy_data': str(self.data)})

    def original_snapshot(self):
        unit = Path('/etc/systemd/system/ax206-dashboard.service')
        return {'files': durable(ORIGINAL), 'active': property_of('ax206-dashboard.service', 'ActiveState'),
                'enabled': command('systemctl', 'is-enabled', 'ax206-dashboard.service', check=False).stdout.strip(),
                'unit_sha256': sha256(unit.read_bytes()).hexdigest(),
                'config_mode': (ORIGINAL / 'config/service.json').stat().st_mode,
                'config_uid': (ORIGINAL / 'config/service.json').stat().st_uid}

    def persist(self, report):
        write_json(self.output / 'report.json', report)

    def stop(self):
        if self.unit_file.exists():
            command('systemctl', 'stop', self.unit)
            state = property_of(self.unit, 'ActiveState')
            if state not in ('inactive', 'failed') or property_of(self.unit, 'MainPID') != '0':
                raise ValueError('The isolated systemd unit did not release its process.')

    def snapshot(self):
        snapshot = backup(ORIGINAL, self.output / 'private-backup', offline=True)
        restore(snapshot, self.data, offline=True)
        # A real legacy draft plus independent pushed assignments exercise retained
        # intent without claiming that the Windows-attached panels exist in Linux.
        fixture = SOURCE / 'tests/fixtures/legacy_studio'
        shutil.copyfile(fixture / 'displays-v1.json', self.data / 'state/displays.json')
        (self.data / 'library/layouts').mkdir(exist_ok=True)
        shutil.copyfile(fixture / 'last-session.json', self.data / 'library/layouts/last-session.json')
        self.agent_id = local_agent_id(self.data / 'state')
        panels, _ = load_service_data(self.data / 'state', self.data / 'library')
        session = SessionStore(self.data / 'library')
        write_json(session.path.with_name('assignments.json'),
                   Assignments(None, self.agent_id)._legacy(session.load(), panels))
        config = self.data / 'config/service.json'
        raw = read_json(config)
        # This test requires no external listener or hardware and never pairs a
        # second live copy of the original Linux installation.
        raw.pop('pairing', None)
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        write_json(config, {**raw, 'role': 'engine', 'browser_port': port})
        for name in ('state', 'library', 'logs', 'discovery'):
            directory = self.data / name
            for path in (directory, *directory.rglob('*')):
                os.chown(path, self.account.pw_uid, self.account.pw_gid)
                path.chmod(0o700 if path.is_dir() else 0o600)
        os.chown(self.data, 0, self.account.pw_gid)
        self.data.chmod(0o750)
        for path in (self.data / 'config', *(self.data / 'config').rglob('*')):
            os.chown(path, 0, self.account.pw_gid)
            path.chmod(0o750 if path.is_dir() else 0o640)
        self.copy_files = durable(self.data)

    def unit_text(self, python, config):
        return ('[Unit]\nDescription=S006 isolated upgrade verification\n'
            '[Service]\nType=notify\nNotifyAccess=main\nUser=ax206-dashboard\nGroup=ax206-dashboard\n'
            f'WorkingDirectory={self.data}/state\n'
            f'ExecStart={python} -I -B -m ax206_dashboard.linux_service --config {config}\n'
            'Restart=no\nTimeoutStartSec=40\nTimeoutStopSec=20\nUMask=0077\n'
            'NoNewPrivileges=yes\nProtectSystem=strict\nProtectHome=yes\nPrivateTmp=yes\n'
            f'ReadWritePaths={self.data}/state {self.data}/library {self.data}/logs {self.data}/discovery\n'
            'CapabilityBoundingSet=\nRestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK\n'
            'ProtectKernelTunables=yes\nProtectKernelModules=yes\nProtectControlGroups=yes\n')

    def configure(self, python, config):
        self.unit_file.write_text(self.unit_text(python, config))
        self.unit_file.chmod(0o644)
        command('systemctl', 'daemon-reload')
        command('systemctl', 'reset-failed', self.unit, check=False)

    def start(self, build):
        self.active_python = self.candidate if build == 'candidate' else PREVIOUS
        self.configure(self.active_python, self.data / 'config/service.json')
        command('systemctl', 'start', self.unit)

    def observe(self, build):
        if build in ('original', 'restored'):
            if self.original_snapshot() != self.original_state:
                raise ValueError('The original Linux installation or supervisor state changed.')
            if build == 'restored' and (self.unit_file.exists() or inventory(self.app_path) != self.payload_hash):
                raise ValueError('The verification unit or candidate runtime did not restore safely.')
            return {'original_stopped_disabled_preserved': True, 'original_data_preserved': True}
        pid = int(property_of(self.unit, 'MainPID'))
        if pid <= 0 or pid in self.pids or property_of(self.unit, 'ActiveState') != 'active':
            raise ValueError('A fresh systemd process did not become active.')
        self.pids.append(pid)
        command_line = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
        uid = int(next(row for row in Path(f'/proc/{pid}/status').read_text().splitlines()
                       if row.startswith('Uid:')).split()[1])
        if command_line[0].decode() != str(self.active_python) or uid != self.account.pw_uid:
            raise ValueError('The unit ran the wrong runtime or account.')
        report = read_json(self.data / 'state/service-verification.json')
        if (report['phase'] != 'running' or report['agent_id'] != self.agent_id
                or not report['read_write_check'] or report['browser']['state'] != 'listening'):
            raise ValueError('The engine did not restore its identity and browser.')
        operator = Operator(self.data / 'state')
        status = operator.call('status')
        if any(panel['attached'] or panel['last_write'] for panel in status['panels']):
            raise ValueError('An unexpected output appeared in the zero-USB Linux rehearsal.')
        if durable(self.data) != self.copy_files:
            raise ValueError('The copied draft, assignments or private state changed.')
        return {'pid': pid, 'uid': uid, 'runtime': build, 'browser': 'listening',
                'saved_panels': report['saved_panels'], 'active_designers': report['active_designers'],
                'mosaic_active': report['mosaic_active'], 'no_local_usb_claimed': True,
                'durable_data_preserved': True}

    def reject_startup(self):
        self.configure(self.candidate, self.data / 'config/rejected-service.json')
        result = command('systemctl', 'start', self.unit, check=False)
        if result.returncode == 0 or property_of(self.unit, 'ActiveState') != 'failed':
            raise ValueError('The invalid startup was not rejected by systemd.')
        command('systemctl', 'stop', self.unit)
        return {'rejected': True, 'systemd_failed': True, 'main_pid': property_of(self.unit, 'MainPID')}

    def restore(self):
        self.stop()
        if self.unit_file.exists():
            if not self.unit_file.read_text().startswith('[Unit]\nDescription=S006 isolated upgrade verification\n'):
                raise ValueError('Refusing to remove an unrecognized unit.')
            self.unit_file.unlink()
        command('systemctl', 'daemon-reload')
        command('systemctl', 'reset-failed', self.unit, check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--summary', type=Path, required=True)
    args = parser.parse_args()
    if args.summary.exists():
        parser.error('Use a new summary path; existing reports are retained.')
    backend = Linux(args.bundle, args.summary)
    report = {'result': 'failed', 'started_utc': datetime.now(timezone.utc).isoformat(),
              'scope': 'WSL systemd runtime handover; fixture assignments and no USB', 'unit': backend.unit}
    try:
        exercise(backend, report)
    except BaseException as exc:
        report['error_type'] = type(exc).__name__
        report['error'] = str(exc)
        if backend.output.exists():
            backend.persist(report)
        raise
    finally:
        write_json(args.summary, report)


if __name__ == '__main__':
    main()
