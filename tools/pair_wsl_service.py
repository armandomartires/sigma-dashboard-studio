"""Pair a persistent WSL telemetry agent to the installed Windows service.

Run elevated. The service owns all writes; this helper authenticates through
its loopback operator API. Secrets are never included in the evidence report.
"""

import argparse
import ctypes as ct
from datetime import datetime, timezone
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ax206_dashboard.pairing import private_directory
from ax206_dashboard.service_data import PRODUCT, ServicePaths, read_json, write_json
from ax206_dashboard.service_manage import _access


def wait_for(check, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(.2)
    raise TimeoutError('The service or agent did not reach the expected state.')


def mounted(path):
    path = Path(path).resolve()
    return '/mnt/' + path.drive[0].lower() + '/' + path.as_posix()[3:]


def pair_service(args):
    if not ct.windll.shell32.IsUserAnAdmin():
        raise PermissionError('Run this service setup as administrator.')
    report_path = args.report.resolve()
    private_directory(report_path.parent)
    root = Path(os.environ['ProgramData']) / PRODUCT
    config_file = root / 'config/service.json'
    config = read_json(config_file)
    paths = ServicePaths.load(config_file)
    runtime = Path(os.environ['ProgramFiles']) / PRODUCT / 'runtime/python.exe'
    evidence = {'started_at': datetime.now(timezone.utc).isoformat(), 'distro': args.distro,
                'result': 'failed', 'phase': 'configuring'}
    token = None

    def manage(action):
        result = subprocess.run([str(runtime), '-I', '-B', '-m', 'ax206_dashboard.service_manage', action],
                                capture_output=True, text=True, timeout=50)
        if result.returncode:
            raise RuntimeError(f'Service {action} failed: {result.stderr.strip()}')

    def api(resource, body=None):
        active = read_json(paths.state / 'service-verification.json')
        port = active['browser']['port']
        connection = HTTPConnection('127.0.0.1', port, timeout=6)
        headers = {'Origin': f'http://127.0.0.1:{port}', 'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        if resource in ('push', 'stop'):
            headers['Idempotency-Key'] = str(uuid4())
        try:
            connection.request('POST' if body is not None else 'GET', '/api/v1/' + resource,
                               json.dumps(body) if body is not None else None, headers)
            response = connection.getresponse()
            result = json.loads(response.read(1000000))
            if response.status not in (200, 201):
                raise RuntimeError(f'{resource}: {result.get("error", {}).get("message", "request failed")}')
            return result
        finally:
            connection.close()

    try:
        pairing = config.get('pairing')
        if pairing is None:
            tls = private_directory(root / 'config/agent-tls')
            certificate, key = tls / 'certificate.pem', tls / 'server.key.pem'
            openssl = Path('C:/Program Files/Git/usr/bin/openssl.exe')
            subprocess.run([str(openssl), 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                            '-keyout', str(key), '-out', str(certificate), '-days', '365',
                            '-subj', '/CN=AX206 service', '-addext',
                            f'subjectAltName=IP:{args.gateway},IP:127.0.0.1,DNS:localhost'],
                           capture_output=True, check=True, timeout=20)
            _access(tls, '(OI)(CI)RX')
            with socket.socket() as probe:
                try:
                    probe.bind((args.gateway, 8766))
                except OSError:
                    probe.bind((args.gateway, 0))
                port = probe.getsockname()[1]
            pairing = {'host': args.gateway, 'port': port, 'certificate': str(certificate), 'key': str(key)}
            write_json(report_path.parent / 'service-config-before.json', config)
            write_json(config_file, {**config, 'pairing': pairing})
            manage('restart')
        active = read_json(paths.state / 'service-verification.json')
        if active.get('pairing', {}).get('state') != 'listening':
            raise RuntimeError('The installed service could not start its TLS listener; inspect the engine log.')
        evidence['service_identity'] = active['identity']
        evidence['pairing'] = {'host': pairing['host'], 'port': pairing['port']}
        address_result = subprocess.run(['wsl.exe', '-d', args.distro, '--exec', 'python3', '-c',
            'import socket,sys; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); '
            's.connect((sys.argv[1],int(sys.argv[2]))); print(s.getsockname()[0]); s.close()',
            args.gateway, str(pairing['port'])], check=True, capture_output=True, text=True, timeout=20)
        linux_address = address_result.stdout.strip()
        socket.inet_aton(linux_address)
        firewall = '''param([string]$Gateway,[string]$Peer,[string]$Port,[string]$Program)
$ErrorActionPreference='Stop'
$name='AX206DashboardEngine-WSL'
$rule=Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue
if ($rule) {
    if ($rule.Group -ne 'SigmaRecon AX206') { throw 'Existing firewall rule is not owned by AX206.' }
    $address=$rule | Get-NetFirewallAddressFilter
    $ports=$rule | Get-NetFirewallPortFilter
    $application=$rule | Get-NetFirewallApplicationFilter
    if (($address.LocalAddress -join ',') -ne $Gateway -or ($address.RemoteAddress -join ',') -ne $Peer -or
        ($ports.LocalPort -join ',') -ne $Port -or $application.Program -ne $Program) {
        throw 'The retained WSL firewall scope changed; review it before replacing the rule.'
    }
} else {
    New-NetFirewallRule -Name $name -DisplayName 'AX206 WSL telemetry agent' -Group 'SigmaRecon AX206' -Direction Inbound -Action Allow -Protocol TCP -LocalAddress $Gateway -RemoteAddress $Peer -LocalPort $Port -Program $Program -Profile Any | Out-Null
}
'''
        firewall_file = report_path.parent / 'allow-wsl.ps1'
        firewall_file.write_text(firewall, encoding='utf-8')
        powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-File', str(firewall_file),
                        '-Gateway', args.gateway, '-Peer', linux_address, '-Port', str(pairing['port']),
                        '-Program', str(runtime)], check=True, capture_output=True, text=True, timeout=30)
        evidence['firewall'] = {'name': 'AX206DashboardEngine-WSL', 'local_address': args.gateway,
                                'remote_address': linux_address, 'port': pairing['port']}
        code = read_json(paths.state / 'browser-access.json')['access_code']
        token = api('session', {'access_code': code})['token']
        before = api('status')
        evidence['before'] = before
        linux_info = subprocess.run(['wsl.exe', '-d', args.distro, '--exec', 'python3', '-c',
            'import pathlib; print(pathlib.Path.home()/".local/state/ax206-dashboard")'],
            check=True, capture_output=True, text=True, timeout=20)
        linux_state = linux_info.stdout.strip()
        invitation_file = report_path.parent / 'invitation.json'
        invitation = api('agent-invitations', {})
        write_json(invitation_file, {**invitation, 'endpoint': f'https://{args.gateway}:{pairing["port"]}',
                                    'ca_pem': Path(pairing['certificate']).read_text()})
        repository = Path(__file__).resolve().parents[1]
        launcher = '''import json,os,pathlib,subprocess,sys
from uuid import uuid4
from ax206_dashboard.agent_manage import pair,connect
from ax206_dashboard.pairing import private_directory
from ax206_dashboard.compatibility import local_agent_id
state=private_directory(pathlib.Path(sys.argv[1]))
credential=state/'pairing/credential.json'
active=json.loads(sys.argv[3])
invitation=json.loads(pathlib.Path(sys.argv[2]).read_text())
if credential.exists():
    record=json.loads(credential.read_text())
    if record['engine_id'] != invitation['engine_id']:
        raise ValueError('Existing credentials belong to another engine; leave them intact.')
    if record['agent_id'] not in active:
        credential.rename(credential.with_name('unaccepted-'+uuid4().hex+'.json'))
if not credential.exists():
    pair(state,sys.argv[2])
connect(state,once=True,telemetry=True)
pidfile=state/'agent.pid'
previous=int(pidfile.read_text()) if pidfile.exists() else None
running=False
if previous and pathlib.Path(f'/proc/{previous}/cmdline').exists():
    command=pathlib.Path(f'/proc/{previous}/cmdline').read_bytes()
    running=b'ax206_dashboard.agent_manage' in command and str(state).encode() in command
if not running:
    log=(state/'agent.log').open('a')
    process=subprocess.Popen([sys.executable,'-m','ax206_dashboard.agent_manage','connect','--installation',str(state),'--telemetry'],stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    pidfile.write_text(str(process.pid))
    previous=process.pid
print(json.dumps({'agent_id':local_agent_id(state),'pid':previous,'state':str(state)}))
'''
        enrollment = subprocess.run(['wsl.exe', '-d', args.distro, '--cd', mounted(repository),
                                     '--exec', 'python3', '-c', launcher, linux_state, mounted(invitation_file),
                                     json.dumps([agent['agent_id'] for agent in api('agents')['agents'] if not agent['revoked']])],
                                    check=True, capture_output=True, text=True, timeout=30)
        linux = json.loads(enrollment.stdout.strip().splitlines()[-1])
        evidence['linux'] = linux
        linux_id = linux['agent_id']
        wait_for(lambda: any(row['source_ref']['agent_id'] == linux_id and row['state'] == 'fresh'
                             for row in api('sources')['sources']))
        windows_id = before['agent']['agent_id']
        widgets = []
        for index, (owner, label) in enumerate(((windows_id, 'WINDOWS'), (linux_id, 'LINUX'))):
            widgets.append({'id': f'cpu-{index}', 'kind': 'READOUT', 'label': label + ' CPU', 'value': '', 'unit': '%',
                            'x': index * 240, 'y': 0, 'w': 240, 'h': 180,
                            'source_ref': {'version': 1, 'agent_id': owner, 'plugin_id': 'system-monitor',
                                           'source_id': 'CPU LOAD %'}})
            widgets.append({'id': f'ram-{index}', 'kind': 'METER', 'label': label + ' RAM', 'value': '', 'unit': '%',
                            'x': index * 240, 'y': 190, 'w': 240, 'h': 100,
                            'source_ref': {'version': 1, 'agent_id': owner, 'plugin_id': 'system-monitor',
                                           'source_id': 'RAM USED'}})
        canvases = paths.library / 'canvases'
        canvases.mkdir(exist_ok=True)
        canvas_file = canvases / 'windows-linux-service.canvas.json'
        if canvas_file.exists():
            write_json(report_path.parent / 'mixed-canvas-before.json', read_json(canvas_file))
        write_json(canvas_file, {'format': 'ax206-canvas', 'version': 1, 'name': 'Windows + Linux',
                                 'size': [480, 320], 'widgets': widgets})
        design = next(row for row in api('designs')['designs'] if row['name'] == 'Windows + Linux')
        targets = [panel for panel in before['panels'] if panel['display_ref']['device_key'] in ('port:2:8.1', 'port:2:8.4')]
        if len(targets) != 2:
            raise RuntimeError('Both calibrated workstation panels are required for this verification.')
        for panel in targets:
            current = api('status')
            api('push', {'epoch': current['epoch'], 'revision': current['revision'], 'design_id': design['id'],
                         'display_ref': panel['display_ref']})
        observed = {panel['name']: [] for panel in targets}
        started = time.monotonic()
        while time.monotonic() - started < 8:
            for panel in api('status')['panels']:
                writes = observed.get(panel['name'])
                stamp = panel['last_write']
                if writes is not None and stamp and (not writes or writes[-1] != stamp):
                    writes.append(stamp)
            time.sleep(.2)
        if any(len(writes) < 4 for writes in observed.values()):
            raise RuntimeError('Both panels must confirm at least four distinct driver writes.')
        evidence['writes'] = observed
        if args.verify_recovery:
            signal_agent = '''import os,pathlib,signal,sys
pid=int(sys.argv[1]); state=sys.argv[2]
command=pathlib.Path(f'/proc/{pid}/cmdline').read_bytes()
if b'ax206_dashboard.agent_manage' not in command or state.encode() not in command:
    raise ValueError('The PID no longer belongs to this agent.')
os.kill(pid,signal.SIGSTOP if sys.argv[3]=='pause' else signal.SIGCONT)
'''

            def signal_linux(action):
                subprocess.run(['wsl.exe', '-d', args.distro, '--exec', 'python3', '-c', signal_agent,
                                str(linux['pid']), linux_state, action],
                               check=True, capture_output=True, text=True, timeout=15)

            def cpu_state():
                return next(row for row in api('sources')['sources']
                            if row['source_ref']['agent_id'] == linux_id and
                            row['source_ref']['source_id'] == 'CPU LOAD %')

            before_gap = {panel['name']: panel['last_write'] for panel in api('status')['panels']}
            signal_linux('pause')
            try:
                wait_for(lambda: cpu_state()['state'] == 'stale')
                stale = cpu_state()
                if stale['value'] is not None or stale['history']:
                    raise RuntimeError('Stale Linux data was retained as a live reading.')
                wait_for(lambda: all(panel['last_write'] != before_gap[panel['name']]
                                     for panel in api('status')['panels'] if panel['name'] in before_gap))
            finally:
                signal_linux('resume')
            wait_for(lambda: cpu_state()['state'] == 'fresh')
            evidence['linux_pause_resume'] = {'stale_cleared_values': True,
                'windows_output_continued': True, 'recovered_history_length': len(cpu_state()['history'])}
            manage('restart')
            token = api('session', {'access_code': code})['token']
            wait_for(lambda: any(row['source_ref']['agent_id'] == linux_id and row['state'] == 'fresh'
                                 for row in api('sources')['sources']))
            def restored_panels():
                selected = [panel for panel in api('status')['panels'] if panel['name'] in observed]
                return (selected if len(selected) == len(observed) and
                        all(panel['last_write'] and panel['assignment'] == 'dashboard' for panel in selected) else None)

            wait_for(restored_panels)
            evidence['service_restart_restored_both_panels_and_linux'] = True
        evidence['sources'] = [row for row in api('sources')['sources'] if row['source_ref']['source_id']
                               in ('CPU LOAD %', 'RAM USED', 'HOST NAME', 'SYSTEM UPTIME')]
        evidence['after'] = api('status')
        evidence['phase'] = 'paired-and-streaming'
        evidence['result'] = 'passed'
    except Exception as exc:
        evidence['error'] = (f'WSL/helper command failed: {exc.stderr.strip()}'
                             if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else str(exc))
        raise
    finally:
        write_json(report_path, evidence)
    return evidence


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--distro', default='AlmaLinux-10')
    parser.add_argument('--gateway', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--verify-recovery', action='store_true')
    args = parser.parse_args()
    try:
        result = pair_service(args)
        print('Installed service and WSL agent paired; mixed dashboards confirmed on both panels.')
    except Exception as exc:
        parser.exit(1, f'Installed service pairing failed: {exc}\n')
