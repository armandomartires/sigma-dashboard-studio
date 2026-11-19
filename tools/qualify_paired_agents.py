"""Qualify a WSL2 telemetry agent against an isolated Windows engine installation.

Default output uses fake panels. --hardware explicitly uses this workstation's
saved panels under the normal machine-wide output lock. Original state is read
only. All generated credentials and reports stay in the new output directory.
"""

import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
from http.client import HTTPConnection
import json
from pathlib import Path
import socket
import subprocess
import sys
from threading import Event, Thread
import time
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ax206_dashboard.compatibility import local_agent_id
from ax206_dashboard.driver import DisplaySessions
from ax206_dashboard.fake import FakeDisplay
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.pairing import private_directory
from ax206_dashboard.panels import PanelSighting
from ax206_dashboard.service_data import read_json, stage_import, write_json
from ax206_dashboard.service_runtime import run_service
from ax206_dashboard.windows_output import windows_output


def wait_for(check, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(.1)
    raise TimeoutError('Qualification state did not arrive before its deadline.')


def free_port():
    with socket.socket() as probe:
        probe.bind(('0.0.0.0', 0))
        return probe.getsockname()[1]


def linux_path(path):
    path = Path(path).resolve()
    return '/mnt/' + path.drive[0].lower() + '/' + path.as_posix()[3:]


def process_memory():
    import ctypes as ct
    from ctypes import wintypes as wt

    class Counters(ct.Structure):
        _fields_ = [('cb', wt.DWORD), ('faults', wt.DWORD)] + [(name, ct.c_size_t) for name in
            ('peak_working_set', 'working_set', 'peak_paged', 'paged', 'peak_nonpaged', 'nonpaged',
             'pagefile', 'peak_pagefile', 'private_bytes')]
    counter = Counters()
    counter.cb = ct.sizeof(counter)
    kernel, api = ct.WinDLL('kernel32'), ct.WinDLL('psapi')
    kernel.GetCurrentProcess.restype = wt.HANDLE
    api.GetProcessMemoryInfo.argtypes = (wt.HANDLE, wt.LPVOID, wt.DWORD)
    if not api.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ct.byref(counter), counter.cb):
        raise ct.WinError()
    return {name: getattr(counter, name) for name in ('peak_working_set', 'working_set', 'private_bytes')}


def qualify(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    private = private_directory(output / 'private')
    installation = output / 'engine'
    stage_import(installation, installation)
    if args.hardware:
        panels = read_json(Path('displays.json'))
    else:
        panels = {'displays': [{'name': name, 'key': f'port:fake:{index}', 'backlight': 100, 'orientation': 0}
                               for index, name in enumerate(('Left', 'Right'))]}
    write_json(installation / 'state/displays.json', panels)
    write_json(installation / 'state/plugins.json', {'weather': {'enabled': False}})
    cert, key = private / 'certificate.pem', private / 'engine.key.pem'
    openssl = Path('C:/Program Files/Git/usr/bin/openssl.exe')
    subprocess.run([str(openssl), 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(key),
                    '-out', str(cert), '-days', '2', '-subj', '/CN=localhost',
                    '-addext', f'subjectAltName=DNS:localhost,IP:127.0.0.1,IP:{args.gateway}'],
                   capture_output=True, check=True, timeout=20)
    config = installation / 'config/service.json'
    port, browser_port = free_port(), free_port()
    write_json(config, {**read_json(config), 'browser_port': browser_port, 'pairing': {
        'host': args.gateway, 'port': port, 'certificate': str(cert), 'key': str(key)}})
    ready, stopped = Event(), Event()
    failures = []
    token = None
    linux_process = None
    engine_id = local_agent_id(installation / 'state')
    linux_state = '/tmp/ax206-s004-' + uuid4().hex

    def fake_agent(state):
        return LocalAgent(local_agent_id(state), sampler=__import__(
            'ax206_dashboard.sensors', fromlist=['LiveSystemSampler']).LiveSystemSampler(),
            sessions=DisplaySessions(FakeDisplay), scan=lambda: [PanelSighting(
                row['key'], None, row['key']) for row in panels['displays']])

    def engine():
        try:
            run_service(config, stopped, ready.set, identity={'qualification': 'WSL2'},
                        ownership=windows_output if args.hardware else nullcontext,
                        agent_factory=LocalAgent.for_installation if args.hardware else fake_agent,
                        enable_browser=True)
        except Exception as exc:
            failures.append(str(exc))
            ready.set()

    def call(resource, body=None):
        connection = HTTPConnection('127.0.0.1', browser_port, timeout=6)
        headers = {'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{browser_port}'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        if resource in ('push', 'stop'):
            headers['Idempotency-Key'] = str(uuid4())
        try:
            connection.request('POST' if body is not None else 'GET', '/api/v1/' + resource,
                               json.dumps(body) if body is not None else None, headers)
            response = connection.getresponse()
            value = json.loads(response.read())
            if response.status not in (200, 201):
                raise ValueError(f'{resource}: {value.get("error", {}).get("message", "request failed")}')
            return value
        finally:
            connection.close()

    thread = Thread(target=engine, daemon=True)
    thread.start()
    report = {'started_at': datetime.now(timezone.utc).isoformat(), 'distro': args.distro,
              'output': 'physical AX206' if args.hardware else 'fake AX206', 'result': 'failed'}
    try:
        if not ready.wait(20) or failures:
            raise RuntimeError(f'Engine initialization failed: {failures}')
        active = read_json(installation / 'state/service-verification.json')
        if active.get('pairing', {}).get('state') != 'listening':
            raise RuntimeError('Pairing listener did not start.')
        browser_port = active['browser']['port']
        token = call('session', {'access_code': read_json(installation / 'state/browser-access.json')['access_code']})['token']
        invitation = call('agent-invitations', {})
        invite_file = private / 'invitation.json'
        write_json(invite_file, {**invitation, 'endpoint': f'https://{args.gateway}:{port}', 'ca_pem': cert.read_text()})
        base = ['wsl.exe', '-d', args.distro, '--cd', linux_path(Path.cwd()), '--exec', 'python3',
                '-m', 'ax206_dashboard.agent_manage']
        pairing = subprocess.run([*base, 'pair', '--installation', linux_state,
                                  '--invitation', linux_path(invite_file)], capture_output=True, text=True, timeout=25)
        if pairing.returncode:
            raise RuntimeError('Linux enrollment failed: ' + pairing.stderr.strip())
        linux_log = (private / 'linux-agent.log').open('w', encoding='utf-8')
        linux_process = subprocess.Popen([*base, 'connect', '--installation', linux_state, '--telemetry'],
                                         stdout=linux_log, stderr=subprocess.STDOUT,
                                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        remote = wait_for(lambda: next((row for row in call('sources')['sources']
                                        if row['source_ref']['agent_id'] != engine_id and row['state'] == 'fresh'), None))
        linux_id = remote['source_ref']['agent_id']
        report['linux_agent_id'] = linux_id
        widgets = [{'id': f'cpu-{index}', 'kind': 'READOUT', 'label': f'{label} CPU', 'unit': '%',
                    'value': '', 'x': index * 240, 'y': 0, 'w': 240, 'h': 200,
                    'source_ref': {'version': 1, 'agent_id': agent, 'plugin_id': 'system-monitor', 'source_id': 'CPU LOAD %'}}
                   for index, (agent, label) in enumerate(((engine_id, 'WINDOWS'), (linux_id, 'LINUX')))]
        (installation / 'library/canvases').mkdir(exist_ok=True)
        write_json(installation / 'library/canvases/mixed.canvas.json', {
            'format': 'ax206-canvas', 'version': 1, 'name': 'WSL qualification', 'size': [480, 320], 'widgets': widgets})
        design = next(row for row in call('designs')['designs'] if row['name'] == 'WSL qualification')
        measurements = []
        for count in (1, 2):
            status = call('status')
            selected = status['panels'][:count]
            for panel in selected:
                current = call('status')
                call('push', {'epoch': current['epoch'], 'revision': current['revision'],
                              'display_ref': panel['display_ref'], 'design_id': design['id']})
            previous = {}
            observed = {panel['name']: [] for panel in selected}
            started = time.monotonic()
            while time.monotonic() - started < 7:
                for panel in call('status')['panels']:
                    stamp = panel['last_write']
                    if panel['name'] in observed and stamp and previous.get(panel['name']) != stamp:
                        previous[panel['name']] = stamp
                        observed[panel['name']].append(stamp)
                time.sleep(.1)
            if any(len(times) < 3 for times in observed.values()):
                raise RuntimeError('An assigned panel did not sustain frame delivery.')
            measurements.append({'panels': count, 'seconds': round(time.monotonic() - started, 3),
                                 'writes': {name: len(times) for name, times in observed.items()},
                                 'write_times': observed})
        report['measurements'] = measurements
        # Revoke Linux while panels continue; the engine must clear only its readings.
        before = call('status')['panels'][0]['last_write']
        call('agent-revoke', {'agent_id': linux_id})
        wait_for(lambda: not any(row['source_ref']['agent_id'] == linux_id for row in call('sources')['sources']))
        wait_for(lambda: call('status')['panels'][0]['last_write'] != before)
        report['revoked_linux_while_windows_output_continued'] = True
        report['engine_memory_bytes'] = process_memory()
        report['result'] = 'passed'
    except Exception as exc:
        report['error'] = str(exc)
        raise
    finally:
        if token:
            try:
                if report.get('linux_agent_id'):
                    call('agent-revoke', {'agent_id': report['linux_agent_id']})
                current = call('status')
                call('stop', {name: current[name] for name in ('epoch', 'revision')})
            except Exception:
                pass
        if linux_process is not None:
            linux_process.terminate()
            try:
                linux_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                linux_process.kill()
            linux_log.close()
        stopped.set()
        thread.join(12)
        report['engine_closed'] = not thread.is_alive()
        verification = installation / 'state/service-verification.json'
        if verification.exists():
            report['pairing_traffic'] = read_json(verification).get('pairing_traffic')
        write_json(output / 'report.json', report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--distro', default='AlmaLinux-10')
    parser.add_argument('--gateway', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--hardware', action='store_true')
    arguments = parser.parse_args()
    try:
        result = qualify(arguments)
        print(json.dumps(result, indent=2))
    except Exception as exc:
        parser.exit(1, f'Qualification failed: {exc}\n')
