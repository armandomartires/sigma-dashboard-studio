"""Native lifecycle checks for the isolated S006 Linux installation (run as root)."""

import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ax206_dashboard.service_data import read_json, stage_import, write_json
from qualify_linux_service import DATA, PYTHON, linux_action, wait_for


def main():
    if sys.platform != 'linux' or os.geteuid() != 0:
        raise ValueError('Run as root inside the isolated Linux installation.')
    report = {}
    config = DATA / 'config/service.json'
    native = DATA / ('s006-agent-' + uuid4().hex[:8])
    unit = 'ax206-s006-agent'
    account = pwd.getpwnam('ax206-dashboard')

    def command(*args):
        return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT).strip()

    def api(resource, body=None):
        return linux_action('api', {'resource': resource, 'body': body})

    try:
        endpoint = linux_action('prepare')
        stage_import(native, native)
        local_config = native / 'config/service.json'
        write_json(local_config, {**read_json(local_config), 'role': 'agent'})
        for path in (native, *native.rglob('*')):
            os.chown(path, account.pw_uid, account.pw_gid)
        invite = {**api('agent-invitations', {}), **endpoint}
        invitation = native / 'state/invitation.json'
        write_json(invitation, invite)
        os.chown(invitation, account.pw_uid, account.pw_gid)
        command('runuser', '-u', 'ax206-dashboard', '--', PYTHON, '-I', '-B', '-m',
                'ax206_dashboard.agent_manage', 'pair', '--installation', str(native / 'state'),
                '--invitation', str(invitation))
        invitation.unlink()
        agent_id = read_json(native / 'state/agent-identity.json')['agent_id']
        command('systemd-run', '--unit=' + unit, '--service-type=notify', '--uid=ax206-dashboard',
                '--gid=ax206-dashboard', '--property=ProtectSystem=strict',
                '--property=ReadWritePaths=' + str(native / 'state'), PYTHON, '-I', '-B', '-m',
                'ax206_dashboard.linux_service', '--config', str(local_config))

        def current():
            rows = [row for row in api('sources')['sources']
                    if row.get('source_ref', {}).get('agent_id') == agent_id and row.get('state') == 'fresh']
            return rows if rows else None

        before = wait_for(current)
        report['agent_fresh_sources'] = len(before)
        previous_pid = command('systemctl', 'show', unit, '-p', 'MainPID', '--value')
        previous_observed = max(row['observed_at'] for row in before)
        command('systemctl', 'restart', unit)
        after = wait_for(lambda: (rows if max(row['observed_at'] for row in rows) > previous_observed else None)
                         if (rows := current()) else None)
        report['agent_identity_preserved'] = all(row['source_ref']['agent_id'] == agent_id for row in after)
        report['agent_restarted_process'] = command('systemctl', 'show', unit, '-p', 'MainPID', '--value') != previous_pid
        command('systemctl', 'stop', unit)
        report['agent_clean_stop'] = command('systemctl', 'show', unit, '-p', 'ExecMainStatus', '--value') == '0'
        api('agent-revoke', {'agent_id': agent_id})
        write_json(config, {**read_json(config), 'role': 'combined'})
        os.chown(config, 0, account.pw_gid)
        config.chmod(0o640)
        command('systemctl', 'restart', 'ax206-dashboard')
        status = api('status')
        report['combined_output_capability'] = status['agent']['output']
        code = ('from ax206_dashboard.linux_output import linux_output\n'
                'with linux_output(): pass\n')
        held = subprocess.run(['runuser', '-u', 'ax206-dashboard', '--', PYTHON, '-I', '-c', code],
                              capture_output=True, text=True)
        report['combined_excludes_second_usb_owner'] = held.returncode != 0 and 'already belongs' in held.stderr
        command('systemctl', 'stop', 'ax206-dashboard')
        report['combined_stopped_report'] = read_json(DATA / 'state/service-verification.json')['phase'] == 'stopped'
        command('runuser', '-u', 'ax206-dashboard', '--', PYTHON, '-I', '-c', code)
        report['combined_released_lock'] = True
        report['service_uid'] = account.pw_uid
        report['config_protected'] = config.stat().st_uid == 0 and config.stat().st_mode & 0o777 == 0o640
        if not all(value for value in report.values()):
            raise ValueError('A native lifecycle assertion failed.')
        report['result'] = 'passed'
    finally:
        subprocess.run(['systemctl', 'stop', unit], capture_output=True)
        linux_action('restore')
        write_json(DATA / 's006-lifecycle-report.json', report)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
