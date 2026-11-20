"""Rehearse an installed WSL Linux engine driving this workstation's two AX206s.

Run elevated on Windows. Temporarily stops Windows output, uses private test
credentials and restores the original Windows service and Linux configuration.
No operator endpoint is exposed beyond Linux loopback.
"""

import argparse
from datetime import datetime, timezone
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event, Thread
import time
from urllib.parse import urlsplit
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ax206_dashboard.service_data import read_json, write_json


DATA = Path('/var/lib/ax206-dashboard')
PYTHON = '/opt/ax206-dashboard/venv/bin/python'


def wait_for(check, timeout=40):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(.3)
    raise TimeoutError('Linux service qualification did not reach the expected state.')


def linux_action(action, request=None):
    config = DATA / 'config/service.json'
    backup = DATA / 'config/s006-before.json'
    if action == 'prepare':
        if backup.exists():
            raise ValueError('Restore the previous rehearsal before preparing another.')
        report = read_json(DATA / 'state/service-verification.json')
        if report['saved_panels'] or report['active_designers'] or report['mosaic_active']:
            raise ValueError('Use a Linux installation with no existing output assignments.')
        write_json(backup, read_json(config))
        address = subprocess.check_output(['hostname', '-I'], text=True).split()[0]
        cert, key = DATA / 'config/s006-cert.pem', DATA / 'config/s006-key.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                        '-keyout', str(key), '-out', str(cert), '-days', '2', '-subj', '/CN=S006 rehearsal',
                        '-addext', f'subjectAltName=IP:{address},DNS:localhost'], check=True, capture_output=True)
        import grp
        group = grp.getgrnam('ax206-dashboard').gr_gid
        for path in (cert, key):
            path.chmod(0o640)
            os.chown(path, 0, group)
        write_json(config, {**read_json(config), 'role': 'engine', 'pairing': {
            'host': address, 'port': 18766, 'certificate': str(cert), 'key': str(key)}})
        os.chown(config, 0, group)
        config.chmod(0o640)
        subprocess.run(['systemctl', 'restart', 'ax206-dashboard'], check=True, capture_output=True)
        return {'endpoint': f'https://{address}:18766', 'ca_pem': cert.read_text()}
    if action == 'restore':
        if backup.exists():
            import grp
            write_json(config, read_json(backup))
            os.chown(config, 0, grp.getgrnam('ax206-dashboard').gr_gid)
            config.chmod(0o640)
            subprocess.run(['systemctl', 'restart', 'ax206-dashboard'], check=True, capture_output=True)
            backup.unlink()
        return {'restored': True}
    if action == 'restart':
        subprocess.run(['systemctl', 'restart', 'ax206-dashboard'], check=True, capture_output=True)
        return {'restarted': True}
    if action == 'api':
        request = request if request is not None else json.load(sys.stdin)
        report = read_json(DATA / 'state/service-verification.json')
        host = urlsplit(report['browser']['url']).netloc

        def call(resource, body=None, token=None, output=False):
            headers = {'Origin': 'http://' + host, 'Content-Type': 'application/json'}
            if token:
                headers['Authorization'] = 'Bearer ' + token
            if output:
                headers['Idempotency-Key'] = str(uuid4())
                status = call('status', token=token)
                body = {**body, 'epoch': status['epoch'], 'revision': status['revision']}
            connection = HTTPConnection(host, timeout=10)
            try:
                connection.request('GET' if body is None else 'POST', '/api/v1/' + resource,
                                   None if body is None else json.dumps(body), headers)
                response = connection.getresponse()
                data = json.loads(response.read())
                if not 200 <= response.status < 300:
                    raise ValueError(f'{resource}: HTTP {response.status}: {data}')
                return data
            finally:
                connection.close()

        access = read_json(DATA / 'state/browser-access.json')['access_code']
        token = call('session', {'access_code': access})['token']
        return call(request['resource'], request.get('body'), token, request.get('output', False))
    raise ValueError('Unknown Linux action.')


def windows(args):
    import ctypes
    from ax206_dashboard.agent_manage import pair
    from ax206_dashboard.compatibility import local_agent_id
    from ax206_dashboard.pairing import private_directory
    from ax206_dashboard.service_manage import _sc, _status, _stop, _wait
    from ax206_dashboard.windows_service import RUNNING, STOPPED
    from rehearse_browser_cutover import Operator, physical_restore_state, verify_writes

    if not ctypes.windll.shell32.IsUserAnAdmin():
        raise PermissionError('Run the physical rehearsal as a Windows administrator.')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    private_directory(output)
    worker = None
    original_stopped = False
    log = None
    agent_id = None
    report = {'started_utc': datetime.now(timezone.utc).isoformat(), 'result': 'failed'}
    script = Path(__file__).resolve()
    linux_script = '/mnt/' + script.drive[0].lower() + '/' + script.as_posix()[3:]

    def linux(action, data=None):
        result = subprocess.run(['wsl', '-d', args.distro, '-u', 'root', '--exec', PYTHON,
                                 linux_script, action], input=json.dumps(data), text=True,
                                capture_output=True, timeout=50)
        if result.returncode:
            raise RuntimeError(f'Linux {action} failed: {result.stderr[-1800:]}')
        return json.loads(result.stdout)

    def api(resource, body=None, *, output=False):
        return linux('api', {'resource': resource, 'body': body, 'output': output})

    class RemoteOperator:
        def call(self, resource):
            return api(resource)

    try:
        if _status() is None or _status().state != RUNNING:
            raise ValueError('The original Windows service must be running before rehearsal.')
        report['original_before'] = verify_writes(Operator(physical_restore_state()), ('port:2:8.1', 'port:2:8.4'))
        endpoint = linux('prepare')
        invitation = {**api('agent-invitations', {}), **endpoint}
        state = private_directory(output / 'agent')
        invitation_file = output / 'invitation.json'
        write_json(invitation_file, invitation)
        pair(state, invitation_file)
        invitation_file.unlink()
        original_stopped = True
        _stop()
        log = (output / 'agent.log').open('w')
        worker = subprocess.Popen([sys.executable, str(script), 'worker', '--output', str(output)],
                                  stdout=log, stderr=log)
        agent_id = local_agent_id(state)

        def current_panels():
            rows = [row for row in api('status')['panels']
                    if row['display_ref']['agent_id'] == agent_id and row['attached']]
            return rows if len(rows) == 2 else None

        panels = wait_for(current_panels)
        refs = [panel['display_ref'] for panel in panels]
        if {ref['device_key'] for ref in refs} != {'port:2:8.1', 'port:2:8.4'}:
            raise ValueError('The Windows agent did not advertise both expected physical panels.')
        engine_id = api('status')['agent']['agent_id']
        document = {'format': 'ax206-canvas', 'version': 1, 'name': 'S006 Linux engine', 'size': [480, 320],
                    'widgets': [{'id': 'cpu', 'kind': 'READOUT', 'label': 'LINUX CPU', 'value': '', 'unit': '%',
                                 'x': 20, 'y': 20, 'w': 440, 'h': 180,
                                 'source_ref': {'version': 1, 'agent_id': engine_id, 'plugin_id': 'system-monitor',
                                                'source_id': 'CPU LOAD %'}}]}
        for ref in refs:
            api('push-draft', {'document': document, 'display_ref': ref}, output=True)
        keys = tuple(ref['device_key'] for ref in refs)
        report['linux_engine_zero_local_panels'] = True
        report['remote_start_writes'] = verify_writes(RemoteOperator(), keys)
        linux('restart')
        report['remote_restart_writes'] = verify_writes(RemoteOperator(), keys)
        api('stop', {}, output=True)
        report['stop_verified'] = not any(panel['assignment'] for panel in api('status')['panels'])
        if not report['stop_verified']:
            raise ValueError('Stop did not clear the remote assignments.')
        api('agent-revoke', {'agent_id': refs[0]['agent_id']})
        report['result'] = 'passed'
    finally:
        try:
            if agent_id is not None:
                try:
                    api('stop', {}, output=True)
                    api('agent-revoke', {'agent_id': agent_id})
                except (OSError, RuntimeError):
                    report['cleanup_warning'] = 'Revoke retained rehearsal credentials at the test engine.'
            (output / 'stop').touch()
            if worker is not None:
                try:
                    worker.wait(15)
                except subprocess.TimeoutExpired:
                    worker.terminate()
                    worker.wait(10)
            if log:
                log.close()
            if original_stopped:
                if _status().state != RUNNING:
                    _wait(STOPPED)
                    _sc('start')
                    _wait(RUNNING)
                report['original_after'] = verify_writes(Operator(physical_restore_state()),
                                                         ('port:2:8.1', 'port:2:8.4'))
        finally:
            try:
                report['linux_restored'] = linux('restore')['restored']
            finally:
                write_json(output / 'report.json', report)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('windows', 'worker', 'prepare', 'api', 'restart', 'restore'))
    parser.add_argument('--output', type=Path)
    parser.add_argument('--distro', default='AlmaLinux-10')
    args = parser.parse_args()
    if args.action == 'windows':
        try:
            windows(args)
        except Exception:
            import traceback
            if args.output and args.output.is_dir():
                (args.output / 'failure.txt').write_text(traceback.format_exc(), encoding='utf-8')
            raise
    elif args.action == 'worker':
        from ax206_dashboard.agent_manage import connect
        stopped = Event()

        def watch():
            while not stopped.wait(.2):
                if (args.output / 'stop').exists():
                    stopped.set()

        Thread(target=watch, daemon=True).start()
        connect(args.output / 'agent', telemetry=True, output=True, stopped=stopped)
    else:
        print(json.dumps(linux_action(args.action)))
