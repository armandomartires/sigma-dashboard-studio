"""Loopback contract tests using the service runtime and two fake AX206 panels."""

from contextlib import contextmanager, nullcontext
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import shutil
import socket
from threading import Event, Thread
import time
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import pytest
from PIL import Image

from ax206_dashboard.compatibility import local_agent_id
from ax206_dashboard.driver import DisplaySessions
from ax206_dashboard.fake import FakeDisplay
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.panels import PanelSighting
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
def service(stage, display_factory=FakeDisplay):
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

        return LocalAgent(local_agent_id(state), sessions=DisplaySessions(device),
                          scan=lambda: [PanelSighting(key, None, key) for key in tuple(attached)])

    def start():
        try:
            run_service(config, stopped, ready.set, identity={'fake': True}, ownership=nullcontext,
                        agent_factory=factory, enable_browser=True)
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


def test_loopback_auth_supports_push_revision_preview_and_reconnect(stage):
    with service(stage) as (browser, code, attached, devices):
        entry_status, entry = browser.call('/')
        assert entry_status == 200 and b'Unlock Studio' in entry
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
        arrangement = {'layout_id': '2x1', 'slots': refs, 'compensate': True, 'bezel_gap': 24}
        assert output('push-mosaic', {'document': document, 'arrangement': arrangement})[0] == 200
        eventually(lambda: write_count(devices, KEYS[1]))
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
        healthy = write_count(devices, KEYS[1])
        fail.clear()
        assert output('retry-slice', {'display_ref': refs[0]})[0] == 200
        eventually(lambda: slices() == ['delivered', 'delivered'])
        eventually(lambda: write_count(devices, KEYS[1]) > healthy)
        assert write_count(devices, KEYS[0]) > 0
