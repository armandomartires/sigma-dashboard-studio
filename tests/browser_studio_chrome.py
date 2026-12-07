"""Opt-in browser checks. Run with pytest tests/browser_studio_chrome.py."""

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
from secrets import token_urlsafe
from types import SimpleNamespace
from uuid import uuid4

import pytest

from ax206_dashboard import service_runtime
from ax206_dashboard.agent_transport import AgentClient
from ax206_dashboard.display_power import DisplayPower
from ax206_dashboard.sensors import SystemSampler
from ax206_dashboard.state_json import read_json, write_json
from ax206_dashboard.studio_desktop import StudioDesktop
from test_pairing import certificate  # noqa: F401 (fixture)
from test_studio_api import KEYS, eventually, service, stage  # noqa: F401 (fixture)


def chrome_path():
    if explicit := os.environ.get('AX206_TEST_CHROME'):
        path = shutil.which(explicit)
        if not path:
            pytest.fail('AX206_TEST_CHROME must point to a Chrome or Chromium executable.')
        return path
    for binary in ('google-chrome', 'chrome', 'chromium', 'chromium-browser'):
        if path := shutil.which(binary):
            return path
    for folder in ('LOCALAPPDATA', 'ProgramFiles', 'ProgramFiles(x86)'):
        if root := os.environ.get(folder):
            path = Path(root) / 'Google/Chrome/Application/chrome.exe'
            if path.is_file():
                return str(path)
    mac = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    if mac.is_file():
        return str(mac)
    pytest.fail('Chrome or Chromium is required. Set AX206_TEST_CHROME to its executable.')


def test_studio_chrome_baseline(stage, tmp_path, monkeypatch):
    node = shutil.which('node')
    if not node:
        pytest.fail('Node.js 22 or later is required for the Chrome checks.')
    chrome = chrome_path()
    (stage[0] / 'discovery').mkdir(exist_ok=True)
    monkeypatch.setattr(service_runtime, 'StudioDesktop',
                        lambda path, prefs: StudioDesktop(path, prefs, startup_mode=lambda: 'automatic'))
    sensor_rows = {
        'cpu-temp': {'number': 42.5, 'decimals': 1, 'hardware': 'Fixture CPU',
                     'path': '/fixture/cpu/temp', 'provider': 'Fixture provider'},
    }
    sampler = SystemSampler(SimpleNamespace(read=lambda **_: sensor_rows, agent_cpu=lambda: None))
    with service(stage, display_power=DisplayPower(native_sleep=True, native_shutdown=True),
                 sampler=sampler) as (browser, code, _attached, _devices):
        browser.unlock(code)
        state = browser.get('status')
        refs = {row['display_ref']['device_key']: row['display_ref'] for row in state['panels']}
        document = {
            'format': 'ax206-canvas', 'version': 1, 'name': 'Browser test',
            'size': [480, 320],
            'widgets': [{'id': 'voltage', 'kind': 'READOUT', 'label': 'Voltage', 'value': '17',
                         'unit': 'V', 'x': 10, 'y': 35, 'w': 240, 'h': 120}],
        }
        write_json(stage[0] / 'library/canvases/operator.canvas.json', document)
        source = next(row for row in browser.get('sources')['sources'] if row['field_id'] == 'cpu-temp')
        saved = {**document, 'name': 'Thermal dashboard', 'widgets': [
            {**document['widgets'][0], 'label': 'Temperature gauge', 'source_ref': source['source_ref']},
        ]}
        assert browser.call('/api/v1/library/canvases', 'POST', {'document': saved})[0] == 201
        for key in KEYS:
            code_status, _ = browser.call('/api/v1/push-draft', 'POST', {
                'epoch': state['epoch'], 'revision': state['revision'],
                'document': document, 'display_ref': refs[key],
            }, {'Idempotency-Key': str(uuid4())})
            assert code_status == 200
            state = browser.get('status')
        arrangements = browser.get('library/mosaics')
        code_status, _ = browser.call('/api/v1/library/mosaics', 'POST', {
            'revision': arrangements['revision'], 'name': 'Desk Wall', 'replace': False,
            'arrangement': {'layout_id': '2x1', 'slots': [refs[key] for key in KEYS],
                            'compensate': True, 'bezel_gap': 24},
        })
        assert code_status == 200

        def baseline():
            state = browser.get('status')
            return state if all(row['attached'] and row['last_write'] for row in state['panels']) else None

        state = eventually(baseline)
        path = stage[0] / 'library/layouts/assignments.json'
        original = path.read_bytes()
        harness = Path(__file__).with_name('browser_studio_chrome.mjs')
        result = subprocess.run([node, str(harness)], input=json.dumps({
            'url': browser.origin, 'code': code, 'chrome': chrome,
            'profile': str(tmp_path / 'chrome-profile'),
            'noSandbox': os.environ.get('AX206_TEST_CHROME_NO_SANDBOX') == '1',
        }), encoding='utf-8', capture_output=True, timeout=90)
        assert result.returncode == 0, f'{result.stdout}\n{result.stderr}'
        if os.name == 'nt':
            eventually(lambda: read_json(stage[0] / 'discovery/general.json')['browser_until'] == 0)
        assert path.read_bytes() == original
        after = browser.get('status')
        assert after['revision'] == state['revision']
        assert all(row['assignment'] == 'dashboard' for row in after['panels'])


def test_studio_chrome_overlay_card(stage, certificate, tmp_path):
    cert, key = certificate
    _, config, _ = stage
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    write_json(config, {**read_json(config), 'pairing': {
        'host': '127.0.0.1', 'port': port, 'certificate': str(cert), 'key': str(key)}})
    with service(stage) as (browser, code, _, _):
        browser.unlock(code)
        _, invite = browser.call('/api/v1/agent-invitations', 'POST', {})
        agent = AgentClient(f'https://localhost:{port}', cert.read_text(), invite['engine_id'])
        body = {'agent_id': str(uuid4()), 'hostname': 'Test workstation', 'versions': [1],
                'invitation': invite['invitation'], 'credential': token_urlsafe(32), 'features': ['output']}
        agent.call('enroll', body)
        session = agent.call('connect', body)['session']
        agent.call('outputs', {'agent_id': body['agent_id'], 'outputs': [], 'overlay_version': 6, 'overlay_monitors': {
            'Display 1 [fixture]': {'enabled': False, 'corner': 'Top right', 'size': 100, 'transparency': 0,
                                    'screen': {'width': 3440, 'height': 1440, 'drawer_edge': None}}}}, session)
        local = [row['display_ref'] for row in browser.get('status')['panels']]
        design = browser.get('designs')['designs'][0]['id']
        for ref in local:
            current = browser.get('status')
            response, _ = browser.call('/api/v1/push', 'POST', {
                **{field: current[field] for field in ('epoch', 'revision')}, 'design_id': design, 'display_ref': ref,
            }, {'Idempotency-Key': str(uuid4())})
            assert response == 200
        baseline = {row['display_ref']['device_key']: row['assignment_revision'] for row in browser.get('status')['panels']}
        harness = Path(__file__).with_name('browser_studio_chrome.mjs')
        result = subprocess.run([shutil.which('node'), str(harness)], input=json.dumps({
            'url': browser.origin, 'code': code, 'chrome': chrome_path(), 'overlay': True,
            'profile': str(tmp_path / 'chrome-overlay-profile'),
            'noSandbox': os.environ.get('AX206_TEST_CHROME_NO_SANDBOX') == '1',
        }), encoding='utf-8', capture_output=True, timeout=90)
        assert result.returncode == 0, f'{result.stdout}\n{result.stderr}'
        after = browser.get('status')['panels']
        revisions = {row['display_ref']['device_key']: row['assignment_revision'] for row in after}
        assert revisions.keys() == baseline.keys()
        assert revisions[KEYS[0]] > baseline[KEYS[0]]
        assert revisions[KEYS[1]] == baseline[KEYS[1]]
        assert all(row['last_write'] and not row['write_error'] for row in after)
