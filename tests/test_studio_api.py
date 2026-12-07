"""Loopback contract tests using the service runtime and two fake AX206 panels."""

from contextlib import contextmanager, nullcontext
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.client import HTTPConnection
from io import BytesIO
import json
import logging
from pathlib import Path
import re
import shutil
import socket
from threading import Event, Thread
import time
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import pytest
from PIL import Image

from ax206_dashboard.compatibility import local_agent_id
from ax206_dashboard.display_power import DisplayPower
from ax206_dashboard.driver import DisplaySessions
from ax206_dashboard.fake import FakeDisplay
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.panels import PanelSighting
from ax206_dashboard.packets import solid_rgb565
from ax206_dashboard.render import frame_image
from ax206_dashboard.service_data import read_json, stage_import, write_json
from ax206_dashboard.service_runtime import run_service
from ax206_dashboard.studio_http import browser_access


KEYS = ('port:2:8.1', 'port:2:8.4')


def eventually(check, timeout=9):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(.025)
    pytest.fail('The expected Studio state did not arrive.')


class Browser:
    def __init__(self, url):
        parts = urlsplit(url)
        self.origin = f'{parts.scheme}://{parts.netloc}'
        self.host = parts.netloc
        self.token = None

    def call(self, resource, method='GET', data=None, headers=None):
        request = {}
        if self.token:
            request['Authorization'] = f'Bearer {self.token}'
        if data is not None:
            request.update({'Origin': self.origin, 'Content-Type': 'application/json'})
        request.update(headers or {})
        client = HTTPConnection(self.host, timeout=6)
        try:
            client.request(method, resource, json.dumps(data) if data is not None else None, request)
            response = client.getresponse()
            content = response.read()
            if response.getheader('Content-Type', '').startswith('application/json'):
                content = json.loads(content)
            return response.status, content
        finally:
            client.close()

    def get(self, resource):
        status, data = self.call(f'/api/v1/{resource}')
        assert status == 200, data
        return data

    def unlock(self, code):
        status, data = self.call('/api/v1/session', 'POST', {'access_code': code})
        assert status == 201, data
        self.token = data['token']


@pytest.fixture
def stage(tmp_path):
    source = tmp_path / 'Studio'
    library = source / 'library'
    canvases = library / 'canvases'
    canvases.mkdir(parents=True)
    legacy = Path(__file__).with_name('fixtures') / 'legacy_studio'
    shutil.copyfile(legacy / 'displays-v1.json', source / 'displays.json')
    template = next(Path(__file__).resolve().parents[1].glob('ax206_dashboard/templates/*.canvas.json'))
    shutil.copyfile(template, canvases / 'operator.canvas.json')
    write_json(source / 'settings.json', {'restore_dashboards': True, 'library_folder': str(library)})
    write_json(source / 'plugins.json', {'weather': {'enabled': False}})
    local_agent_id(source)
    output = tmp_path / 'service'
    stage_import(output, output, installation=source)
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    config = output / 'config' / 'service.json'
    write_json(config, {**read_json(config), 'browser_port': port})
    return output, config, port


@contextmanager
def service(stage, display_factory=FakeDisplay, *, display_power=None, sampler=None):
    output, config, _port = stage
    ready, stopped = Event(), Event()
    attached = set(KEYS)
    devices = {}
    errors = []

    def factory(state):
        def device(key):
            panel = display_factory(key)
            devices[key] = panel
            return panel

        return LocalAgent(local_agent_id(state), sampler=sampler, sessions=DisplaySessions(device),
                          scan=lambda: [PanelSighting(key, None, key, '2.10') for key in tuple(attached)])

    def start():
        try:
            run_service(config, stopped, ready.set, identity={'fake': True}, ownership=nullcontext,
                        agent_factory=factory, enable_browser=True, display_power=display_power)
        except Exception as exc:
            errors.append(exc)
            ready.set()

    thread = Thread(target=start, daemon=True)
    thread.start()
    try:
        assert ready.wait(7) and not errors, errors
        verification = read_json(output / 'state' / 'service-verification.json')
        assert verification['browser']['state'] == 'listening', verification
        browser = Browser(verification['browser']['url'])
        yield browser, browser_access(output / 'state'), attached, devices
    finally:
        stopped.set()
        thread.join(9)
    assert not thread.is_alive() and not errors, errors


def write_count(devices, key):
    panel = devices.get(key)
    return sum(isinstance(event, tuple) and event[0] == 'frame' for event in panel.events) if panel else 0


def test_browser_settings_validate_persist_and_scope_changes(stage):
    root, _, _ = stage
    assignments = root / 'library/layouts/assignments.json'
    desktop_settings = root / 'state/settings.json'
    desktop_before = desktop_settings.read_bytes()
    with service(stage) as (browser, code, _, _):
        assert browser.call('/api/v1/settings')[0] == 401
        assert browser.call('/api/v1/settings/log')[0] == 401
        browser.unlock(code)
        settings = browser.get('settings')
        before = assignments.read_bytes()

        def update(action, **fields):
            return browser.call('/api/v1/settings', 'POST', {'action': action, 'revision': settings['revision'], **fields})

        assert update('save', changes={'theme': 'invalid'})[0] == 400
        assert update('save', changes={'log_folder': '../../secret'})[0] == 400
        assert update('save', changes={'access_token': 'fixture'})[0] == 400
        assert update('save', changes={'proxy_mode': 'manual'})[0] == 400
        assert update('save', changes={'logging_level': 'TRACE'})[0] == 400
        status, saved = update('save', changes={'theme': 'light', 'allow_remote_sources': False,
                                               'restore_dashboards': False, 'max_file_mb': 20, 'proxy_mode': 'none'})
        assert status == 200 and saved['preferences']['theme'] == 'light'
        assert update('save', changes={'theme': 'dark'})[0] == 409
        settings = saved
        assert browser.call('/api/v1/weather/places?query=Paris')[0] == 403
        exported = browser.get('settings/export')
        assert 'log_folder' not in exported['preferences'] and 'access_token' not in exported['preferences']
        assert browser.get('settings/log')['name'] == 'ax206-engine.log'
        assert browser.get('settings/about')['facts']['version']
        status, settings = update('reset', section='appearance')
        assert status == 200 and settings['preferences']['theme'] == 'dark'
        assert settings['preferences']['allow_remote_sources'] is False
        status, settings = update('import', document=exported)
        assert status == 200 and settings['preferences']['theme'] == 'light'
        assert assignments.read_bytes() == before
        assert desktop_settings.read_bytes() == desktop_before

    with service(stage) as (browser, code, _, _):
        browser.unlock(code)
        assert browser.get('settings')['preferences'] == exported['preferences']
        assert read_json(root / 'state/service-verification.json')['restore_assignments'] is False


def test_browser_log_levels_only_gate_verbose_logging(stage):
    logger = logging.getLogger('ax206_dashboard')
    with service(stage) as (browser, code, _, _):
        browser.unlock(code)
        snapshot = browser.get('settings')

        def save(expected=200, **changes):
            nonlocal snapshot
            status, result = browser.call('/api/v1/settings', 'POST', {
                'revision': snapshot['revision'], 'action': 'save', 'changes': changes,
            })
            assert status == expected, result
            if status == 200:
                snapshot = result
            else:
                assert browser.get('settings') == snapshot

        def effective(level):
            assert snapshot['effective_logging_level'] == level
            assert logger.getEffectiveLevel() == getattr(logging, level)

        for value, level in [('warn', 'WARNING'), ('ERROR', 'ERROR'), ('INFO', 'INFO')]:
            save(logging_level=value)
            effective(level)
        for level in ('debug', ' trace '):
            save(400, logging_level=level)
        save(developer_mode=True, logging_level='DEBUG')
        effective('DEBUG')
        save(logging_level='TRACE')
        effective('TRACE')
        save(developer_mode=False)
        effective('INFO')
        assert snapshot['preferences']['logging_level'] == 'TRACE'
        save(developer_mode=True)
        effective('TRACE')
        save(developer_mode=False)
        save(logging_level='ERROR')
        effective('ERROR')

    with service(stage) as (browser, code, _, _):
        browser.unlock(code)
        assert browser.get('settings')['effective_logging_level'] == 'ERROR'
        assert logger.getEffectiveLevel() == logging.ERROR


def test_unchanged_frame_setting_preserves_last_physical_write(stage, monkeypatch):
    from ax206_dashboard import driver

    now = [0]
    monkeypatch.setattr(driver, 'monotonic', lambda: now[0])
    with service(stage) as (browser, code, _, devices):
        browser.unlock(code)
        settings = browser.get('settings')
        assert browser.call('/api/v1/settings', 'POST', {
            'revision': settings['revision'], 'action': 'save', 'changes': {'changed_frames_only': True},
        })[0] == 200
        state = browser.get('status')
        panel = state['panels'][0]
        key = panel['display_ref']['device_key']
        assert browser.call('/api/v1/push-draft', 'POST', {
            'epoch': state['epoch'], 'revision': state['revision'], 'display_ref': panel['display_ref'],
            'document': {'format': 'ax206-canvas', 'version': 1, 'name': 'Static frame',
                         'size': [480, 320], 'widgets': []},
        }, {'Idempotency-Key': str(uuid4())})[0] == 200

        def display():
            return next(row for row in browser.get('status')['panels'] if row['display_ref']['device_key'] == key)

        first = eventually(lambda: display()['last_write'])
        time.sleep(1.2)
        assert display()['last_write'] == first and write_count(devices, key) == 1
        assert display()['fps'] == 0.2
        assert display()['firmware'] == '2.10'
        now[0] = 5
        eventually(lambda: display()['last_write'] != first)
        assert write_count(devices, key) == 2


def test_display_power_settings_apply_to_running_service(stage):
    wall = [datetime(2026, 12, 1, 21)]
    power = DisplayPower(local_time=lambda: wall[0], idle_seconds=lambda: 65, native_sleep=True)
    with service(stage, display_power=power) as (browser, code, _, _):
        browser.unlock(code)
        settings = browser.get('settings')
        assert settings['preferences']['dim_after_minutes'] == 0
        assert settings['preferences']['sleep_behavior'] == 'keep'
        assert settings['preferences']['night_start'] == '23:00'
        assert settings['preferences']['night_end'] == '07:00'
        assert settings['preferences']['night_brightness_cap'] == 10
        for invalid in ({'night_start': '24:00'}, {'night_end': '7:00'},
                        {'night_end': '07:00:00'}, {'night_start': None},
                        {'night_brightness_cap': True}, {'night_brightness_cap': 101}):
            assert browser.call('/api/v1/settings', 'POST', {
                'revision': settings['revision'], 'action': 'save', 'changes': invalid,
            })[0] == 400
        status, saved = browser.call('/api/v1/settings', 'POST', {
            'revision': settings['revision'], 'action': 'save',
            'changes': {'dim_after_minutes': 1, 'sleep_behavior': 'off', 'night_schedule': True,
                        'night_start': '22:15', 'night_end': '05:40', 'night_brightness_cap': 17},
        })
        assert status == 200 and saved['preferences']['night_schedule']

        def mode():
            return browser.get('status')['display_power']['mode']

        eventually(lambda: mode() == 'idle')
        wall[0] = wall[0].replace(hour=22, minute=15)
        eventually(lambda: mode() == 'night')
        assert power.state.level == 17
        assert browser.call('/api/v1/settings', 'POST', {
            'revision': saved['revision'], 'action': 'save', 'changes': {'night_brightness_cap': 5},
        })[0] == 200
        eventually(lambda: power.state.level == 5)
        power.set_sleeping(True)
        eventually(lambda: mode() == 'sleep-off')
        power.set_sleeping(False)
        eventually(lambda: mode() == 'night')

    with service(stage, display_power=DisplayPower(local_time=lambda: wall[0])) as (browser, code, _, _):
        browser.unlock(code)
        settings = browser.get('settings')['preferences']
        assert (settings['night_start'], settings['night_end'], settings['night_brightness_cap']) == ('22:15', '05:40', 5)


def test_timestamp_frames_restore_both_dashboards_on_wake_and_startup(stage):
    wall = datetime(2026, 12, 4, 17, 26)
    power = DisplayPower(local_time=lambda: wall, native_sleep=True, native_shutdown=True)
    with service(stage, RecordedDisplay, display_power=power) as (browser, code, _, devices):
        browser.unlock(code)

        def active_inventory():
            state = browser.get('status')
            return state if all(row['attached'] for row in state['panels']) else None

        state = eventually(active_inventory)
        assert state['display_power']['shutdown_available']
        for panel in state['panels']:
            current = browser.get('status')
            assert browser.call('/api/v1/push-draft', 'POST', {
                'epoch': current['epoch'], 'revision': current['revision'], 'display_ref': panel['display_ref'],
                'document': {'format': 'ax206-canvas', 'version': 1, 'name': 'Shutdown test',
                             'size': [480, 320], 'widgets': []},
            }, {'Idempotency-Key': str(uuid4())})[0] == 200
        eventually(lambda: all(write_count(devices, key) for key in KEYS))
        before = {key: devices[key].pixels for key in KEYS}
        settings = browser.get('settings')
        assert settings['preferences']['shutdown_timestamp'] is False
        assert browser.call('/api/v1/settings', 'POST', {
            'revision': settings['revision'], 'action': 'save', 'changes': {'shutdown_timestamp': 1},
        })[0] == 400
        assert browser.call('/api/v1/settings', 'POST', {
            'revision': settings['revision'], 'action': 'save',
            'changes': {'sleep_behavior': 'clock', 'shutdown_timestamp': True},
        })[0] == 200
        eventually(lambda: power.shutdown_timestamp)
        power.set_sleeping(True, wait=1.1)
        assert power.delivered.is_set()
        assert all(devices[key].pixels != before[key] for key in KEYS)
        power.set_sleeping(False)
        eventually(lambda: all(devices[key].pixels == before[key] for key in KEYS))

        power.set_shutting_down(wait=1.1)
        assert power.delivered.is_set()
        assert power.state.mode == 'shutdown-clock'
        assert power.state.clock == '17:26'
        assert power.state.clock_date.endswith('2026-12-04')
        assert all(devices[key].pixels != before[key] for key in KEYS)
        counts = {key: write_count(devices, key) for key in KEYS}
        time.sleep(1.25)
        assert {key: write_count(devices, key) for key in KEYS} == counts

    restarted_power = DisplayPower(local_time=lambda: wall, native_sleep=True, native_shutdown=True)
    with service(stage, RecordedDisplay, display_power=restarted_power) as (browser, code, _, devices):
        browser.unlock(code)
        eventually(lambda: all(write_count(devices, key) for key in KEYS))
        assert browser.get('status')['display_power']['mode'] == 'normal'
        assert {key: devices[key].pixels for key in KEYS} == before


def test_general_library_switch_keeps_canonical_assignments(stage):
    root, _, _ = stage
    assignments = root / 'library/layouts/assignments.json'
    with service(stage) as (browser, code, _, devices):
        browser.unlock(code)
        document = {'format': 'ax206-canvas', 'version': 1, 'name': 'Library switch',
                    'size': [480, 320], 'widgets': []}
        for key in KEYS:
            current = browser.get('status')
            panel = next(row for row in current['panels'] if row['display_ref']['device_key'] == key)
            assert browser.call('/api/v1/push-draft', 'POST', {
                'epoch': current['epoch'], 'revision': current['revision'], 'display_ref': panel['display_ref'],
                'document': document,
            }, {'Idempotency-Key': str(uuid4())})[0] == 200
        eventually(lambda: all(write_count(devices, key) > 0 for key in KEYS))
        original = assignments.read_bytes()
        settings = browser.get('settings')
        before = browser.get('library/canvases')['canvases']
        assert any(row['name'] == 'Browser test' or row['kind'] == 'canvas' for row in before)
        for name in ('../outside', 'C:\\Temp', 'con'):
            status, _ = browser.call('/api/v1/settings', 'POST', {
                'action': 'save', 'revision': settings['revision'], 'changes': {'library_profile': name},
            })
            assert status == 400
        status, saved = browser.call('/api/v1/settings', 'POST', {
            'action': 'save', 'revision': settings['revision'],
            'changes': {'library_profile': 'Renders', 'start_minimized': True, 'keep_in_tray': False},
        })
        assert status == 200 and saved['preferences']['library_profile'] == 'renders'
        assert saved['active_library_profile'] == 'default'
        assert browser.get('library/canvases')['canvases'] == before
        assert assignments.read_bytes() == original
    with service(stage) as (browser, code, _, devices):
        browser.unlock(code)
        assert browser.get('settings')['active_library_profile'] == 'renders'
        assert all(row['kind'] == 'template' for row in browser.get('library/canvases')['canvases'])
        eventually(lambda: all(write_count(devices, key) > 0 for key in KEYS))
        assert assignments.read_bytes() == original
        assert not (root / 'library/profiles/renders/layouts/assignments.json').exists()


def test_loopback_auth_supports_push_revision_preview_and_reconnect(stage):
    with service(stage) as (browser, code, attached, devices):
        entry_status, entry = browser.call('/')
        assert entry_status == 200 and b'Unlock Studio' in entry
        css_status, css = browser.call('/studio.css')
        assert css_status == 200
        assets = set(re.findall(rb'src="(/brand/[^"]+)"', entry))
        assets.update(re.findall(rb'url\("(/fonts/[^"]+)"\)', css))
        assert any(asset.endswith(b'.svg') for asset in assets)
        assert any(asset.endswith(b'.ttf') for asset in assets)
        for asset in assets:
            asset_status, payload = browser.call(asset.decode())
            assert asset_status == 200 and payload, asset
        assert browser.call('/api/v1/status')[0] == 401
        assert browser.call('/api/v1/session', 'POST', {'access_code': code}, {'Origin': 'https://other.invalid'})[0] == 403
        assert browser.call('/api/v1/status', headers={'Host': 'other.invalid'})[0] == 403
        assert browser.call('/api/v1/session', 'POST', {'access_code': 'wrong'})[0] == 401
        unlocked = browser.call('/api/v1/stop', 'POST', {'epoch': 'fake', 'revision': 0})
        assert unlocked[0] == 401 and not devices
        browser.unlock(code)
        before = browser.get('inventory')
        assert len(before['panels']) == 2
        assert browser.get('sources')['observed_at']
        design = browser.get('designs')['designs'][0]
        target = next(panel['display_ref'] for panel in before['panels'] if panel['display_ref']['device_key'] == KEYS[0])
        preview = browser.get('preview?' + urlencode({'design_id': design['id'], 'device_key': KEYS[0]}))
        assert preview.startswith(b'\x89PNG\r\n\x1a\n') and not devices
        body = {'epoch': before['epoch'], 'revision': before['revision'], 'design_id': design['id'], 'display_ref': target}
        identifier = {'Idempotency-Key': str(uuid4())}
        response = browser.call('/api/v1/push', 'POST', body, identifier)
        assert response[0] == 200, response
        assert browser.call('/api/v1/push', 'POST', body, identifier) == response
        assert browser.call('/api/v1/push', 'POST', body, {'Idempotency-Key': str(uuid4())})[1]['error']['code'] == 'stale_revision'
        assert browser.call('/api/v1/stop', 'POST', {'epoch': before['epoch'], 'revision': response[1]['revision']},
                            identifier)[1]['error']['code'] == 'idempotency_conflict'
        with socket.create_connection(('127.0.0.1', stage[2]), timeout=2):
            eventually(lambda: write_count(devices, KEYS[0]) >= 2)
        assert KEYS[1] not in devices
        after = browser.get('events?' + urlencode({'epoch': before['epoch'], 'after': before['cursor']}))
        assert not after['reset'] and any(
            row['last_write'] for event in after['events'] for row in event['status']['panels'])
        attached.remove(KEYS[0])
        eventually(lambda: not next(p['attached'] for p in browser.get('status')['panels'] if p['display_ref'] == target))
        attached.add(KEYS[0])
        eventually(lambda: next(p['attached'] for p in browser.get('status')['panels'] if p['display_ref'] == target))
        old_session, old_status = browser.token, browser.get('status')

    with service(stage) as (browser, code, _attached, devices):
        browser.token = old_session
        assert browser.call('/api/v1/status')[0] == 401
        browser.unlock(code)
        marker = browser.get('events?' + urlencode({'epoch': old_status['epoch'], 'after': old_status['cursor']}))
        assert marker['reset'] and marker['epoch'] != old_status['epoch']
        eventually(lambda: write_count(devices, KEYS[0]) > 0)
        status = browser.get('status')
        stop = browser.call('/api/v1/stop', 'POST', {key: status[key] for key in ('epoch', 'revision')},
                            {'Idempotency-Key': str(uuid4())})
        assert stop[0] == 200 and not any(panel['assignment'] for panel in browser.get('status')['panels'])

    with service(stage) as (browser, code, _attached, devices):
        browser.unlock(code)
        assert not any(panel['assignment'] for panel in browser.get('status')['panels'])
        time.sleep(.2)
        assert not devices


def test_busy_preferred_port_uses_another_loopback_port(stage):
    (stage[0] / 'discovery').mkdir()
    with socket.socket() as blocker:
        blocker.bind(('127.0.0.1', stage[2]))
        blocker.listen()
        with service(stage) as (browser, code, _attached, _devices):
            assert browser.host.startswith('127.0.0.1:') and not browser.host.endswith(f':{stage[2]}')
            browser.unlock(code)
            assert len(browser.get('status')['panels']) == 2
            from os import getpid

            address = read_json(stage[0] / 'discovery' / 'browser.json')
            assert address == {'version': 1, 'pid': getpid(), 'port': int(browser.host.split(':')[1])}


def test_canvas_library_copies_templates_and_detects_concurrent_saves(stage):
    collection = '/api/v1/library/canvases'
    with service(stage) as (browser, code, _attached, devices):
        assert browser.call(collection)[0] == 401
        browser.unlock(code)
        peer = Browser(browser.origin)
        peer.unlock(code)
        rows = browser.get('library/canvases')['canvases']
        imported = next(row for row in rows if row['kind'] == 'canvas')
        template = next(row for row in rows if row['kind'] == 'template')
        imported_url = 'library/canvas?' + urlencode({'id': imported['id']})
        template_url = 'library/canvas?' + urlencode({'id': template['id']})
        original = browser.get(template_url)
        assert imported['design_id'] == browser.get('designs')['designs'][0]['id']

        document = browser.get(imported_url)['document']
        assert browser.call(collection, 'POST', {'document': document}, {'Origin': 'https://other.invalid'})[0] == 403
        assert browser.call(collection, 'POST', {'document': {**document, 'widgets': None}})[0] == 400

        def update(client, name):
            return client.call(collection, 'POST', {
                'id': imported['id'], 'revision': imported['revision'],
                'document': {**document, 'name': name},
            })

        with ThreadPoolExecutor(max_workers=2) as workers:
            a = workers.submit(update, browser, 'First edit')
            b = workers.submit(update, peer, 'Second edit')
            responses = dict([a.result(), b.result()])
        assert set(responses) == {200, 409}, responses
        assert responses[409]['error']['code'] == 'canvas_conflict'
        saved = responses[200]
        assert saved['id'] == imported['id'] and saved['revision'] != imported['revision']
        assert peer.get(imported_url) == saved
        assert saved['document']['widgets'] == document['widgets']
        assert saved['design_id'] != imported['design_id']
        assert browser.get('designs')['designs'][0]['id'] == saved['design_id']

        copy = {**original['document'], 'name': 'Template copy'}
        assert browser.call(collection, 'POST', {'id': template['id'], 'revision': template['revision'],
                                                  'document': copy})[0] == 409
        status, created = browser.call(collection, 'POST', {'document': copy})
        assert status == 201 and created['kind'] == 'canvas' and created['id'] != template['id']
        assert browser.get(template_url) == original
        assert not devices

    with service(stage) as (browser, code, _attached, _devices):
        browser.unlock(code)
        assert browser.get(imported_url) == saved
        assert browser.get('library/canvas?' + urlencode({'id': created['id']})) == created


def test_plugin_presets_and_qualified_saved_compounds_round_trip(stage):
    with service(stage) as (browser, code, _attached, _devices):
        browser.unlock(code)
        source = next(row for row in browser.get('sources')['sources'] if row['field_id'] == 'cpu-load')
        leaf = {'id': 'child', 'kind': 'READOUT', 'label': 'CPU', 'x': 0, 'y': 0, 'w': 40, 'h': 18,
                'source_ref': source['source_ref'], 'style': {'version': 1, 'align': 'left'}}
        widget = {'id': 'compound', 'kind': 'COMPOUND', 'label': 'Host', 'x': 10, 'y': 10, 'w': 40, 'h': 18,
                  'compound': {'version': 1, 'size': [40, 18], 'children': [leaf]}}
        result, saved = browser.call('/api/v1/library/widgets', 'POST', {'name': 'Host', 'widget': widget})
        assert result == 201
        assert saved['widget']['compound']['children'][0]['source_ref'] == source['source_ref']
        assert saved['widget']['x'] == 0
        assert browser.call('/api/v1/library/widgets', 'POST', {'name': 'host', 'widget': widget})[0] == 409
        defaults = browser.get('library/defaults')
        body = {'revision': defaults['revision'], 'kind': 'READOUT', 'preset': {'w': 40, 'h': 18, 'style': leaf['style']}}
        assert browser.call('/api/v1/library/defaults', 'POST', body)[0] == 200
        assert browser.call('/api/v1/library/defaults', 'POST', body)[0] == 409
        config = browser.get('library/plugins')
        body = {'revision': config['revision'], 'action': 'field',
                'changes': {'id': 'system-monitor', 'field_id': source['field_id'], 'display': 'CPU test name'}}
        result, config = browser.call('/api/v1/library/plugins', 'POST', body)
        assert result == 200
        assert any(row['label'] == 'CPU test name' for row in browser.get('sources')['sources'])
        disabled = {'revision': config['revision'], 'action': 'enabled',
                    'changes': {'id': 'system-monitor', 'enabled': False}}
        assert browser.call('/api/v1/library/plugins', 'POST', disabled)[0] == 200
        assert not any(row['source_ref']['plugin_id'] == 'system-monitor' for row in browser.get('sources')['sources'])
        assert browser.call('/api/v1/library/plugins', 'POST', body)[0] == 409

    with service(stage) as (browser, code, _attached, _devices):
        browser.unlock(code)
        assert browser.get('library/widgets')['widgets'] == [saved]
        assert browser.get('library/defaults')['kinds']['READOUT']['style'] == leaf['style']
        config = browser.get('library/plugins')
        system = next(row for row in config['plugins'] if row['id'] == 'system-monitor')
        assert not system['enabled']
        assert any(item['display'] == 'CPU test name' for item in system['fields'])


class RecordedDisplay(FakeDisplay):
    def __init__(self, key):
        super().__init__(key)
        self.pixels = None

    def show_frame(self, pixels):
        self.pixels = pixels
        return super().show_frame(pixels)


def test_source_usage_matches_saved_and_pushed_nested_bindings(stage):
    write_json(stage[0] / 'library/canvases/operator.canvas.json',
               {'format': 'ax206-canvas', 'version': 1, 'name': 'Unbound canvas', 'size': [480, 320], 'widgets': []})
    with service(stage) as (browser, code, _attached, _devices):
        browser.unlock(code)
        cpu = next(row['source_ref'] for row in browser.get('sources')['sources'] if row['field_id'] == 'cpu-load')
        peer = {**cpu, 'agent_id': str(uuid4())}
        geometry = {'x': 0, 'y': 0, 'w': 100, 'h': 40}
        graph = {'id': 'trend', 'kind': 'SPARKLINE', 'label': 'Trend', **geometry,
                 'source_ref': peer, 'secondary_source_ref': cpu}
        legacy = {'id': 'legacy', 'kind': 'GAUGE', 'label': 'Legacy CPU', **geometry, 'source': cpu['source_id']}
        compound = {'id': 'pair', 'kind': 'COMPOUND', 'label': 'Pair', **geometry,
                    'compound': {'version': 1, 'size': [100, 40], 'children': [graph]}}
        document = {'format': 'ax206-canvas', 'version': 1, 'name': 'System overview', 'size': [480, 320],
                    'widgets': [legacy, compound]}
        assert browser.call('/api/v1/library/canvases', 'POST', {'document': document})[0] == 201
        panel_refs = [panel['display_ref'] for panel in browser.get('status')['panels']]

        def output(command, **payload):
            state = browser.get('status')
            return browser.call('/api/v1/' + command, 'POST', {**payload, 'epoch': state['epoch'],
                                'revision': state['revision']}, {'Idempotency-Key': str(uuid4())})[0]

        def resource(reference):
            return 'sources/used-by?' + urlencode({key: value for key, value in reference.items() if key != 'version'})

        assert Browser(browser.origin).call('/api/v1/' + resource(cpu))[0] == 401
        assert browser.call('/api/v1/sources/used-by')[0] == 400
        assert output('push-draft', document={**document, 'name': 'Pushed copy'}, display_ref=panel_refs[0]) == 200
        uses = browser.get(resource(cpu))['dashboards']
        assert [(row['kind'], row['name']) for row in uses] == [('pushed', 'Pushed copy'), ('saved', 'System overview')]
        assert uses[0]['outputs'] and uses[1]['outputs'] == []
        assert uses[1]['widgets'] == [
            {'path': ['Legacy CPU'], 'kind': 'GAUGE', 'bindings': ['primary']},
            {'path': ['Pair', 'Trend'], 'kind': 'SPARKLINE', 'bindings': ['secondary']},
        ]
        assert uses[0]['widgets'] == uses[1]['widgets']
        remote_uses = browser.get(resource(peer))['dashboards']
        assert [row['widgets'] for row in remote_uses] == [
            [{'path': ['Pair', 'Trend'], 'kind': 'SPARKLINE', 'bindings': ['primary']}],
        ] * 2
        assert browser.get(resource({**cpu, 'agent_id': str(uuid4())})) == {'dashboards': []}

        assert output('push-mosaic', document=document,
                      arrangement={'layout_id': '2x1', 'slots': panel_refs, 'compensate': True, 'bezel_gap': 24}) == 200
        uses = browser.get(resource(cpu))['dashboards']
        assert [(row['kind'], row['name']) for row in uses] == [('mosaic', 'System overview'), ('saved', 'System overview')]
        assert len(uses[0]['outputs']) == 2
        assert output('stop') == 200
        assert [row['kind'] for row in browser.get(resource(cpu))['dashboards']] == ['saved']


def test_draft_preview_matches_driver_frame_and_mosaic_edit_requires_push(stage):
    with service(stage, RecordedDisplay) as (browser, code, _attached, devices):
        browser.unlock(code)
        rows = browser.get('library/canvases')['canvases']
        imported = next(row for row in rows if row['kind'] == 'canvas')
        document = browser.get('library/canvas?' + urlencode({'id': imported['id']}))['document']
        document['widgets'] = [
            {'id': 'first', 'kind': 'READOUT', 'label': 'Static preview', 'value': '17', 'unit': 'V',
             'x': 0, 'y': 0, 'w': 240, 'h': 120, 'style': {'version': 1, 'align': 'left'}},
        ]
        status = browser.get('status')
        refs = [next(row['display_ref'] for row in status['panels'] if row['display_ref']['device_key'] == key) for key in KEYS]
        assert [(row['width'], row['height']) for row in status['panels']] == [(480, 320), (480, 320)]
        thumbnail_path = '/api/v1/display-preview?' + urlencode({
            key: value for key, value in refs[0].items() if key != 'version'
        })
        assert Browser(browser.origin).call(thumbnail_path)[0] == 401
        assert browser.call(thumbnail_path)[0] == 404
        preview = {'document': document, 'display_ref': refs[0]}
        response, png = browser.call('/api/v1/preview-draft', 'POST', preview)
        assert response == 200 and not devices

        def output(action, payload):
            state = browser.get('status')
            return browser.call('/api/v1/' + action, 'POST', {**payload, 'epoch': state['epoch'],
                                                            'revision': state['revision']},
                                {'Idempotency-Key': str(uuid4())})

        assert output('push-draft', preview)[0] == 200
        pixels = eventually(lambda: devices.get(KEYS[0]) and devices[KEYS[0]].pixels)
        assert Image.open(BytesIO(png)).tobytes() == frame_image(pixels).tobytes()

        def verify_thumbnail(pixels):
            code, thumbnail = browser.call(thumbnail_path)
            assert code == 200
            expected = frame_image(pixels)
            expected.thumbnail((240, 180))
            rendered = Image.open(BytesIO(thumbnail))
            assert rendered.size == (240, 160)
            assert rendered.tobytes() == expected.tobytes()

        verify_thumbnail(pixels)
        arrangement = {'layout_id': '2x1', 'slots': refs, 'compensate': True, 'bezel_gap': 24}
        assert output('push-mosaic', {'document': document, 'arrangement': arrangement})[0] == 200
        eventually(lambda: write_count(devices, KEYS[1]))
        verify_thumbnail(devices[KEYS[0]].pixels)
        pushed = browser.get('status')['mosaic']
        assert pushed['boxes'] == [[0, 0, 480, 320], [504, 0, 984, 320]]
        new_arrangement = {**arrangement, 'layout_id': '1x2', 'bezel_gap': 16}
        response, png = browser.call('/api/v1/preview-draft', 'POST', {'document': document, 'arrangement': new_arrangement})
        assert response == 200 and Image.open(BytesIO(png)).size == (480, 656)
        calibrations = browser.get('library/mosaics')
        result, saved = browser.call('/api/v1/library/mosaics', 'POST', {
            'revision': calibrations['revision'], 'name': 'Different draft', 'arrangement': new_arrangement, 'replace': False,
        })
        assert result == 200 and saved['arrangements'][-1]['boxes'][1] == [0, 336, 480, 656]
        assert browser.get('status')['mosaic']['boxes'] == pushed['boxes']
        assert output('stop', {})[0] == 200
        assert browser.call(thumbnail_path)[0] == 404


def test_browser_retries_only_the_failed_mosaic_slice(stage):
    fail = Event()
    fail.set()

    class InterruptedDisplay(FakeDisplay):
        def show_frame(self, pixels):
            if self.label == KEYS[0] and fail.is_set():
                raise OSError('disconnected')
            return super().show_frame(pixels)

    with service(stage, InterruptedDisplay) as (browser, code, attached, devices):
        browser.unlock(code)
        prefs = browser.get('settings')
        assert browser.call('/api/v1/settings', 'POST', {
            'revision': prefs['revision'], 'action': 'save', 'changes': {'reconnect_displays': False},
        })[0] == 200
        attached.remove(KEYS[0])  # Discovery must not automatically retry this slice.
        state = browser.get('status')
        refs = [next(row['display_ref'] for row in state['panels'] if row['display_ref']['device_key'] == key) for key in KEYS]
        document = {'format': 'ax206-canvas', 'version': 1, 'size': [480, 320], 'name': 'Retry', 'widgets': []}

        def output(action, payload):
            current = browser.get('status')
            return browser.call('/api/v1/' + action, 'POST', {**payload, 'epoch': current['epoch'],
                                                            'revision': current['revision']},
                                {'Idempotency-Key': str(uuid4())})

        arrangement = {'layout_id': '2x1', 'slots': refs, 'compensate': True, 'bezel_gap': 24}
        assert output('push-mosaic', {'document': document, 'arrangement': arrangement})[0] == 200

        def slices():
            return [row['status'] for row in browser.get('status')['mosaic']['slots']]

        eventually(lambda: slices() == ['failed', 'delivered'])
        assert output('retry-slice', {'display_ref': refs[1]})[0] == 409
        assert output('reconnect-display', {'display_ref': refs[0]})[1]['error']['code'] == 'display_offline'
        healthy = write_count(devices, KEYS[1])
        fail.clear()
        attached.add(KEYS[0])
        assert output('reconnect-display', {'display_ref': refs[0]})[0] == 200
        eventually(lambda: slices() == ['delivered', 'delivered'])
        eventually(lambda: write_count(devices, KEYS[1]) > healthy)
        assert write_count(devices, KEYS[0]) > 0


def test_read_only_mosaic_geometry_uses_engine_layouts_and_bezel_settings(stage):
    with service(stage) as (browser, code, _attached, devices):
        assert browser.call('/api/v1/mosaic/layouts')[0] == 401
        browser.unlock(code)
        original = browser.get('status')
        metadata = browser.get('mosaic/layouts')
        assert metadata['defaults'] == {'layout_id': '2x1', 'compensate': True, 'bezel_gap': 24}
        assert metadata['bezel_limits'] == [0, 160]
        assert {layout['id']: layout['tile_count'] for layout in metadata['layouts']} == {
            '2x1': 2, '1x2': 2, '2x2': 4, '3x1': 3, '1x3': 3, '1x4': 4, '4x1': 4,
        }

        def measure(**changes):
            return browser.call('/api/v1/mosaic/geometry', 'POST', {**metadata['defaults'], **changes})

        assert measure() == (200, {'size': [984, 320], 'boxes': [[0, 0, 480, 320], [504, 0, 984, 320]], 'gap': 24})
        assert measure(layout_id='1x2', bezel_gap=40) == (
            200, {'size': [480, 680], 'boxes': [[0, 0, 480, 320], [0, 360, 480, 680]], 'gap': 40},
        )
        assert measure(layout_id='1x2', bezel_gap=40, compensate=False) == (
            200, {'size': [480, 640], 'boxes': [[0, 0, 480, 320], [0, 320, 480, 640]], 'gap': 0},
        )
        for invalid in ({'layout_id': []}, {'layout_id': 'missing'}, {'bezel_gap': 161},
                        {'bezel_gap': True}, {'compensate': 1}, {'slots': []}):
            assert measure(**invalid)[0] == 400
        current = browser.get('status')
        assert current['revision'] == original['revision']
        assert current['mosaic'] == original['mosaic']
        assert not devices


@pytest.mark.parametrize('mosaic', [False, True])
def test_configure_display_reuses_live_assignments_and_survives_restart(stage, mosaic):
    with service(stage, RecordedDisplay) as (browser, code, _attached, devices):
        browser.unlock(code)

        def active_inventory():
            state = browser.get('status')
            return state if all(row['attached'] for row in state['panels']) else None

        current = eventually(active_inventory)
        refs = {row['display_ref']['device_key']: row['display_ref'] for row in current['panels']}
        assert all(row['settings_editable'] for row in current['panels'])
        document = {'format': 'ax206-canvas', 'version': 1, 'size': [480, 320], 'name': 'Fixed artwork',
                    'widgets': [{'id': 'first', 'kind': 'READOUT', 'label': 'Voltage', 'value': '17',
                                 'unit': 'V', 'x': 10, 'y': 35, 'w': 240, 'h': 120}]}

        def output(action, **payload):
            state = browser.get('status')
            return browser.call('/api/v1/' + action, 'POST', {**payload, 'epoch': state['epoch'],
                                                            'revision': state['revision']},
                                {'Idempotency-Key': str(uuid4())})

        if mosaic:
            arrangement = {'layout_id': '2x1', 'slots': [refs[key] for key in KEYS],
                           'compensate': True, 'bezel_gap': 24}
            assert output('push-mosaic', document=document, arrangement=arrangement)[0] == 200
        else:
            for key in KEYS:
                assert output('push-draft', document=document, display_ref=refs[key])[0] == 200
        eventually(lambda: all(write_count(devices, key) for key in KEYS))
        initial = {key: devices[key].pixels for key in KEYS}
        assert output('configure-display', display_ref=refs[KEYS[0]], changes={'backlight': True})[0] == 400
        if mosaic:
            assert output('configure-display', display_ref=refs[KEYS[0]], changes={'orientation': 90})[0] == 409
        changes = {'backlight': 35, 'orientation': 180 if mosaic else 90}
        assert output('configure-display', display_ref=refs[KEYS[0]], changes=changes)[0] == 200
        healthy = write_count(devices, KEYS[1])
        changed_pixels = eventually(lambda: devices[KEYS[0]].pixels
                                    if devices[KEYS[0]].pixels != initial[KEYS[0]] else None)
        eventually(lambda: write_count(devices, KEYS[1]) > healthy)
        assert devices[KEYS[1]].pixels == initial[KEYS[1]]
        current = browser.get('status')
        expected_mode = 'mosaic' if mosaic else 'dashboard'
        assert all(row['assignment'] == expected_mode for row in current['panels'])
        assert {field: current['panels'][0][field] for field in changes} == changes

        settings = browser.get('settings')
        assert settings['preferences']['default_backlight'] == -1
        assert settings['preferences']['frame_rate_cap'] == 1
        for invalid in ({'default_backlight': -2}, {'default_backlight': False}, {'frame_rate_cap': 31}):
            assert browser.call('/api/v1/settings', 'POST', {
                'revision': settings['revision'], 'action': 'save', 'changes': invalid,
            })[0] == 400
        assert browser.call('/api/v1/settings', 'POST', {
            'revision': settings['revision'], 'action': 'save',
            'changes': {'default_backlight': 0, 'frame_rate_cap': 4},
        })[0] == 200
        black = bytes(480 * 320 * 2)
        eventually(lambda: devices[KEYS[1]].pixels == black)
        assert devices[KEYS[0]].pixels == changed_pixels
        current = browser.get('status')
        assert [row['backlight'] for row in current['panels']] == [35, 0]

    with service(stage, RecordedDisplay) as (browser, code, _attached, devices):
        browser.unlock(code)
        eventually(lambda: all(write_count(devices, key) for key in KEYS))
        assert devices[KEYS[0]].pixels == changed_pixels
        assert devices[KEYS[1]].pixels == black
        current = browser.get('status')
        assert all(row['assignment'] == expected_mode for row in current['panels'])
        settings = browser.get('settings')
        assert settings['preferences']['frame_rate_cap'] == 4
        assert browser.call('/api/v1/settings', 'POST', {
            'revision': settings['revision'], 'action': 'reset', 'section': 'displays',
        })[0] == 200
        eventually(lambda: devices[KEYS[1]].pixels == initial[KEYS[1]])
        assert devices[KEYS[0]].pixels == changed_pixels
        assert {field: current['panels'][0][field] for field in changes} == changes
        assert output('configure-display', display_ref=refs[KEYS[0]], changes={'backlight': 100, 'orientation': 0})[0] == 200
        eventually(lambda: devices[KEYS[0]].pixels == initial[KEYS[0]])


@pytest.mark.parametrize('mosaic', [False, True])
def test_identify_flashes_only_one_panel_and_replays_its_last_frame(stage, mosaic):
    frames = {key: [] for key in KEYS}

    class TimedDisplay(FakeDisplay):
        def show_frame(self, pixels):
            super().show_frame(pixels)
            frames[self.label].append((time.monotonic(), pixels))

    with service(stage, TimedDisplay) as (browser, code, _attached, _devices):
        browser.unlock(code)

        def inventory():
            return {row['display_ref']['device_key']: row for row in browser.get('status')['panels']}

        refs = {key: row['display_ref'] for key, row in inventory().items()}

        def output(action, key=None, **payload):
            state = browser.get('status')
            return browser.call('/api/v1/' + action, 'POST', {**payload, 'epoch': state['epoch'],
                                                            'revision': state['revision']},
                                {'Idempotency-Key': key or str(uuid4())})

        assert output('identify-display', display_ref=refs[KEYS[0]])[0] == 409
        document = {'format': 'ax206-canvas', 'version': 1, 'size': [480, 320], 'name': 'Identify target',
                    'widgets': [{'id': 'first', 'kind': 'READOUT', 'label': 'Voltage', 'value': '17',
                                 'unit': 'V', 'x': 10, 'y': 35, 'w': 240, 'h': 120}]}
        if mosaic:
            arrangement = {'layout_id': '2x1', 'slots': [refs[key] for key in KEYS],
                           'compensate': True, 'bezel_gap': 24}
            assert output('push-mosaic', document=document, arrangement=arrangement)[0] == 200
        else:
            for key in KEYS:
                assert output('push-draft', document=document, display_ref=refs[key])[0] == 200
        eventually(lambda: all(row['identify_available'] for row in inventory().values()))
        path = stage[0] / 'library' / 'layouts' / 'assignments.json'
        original = path.read_bytes()
        white = solid_rgb565(480, 320, 255, 255, 255)
        expected_mode = 'mosaic' if mosaic else 'dashboard'

        for selected, peer in (KEYS, tuple(reversed(KEYS))):
            before = inventory()
            offset = len(frames[selected])
            command_key = str(uuid4())
            request = {'display_ref': refs[selected]}
            first = output('identify-display', command_key, **request)
            assert first[0] == 200 and output('identify-display', command_key, **request) == first
            eventually(lambda: (inventory()[selected]['identification'] or {}).get('phase') == 'flashing')
            assert output('identify-display', **request)[0] == 409
            eventually(lambda: (inventory()[selected]['identification'] or {}).get('phase') == 'restored')
            eventually(lambda: inventory()[selected]['last_write'] > before[selected]['last_write'])
            current = inventory()
            assert current[peer]['identification'] == before[peer]['identification']
            assert all(row['assignment'] == expected_mode for row in current.values())
            flashes = [i for i in range(offset, len(frames[selected])) if frames[selected][i][1] == white]
            assert len(flashes) == 1
            flash_index = flashes[0]
            flash_time = frames[selected][flash_index][0]
            restored_time, restored = frames[selected][flash_index + 1]
            assert 1.15 <= restored_time - flash_time < 2.5
            assert restored == frames[selected][flash_index - 1][1]
            assert all(pixels != white for timestamp, pixels in frames[peer] if timestamp >= flash_time)
            assert any(flash_time < stamp < restored_time for stamp, _ in frames[peer])
            assert path.read_bytes() == original


@pytest.mark.parametrize('mosaic', [False, True])
def test_remove_display_stops_only_its_output_and_survives_restart(stage, mosaic):
    with service(stage) as (browser, code, _attached, devices):
        browser.unlock(code)
        document = {'format': 'ax206-canvas', 'version': 1, 'size': [480, 320], 'name': 'Removal', 'widgets': []}
        refs = {row['display_ref']['device_key']: row['display_ref'] for row in browser.get('status')['panels']}
        left, right = (refs[key] for key in KEYS)

        def output(action, payload):
            current = browser.get('status')
            return browser.call('/api/v1/' + action, 'POST', {**payload, 'epoch': current['epoch'],
                                                            'revision': current['revision']},
                                {'Idempotency-Key': str(uuid4())})

        if mosaic:
            arrangement = {'layout_id': '2x1', 'slots': [left, right], 'compensate': True, 'bezel_gap': 24}
            assert output('push-mosaic', {'document': document, 'arrangement': arrangement})[0] == 200
        else:
            for reference in (left, right):
                assert output('push-draft', {'document': document, 'display_ref': reference})[0] == 200
        eventually(lambda: all(write_count(devices, key) for key in KEYS))
        state = browser.get('status')
        identifier = {'Idempotency-Key': str(uuid4())}
        payload = {'epoch': state['epoch'], 'revision': state['revision'], 'display_ref': left}
        response = browser.call('/api/v1/remove-display', 'POST', payload, identifier)
        assert response[0] == 200
        assert browser.call('/api/v1/remove-display', 'POST', payload, identifier) == response
        assert output('push-draft', {'document': document, 'display_ref': left})[0] == 404
        status = browser.get('status')
        assert [panel['display_ref'] for panel in status['panels']] == [right]
        if mosaic:
            assert status['mosaic']['slots'][0]['status'] == 'unavailable'
            assert status['mosaic']['boxes'] == state['mosaic']['boxes']
        healthy = write_count(devices, KEYS[1])
        eventually(lambda: write_count(devices, KEYS[1]) > healthy)
        removed = write_count(devices, KEYS[0])
        eventually(lambda: write_count(devices, KEYS[1]) > healthy + 1)
        assert write_count(devices, KEYS[0]) == removed

    with service(stage) as (browser, code, _attached, devices):
        browser.unlock(code)
        assert [panel['display_ref'] for panel in browser.get('status')['panels']] == [right]
        eventually(lambda: write_count(devices, KEYS[1]))
        assert KEYS[0] not in devices
