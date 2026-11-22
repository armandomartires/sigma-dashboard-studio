"""Clean Windows Sandbox installer lifecycle; refuses the development workstation."""

import argparse
import ctypes
from datetime import datetime, timezone
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ax206_dashboard.compatibility import local_agent_id
from ax206_dashboard.integrity import inventory
from ax206_dashboard.release import check
from ax206_dashboard.service_data import PRODUCT, read_json, stage_import, write_json
from ax206_dashboard.service_manage import _known_folder, _status
from ax206_dashboard.session import SessionStore
from ax206_dashboard.windows_service import RUNNING, STOPPED
from rehearse_browser_cutover import Operator


def guard_guest(record, hostname, username, *, administrator, registered, payload_exists, data_exists):
    if (record.get('purpose') != 'ax206-s006-clean-sandbox' or not record.get('nonce')
            or hostname.casefold() == record.get('host_name', '').casefold()
            or username.casefold() != 'wdagutilityaccount' or not administrator
            or registered or payload_exists or data_exists):
        raise ValueError('A fresh disposable Windows Sandbox is required; host installation refused.')


def durable(root):
    return {f'{tree}/{name}': value for tree in ('config', 'state', 'library')
            for name, value in inventory(root / tree).items()
            if name not in ('host-status.json', 'service-verification.json')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--guard', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--shutdown', action='store_true')
    parser.add_argument('--upgrade-package', type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Use a fresh output path.')
    report = {'result': 'failed', 'environment': 'Windows Sandbox',
              'started_utc': datetime.now(timezone.utc).isoformat(), 'checks': {}}
    installed = False
    guest_verified = False
    try:
        record = read_json(args.guard)
        data = _known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97') / PRODUCT
        payload = _known_folder('905e63b6-c1bf-494e-b29c-65b732d3d21a') / PRODUCT
        guard_guest(record, socket.gethostname(), os.environ.get('USERNAME', ''),
                    administrator=bool(ctypes.windll.shell32.IsUserAnAdmin()), registered=_status() is not None,
                    payload_exists=payload.exists(), data_exists=data.exists())
        guest_verified = True
        report.update(nonce=record['nonce'], os=platform.platform(), python=sys.version.split()[0])
        release = check(args.package)
        if release['kind'] != 'windows-runtime' or release['source_dirty']:
            raise ValueError('Use a clean verified Windows runtime package.')
        report['candidate_commit'] = release['source_commit']
        python = args.package / 'runtime/python.exe'

        def manager(action, *options, expect_failure=False):
            process = subprocess.run([str(python), '-I', '-B', '-m', 'ax206_dashboard.service_manage',
                action, '--package', str(args.package), *map(str, options)],
                capture_output=True, text=True, timeout=90)
            if expect_failure:
                if process.returncode == 0:
                    raise ValueError('Expected management refusal did not occur.')
            elif process.returncode:
                raise RuntimeError(f'{action} failed: {(process.stdout + process.stderr)[-1500:]}')
            return process

        stage = Path('C:/S006Work/stage')
        stage.parent.mkdir(exist_ok=True)
        stage_import(stage, data)
        write_json(stage / 'state/plugins.json', {'weather': {'enabled': False}})
        fixture = {'version': 1, 'widgets': [{'id': 'clean-fixture', 'kind': 'TEXT', 'label': 'Fixture',
            'value': 'CLEAN INSTALL', 'x': 0, 'y': 0, 'w': 200, 'h': 60}],
            'zoom': 100, 'active': {}, 'mosaic': None, 'workspace_mode': 'edit'}
        SessionStore(stage / 'library').save(fixture)
        identity = local_agent_id(stage / 'state')
        report['checks']['fresh_host'] = True
        manager('install', '--stage', stage)
        installed = True
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Services\AX206DashboardEngine') as key:
            start = winreg.QueryValueEx(key, 'Start')[0]
        report['checks']['install_registered_manual'] = _status().state == STOPPED and start == 3
        if not report['checks']['install_registered_manual']:
            raise ValueError('The clean service was not installed stopped with Manual startup.')
        manager('install', expect_failure=True)
        report['checks']['duplicate_install_refused'] = True
        pids = []

        def verify_running():
            if _status().state != RUNNING:
                raise ValueError('SCM service is not running.')
            status = read_json(data / 'state/service-verification.json')
            owner = status['identity']
            if (status['phase'] != 'running' or status['agent_id'] != identity
                    or owner['account_sid'] != 'S-1-5-19' or not owner['service_sid_enabled']
                    or not status['read_write_check'] or status['saved_panels'] != 0
                    or status['draft_widgets'] != 1 or status['active_designers'] or status['mosaic_active']):
                raise ValueError('Imported draft, identity, service token or zero-panel state was not preserved.')
            operator = Operator(data / 'state')
            response = operator.call('status')
            if response['panels']:
                raise ValueError('Unexpected displays appeared in the clean Sandbox.')
            pid = read_json(data / 'discovery/browser.json')['pid']
            if pid in pids:
                raise ValueError('Restart did not create a new service process.')
            pids.append(pid)
            return {'local_service': True, 'service_sid_enabled': True, 'zero_panels': True,
                    'draft_preserved': True, 'browser': 'listening', 'pid': pid}

        manager('start')
        report['checks']['first_start'] = verify_running()
        if args.upgrade_package is not None:
            from ax206_dashboard.windows_update import WindowsUpdate
            from package_update_probe import exercise
            # The outer fresh-guest guard already excludes the workstation.
            import winreg
            def registration():
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Services\AX206DashboardEngine') as key:
                    return {name: winreg.QueryValueEx(key, name) for name in ('ImagePath', 'ObjectName', 'Start',
                            'ServiceSidType', 'FailureActions', 'FailureActionsOnNonCrashFailures')}
            policy = registration()
            report['checks']['package_transactions'] = exercise(WindowsUpdate(), args.upgrade_package, verify_running)
            if registration() != policy:
                raise ValueError('Package transactions changed the original SCM policy.')
            report['checks']['scm_policy_preserved'] = True
        manager('stop')
        before = durable(data)
        manager('start')
        report['checks']['second_start'] = verify_running()
        manager('stop')
        if durable(data) != before:
            raise ValueError('Durable data changed across restart.')
        manager('uninstall')
        installed = False
        if _status() is not None or payload.exists() or durable(data) != before:
            raise ValueError('Uninstall did not remove registration/runtime while retaining data.')
        report['checks']['retained_data_uninstall'] = True
        manager('install')
        installed = True
        manager('start')
        report['checks']['retained_data_reinstall'] = verify_running()
        manager('stop')
        if durable(data) != before:
            raise ValueError('Retained-data reinstall changed identity or library bytes.')
        manager('uninstall')
        installed = False
        report['checks']['final_registration_removed'] = _status() is None and not payload.exists()
        report['checks']['retained_private_bytes'] = durable(data) == before
        if not all(report['checks'].values()):
            raise ValueError('An installer lifecycle assertion failed.')
        report['result'] = 'passed'
    except BaseException as exc:
        report['error'] = str(exc)
        raise
    finally:
        if installed and guest_verified:
            try:
                manager('uninstall')
            except Exception as exc:
                report['cleanup_error'] = str(exc)
        write_json(args.output, report)
        if args.shutdown and guest_verified:
            subprocess.run(['shutdown.exe', '/s', '/t', '0'], check=False)


if __name__ == '__main__':
    main()
