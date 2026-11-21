"""Exercise the fresh Linux installer only inside a marked disposable nspawn guest."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
from http.client import HTTPConnection
from urllib.parse import urlsplit


DATA = Path('/var/lib/ax206-dashboard')
RUNTIME = Path('/opt/ax206-dashboard')
UNIT = Path('/etc/systemd/system/ax206-dashboard.service')
RULE = Path('/etc/udev/rules.d/70-ax206-dashboard.rules')
TMPFILES = Path('/etc/tmpfiles.d/ax206-dashboard.conf')
PYTHON = RUNTIME / 'venv/bin/python'


def guard_guest(record, hostname, virtualization, *, installed):
    if (record.get('purpose') != 'ax206-s006-clean-nspawn' or not record.get('nonce')
            or hostname != record.get('machine') or hostname == record.get('host_name')
            or virtualization != 'systemd-nspawn' or installed):
        raise ValueError('A marked fresh disposable nspawn guest is required; host installation refused.')


def command(*args, check=True, env=None, identity=None):
    privileges = {} if identity is None else {'user': identity.pw_uid, 'group': identity.pw_gid, 'extra_groups': []}
    return subprocess.run(list(map(str, args)), capture_output=True, text=True, check=check,
                          env=env, timeout=90, **privileges)


def field(name):
    return command('systemctl', 'show', 'ax206-dashboard', '-p', name, '--value').stdout.strip()


def browser_call(host, path, body=None, token=None):
    client = HTTPConnection(host, timeout=10)
    try:
        headers = {'Origin': 'http://' + host, 'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        client.request('GET' if body is None else 'POST', '/api/v1/' + path,
                       None if body is None else json.dumps(body), headers)
        response = client.getresponse()
        if not 200 <= response.status < 300:
            raise ValueError(f'The loopback browser request failed: HTTP {response.status}.')
        return json.loads(response.read())
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--upgrade-bundle', type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Use a new result path.')
    report = {'result': 'failed', 'environment': 'AlmaLinux systemd-nspawn under WSL2',
              'started_utc': datetime.now(timezone.utc).isoformat(), 'checks': {}}
    installed = False
    try:
        if sys.platform != 'linux' or os.geteuid() != 0:
            raise ValueError('Run as root inside the disposable Linux guest.')
        record = json.loads((args.input / 'guard.json').read_text())
        # Nested WSL can be reported before nspawn by systemd-detect-virt. The
        # guest PID 1's container marker distinguishes it from the WSL host.
        marker = Path('/run/systemd/container')
        virtualization = marker.read_text().strip() if marker.exists() else ''
        guard_guest(record, socket.gethostname(), virtualization,
                    installed=any(path.exists() for path in (DATA, RUNTIME, UNIT, RULE, TMPFILES)))
        import pwd
        try:
            pwd.getpwnam('ax206-dashboard')
        except KeyError:
            pass
        else:
            raise ValueError('The service account already exists in this purported clean guest.')
        report.update(nonce=record['nonce'], os=platform.platform(), python=platform.python_version())
        report['checks']['fresh_guest_no_installation_or_account'] = True
        # Standard-library-only bootstrap: the target system Python has no app dependencies.
        sys.path.insert(0, str(args.upgrade_bundle or args.input / 'bundle'))
        from ax206_dashboard.release import check
        release = check(args.input / 'bundle')
        if release['kind'] != 'linux-source' or release['source_dirty']:
            raise ValueError('Use a clean verified Linux source bundle.')
        report['candidate_commit'] = release['source_commit']
        env = {**os.environ, 'PIP_NO_INDEX': '1', 'PIP_FIND_LINKS': str(args.input / 'wheels')}
        result = command(sys.executable, '-B', args.input / 'bundle/install.py', 'install', '--role', 'engine', env=env)
        (args.output.parent / 'install.log').write_text(result.stdout + result.stderr)
        installed = True
        account = pwd.getpwnam('ax206-dashboard')
        if account.pw_uid == 0 or account.pw_shell not in ('/usr/sbin/nologin', '/sbin/nologin'):
            raise ValueError('The installer did not create an unprivileged non-login account.')
        config = DATA / 'config/service.json'
        if config.stat().st_uid != 0 or config.stat().st_mode & 0o777 != 0o640:
            raise ValueError('The installed configuration is not protected.')
        if any((DATA / name).stat().st_uid != account.pw_uid for name in ('state', 'library', 'logs', 'discovery')):
            raise ValueError('The installed mutable paths have the wrong owner.')
        rules = RULE.read_text()
        if '1908' not in rules or '0102' not in rules or '0660' not in rules:
            raise ValueError('The scoped AX206 USB rule is absent.')
        report['checks']['installed_paths_and_scoped_rule'] = True
        refusal = command(sys.executable, '-B', args.input / 'bundle/install.py', 'install', '--role', 'engine', env=env, check=False)
        if refusal.returncode == 0:
            raise ValueError('Duplicate install was not refused.')
        report['checks']['duplicate_install_refused'] = True
        command(PYTHON, '-I', '-B', '-c', 'from ax206_dashboard.release import check_dependencies; check_dependencies()')
        site = Path(command(PYTHON, '-c', 'import sysconfig; print(sysconfig.get_path("purelib"))').stdout.strip())
        if not (site / 'ax206_dashboard').is_dir():
            raise ValueError('The installed application directory is missing.')
        write_probe = command('test', '-w', str(config), check=False, identity=account)
        code_probe = command('test', '-w', str(site / 'ax206_dashboard'), check=False, identity=account)
        if write_probe.returncode == 0 or code_probe.returncode == 0:
            raise ValueError('The service can write configuration or application code.')
        (DATA / 'state/plugins.json').write_text(json.dumps({'weather': {'enabled': False}}))
        os.chown(DATA / 'state/plugins.json', account.pw_uid, account.pw_gid)
        original_config = config.read_bytes()
        pids = []

        def observe(role):
            pid = int(field('MainPID'))
            if pid <= 0 or pid in pids or field('ActiveState') != 'active':
                raise ValueError('A fresh service process did not become ready.')
            pids.append(pid)
            status = json.loads((DATA / 'state/service-verification.json').read_text())
            uid = int(next(row for row in Path(f'/proc/{pid}/status').read_text().splitlines() if row.startswith('Uid:')).split()[1])
            if uid != account.pw_uid or status['phase'] != 'running' or status['saved_panels'] != 0 or not status['read_write_check']:
                raise ValueError('The service account, zero-panel state or write readiness failed.')
            host = urlsplit(status['browser']['url']).netloc
            access = json.loads((DATA / 'state/browser-access.json').read_text())['access_code']
            token = browser_call(host, 'session', {'access_code': access})['token']
            if browser_call(host, 'status', token=token)['panels']:
                raise ValueError('An unexpected display appeared in the clean container.')
            return {'pid': pid, 'uid': uid, 'role': role, 'browser': 'listening', 'zero_panels': True}

        command('systemctl', 'enable', '--now', 'ax206-dashboard')
        report['checks']['engine_start'] = observe('engine')
        if args.upgrade_bundle is not None:
            from ax206_dashboard.linux_update import LinuxUpdate
            from package_update_probe import exercise
            policy = UNIT.read_bytes(), field('UnitFileState')
            report['checks']['package_transactions'] = exercise(LinuxUpdate(), args.upgrade_bundle,
                lambda: observe('engine'), wheelhouse=args.input / 'wheels')
            if policy != (UNIT.read_bytes(), field('UnitFileState')):
                raise ValueError('Package transactions changed the original systemd policy.')
            report['checks']['systemd_policy_preserved'] = True
        identity = (DATA / 'state/agent-identity.json').read_bytes()
        command('systemctl', 'restart', 'ax206-dashboard')
        report['checks']['engine_restart'] = observe('engine')
        command('systemctl', 'stop', 'ax206-dashboard')
        raw = json.loads(config.read_text())
        raw['role'] = 'combined'
        config.write_text(json.dumps(raw, indent=2) + '\n')
        command('systemctl', 'start', 'ax206-dashboard')
        report['checks']['combined_start'] = observe('combined')
        code = 'from ax206_dashboard.linux_output import linux_output\nwith linux_output(): pass\n'
        locked = command(PYTHON, '-I', '-B', '-c', code, check=False, identity=account)
        if locked.returncode == 0 or 'already belongs' not in locked.stderr:
            raise ValueError('Combined output ownership was not exclusive.')
        command('systemctl', 'stop', 'ax206-dashboard')
        command(PYTHON, '-I', '-B', '-c', code, identity=account)
        report['checks']['output_lock_exclusive_and_released'] = True
        raw['role'] = 'agent'
        config.write_text(json.dumps(raw, indent=2) + '\n')
        failed = command('systemctl', 'start', 'ax206-dashboard', check=False)
        log = command('journalctl', '-u', 'ax206-dashboard', '-n', '25', '--no-pager', '-o', 'cat').stdout
        if failed.returncode == 0 or field('ActiveState') == 'active' or 'Pair this installation' not in log:
            raise ValueError('An unpaired agent incorrectly became ready.')
        command('systemctl', 'stop', 'ax206-dashboard')
        command('systemctl', 'reset-failed', 'ax206-dashboard')
        config.write_bytes(original_config)
        command('systemctl', 'start', 'ax206-dashboard')
        report['checks']['unpaired_agent_refusal_and_engine_recovery'] = observe('engine')
        command('systemctl', 'stop', 'ax206-dashboard')
        if (DATA / 'state/agent-identity.json').read_bytes() != identity:
            raise ValueError('Service identity changed across roles/restarts.')
        from hashlib import sha256
        def private_files():
            return {str(path.relative_to(DATA)): sha256(path.read_bytes()).hexdigest()
                    for name in ('config', 'state', 'library') for path in (DATA / name).rglob('*')
                    if path.is_file() and path.name not in ('service-verification.json', 'host-status.json')}
        baseline = private_files()
        command(sys.executable, '-B', args.input / 'bundle/install.py', 'uninstall')
        installed = False
        if any(path.exists() for path in (UNIT, RULE, TMPFILES)) or private_files() != baseline or not RUNTIME.is_dir():
            raise ValueError('Uninstall did not remove registration/rules and retain runtime/private data.')
        report['checks']['retained_data_and_runtime_uninstall'] = True
        if command(sys.executable, '-B', args.input / 'bundle/install.py', 'install', '--role', 'engine',
                   env=env, check=False).returncode == 0:
            raise ValueError('Fresh installer overwrote retained data.')
        report['checks']['retained_data_overwrite_refused'] = True
        report['result'] = 'passed'
    except BaseException as exc:
        report['error'] = str(exc)
        raise
    finally:
        if installed:
            command('systemctl', 'disable', '--now', 'ax206-dashboard', check=False)
        args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
