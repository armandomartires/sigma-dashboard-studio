"""Rehearse S005 on a staged copy and optionally verify both physical AX206s."""

import argparse
from contextlib import contextmanager, nullcontext
import ctypes
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
from threading import Event, Thread
import time
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

from ax206_dashboard.driver import DisplaySessions
from ax206_dashboard.fake import FakeDisplay
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.panels import PanelSighting
from ax206_dashboard.compatibility import local_agent_id
from ax206_dashboard.service_data import LIBRARY_FILES, PRODUCT, read_json, stage_import, write_json
from ax206_dashboard.service_runtime import run_service
from ax206_dashboard.settings import AppSettings
from ax206_dashboard.studio_http import browser_access


class Operator:
    def __init__(self, state):
        report = read_json(state / 'service-verification.json')
        self.host = urlsplit(report['browser']['url']).netloc
        self.token = None
        self.token = self.call('session', {'access_code': browser_access(state)})['token']

    def call(self, path, body=None, *, output=False, binary=False):
        client = HTTPConnection(self.host, timeout=10)
        headers = {'Origin': 'http://' + self.host}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        if body is not None:
            headers['Content-Type'] = 'application/json'
        if output:
            state = self.call('status')
            body = {**body, 'epoch': state['epoch'], 'revision': state['revision']}
            headers['Idempotency-Key'] = str(uuid4())
        try:
            client.request('POST' if body is not None else 'GET', '/api/v1/' + path,
                           json.dumps(body) if body is not None else None, headers)
            response = client.getresponse()
            data = response.read()
            if not 200 <= response.status < 300:
                raise ValueError(f'{path.split("?")[0]} returned HTTP {response.status}.')
            return data if binary else json.loads(data)
        finally:
            client.close()


def file_manifest(installation):
    settings = AppSettings(installation / 'settings.json')
    library = (installation / settings.library_folder).resolve()
    files = {item for pattern in LIBRARY_FILES for item in library.glob(pattern)}
    files.update(installation / name for name in ('displays.json', 'settings.json', 'plugins.json', 'agent-identity.json'))
    return {path: sha256(path.read_bytes()).hexdigest() for path in files if path.is_file()}


def wait_for(check, timeout=24):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = check()
        if result:
            return result
        time.sleep(.2)
    raise TimeoutError('Expected rehearsal status did not arrive.')


def verify_writes(operator, keys):
    writes = {key: set() for key in keys}

    def observe():
        for panel in operator.call('status')['panels']:
            key = panel['display_ref']['device_key']
            if key in writes and panel['attached'] and panel['last_write'] and not panel['write_error']:
                writes[key].add(panel['last_write'])
        return {key: len(stamps) for key, stamps in writes.items()} if min(map(len, writes.values())) >= 2 else None

    return wait_for(observe)


@contextmanager
def engine(stage, keys, physical):
    ready, stopped = Event(), Event()
    failures = []

    def fake_factory(state):
        return LocalAgent(local_agent_id(state), sessions=DisplaySessions(FakeDisplay),
                          scan=lambda: [PanelSighting(key, None, key) for key in keys])

    def run():
        try:
            options = {} if physical else {'ownership': nullcontext, 'agent_factory': fake_factory}
            run_service(stage / 'config' / 'service.json', stopped, ready.set,
                        identity={'rehearsal': True}, enable_browser=True, **options)
        except Exception as exc:
            failures.append(exc)
            ready.set()

    thread = Thread(target=run, daemon=True)
    thread.start()
    try:
        if not ready.wait(12):
            raise TimeoutError('The copied engine did not start.')
        if failures:
            raise failures[0]
        yield Operator(stage / 'state')
    finally:
        stopped.set()
        thread.join(12)
        if thread.is_alive():
            raise TimeoutError('The copied engine has not released its display sessions.')
        if failures:
            raise failures[0]


def exercise(operator, keys, report):
    source = operator.call('sources')
    source_ref = next(row['source_ref'] for row in source['sources'] if row.get('field_id') == 'cpu-load')
    library = operator.call('library/canvases')['canvases']
    imported = [entry for entry in library if entry['kind'] == 'canvas']
    record = (imported or [entry for entry in library if entry['kind'] == 'template'])[0]
    document = operator.call('library/canvas?' + urlencode({'id': record['id']}))['document']
    document['name'] = 'S005 cutover rehearsal'
    child = {'id': 'rehearsal-cpu', 'kind': 'READOUT', 'x': 0, 'y': 0, 'w': 150, 'h': 60,
             'label': 'CPU load', 'unit': '%', 'source_ref': source_ref, 'style': {'version': 1, 'align': 'left'}}
    compound = {'id': 'rehearsal-compound', 'kind': 'COMPOUND', 'x': 8, 'y': 8, 'w': 150, 'h': 60,
                'label': 'System', 'compound': {'version': 1, 'size': [150, 60], 'children': [child]}}
    document['widgets'] = [*document['widgets'], compound]
    saved = operator.call('library/canvases', {'document': document})
    operator.call('library/widgets', {'widget': compound, 'name': 'S005 rehearsal widget'})
    status = operator.call('status')
    refs = {row['display_ref']['device_key']: row['display_ref'] for row in status['panels']}
    for key in keys:
        draft = {'document': saved['document'], 'display_ref': refs[key]}
        if not operator.call('preview-draft', draft, binary=True).startswith(b'\x89PNG'):
            raise ValueError('The staged draft did not render.')
        operator.call('push-draft', draft, output=True)
    report['dashboard_writes'] = verify_writes(operator, keys)
    arrangement = {'layout_id': '2x1', 'slots': [refs[key] for key in keys], 'compensate': True, 'bezel_gap': 24}
    calibrations = operator.call('library/mosaics')
    operator.call('library/mosaics', {'revision': calibrations['revision'], 'name': 'S005 rehearsal',
                                     'arrangement': arrangement, 'replace': False})
    operator.call('push-mosaic', {'document': saved['document'], 'arrangement': arrangement}, output=True)
    report['mosaic_writes'] = verify_writes(operator, keys)
    report['pushed_boxes'] = operator.call('status')['mosaic']['boxes']
    report['imported_canvases'] = len(imported)
    report['imported_calibrations'] = len(calibrations['arrangements'])
    report['imported_plugins'] = len(operator.call('library/plugins')['plugins'])


def physical_restore_state():
    from ax206_dashboard.service_manage import _known_folder

    return _known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97') / PRODUCT / 'state'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installation', type=Path, required=True)
    parser.add_argument('--stage', type=Path, required=True)
    parser.add_argument('--physical', action='store_true', help='Temporarily stop the installed service and use both displays.')
    args = parser.parse_args()
    installation, stage = args.installation.resolve(), args.stage.resolve()
    keys = ('port:2:8.1', 'port:2:8.4')
    if args.physical and not ctypes.WinDLL('shell32').IsUserAnAdmin():
        parser.error('Physical rehearsal requires an elevated Windows administrator.')
    manifest = file_manifest(installation)
    stage_import(stage, stage, installation=installation)
    config = stage / 'config' / 'service.json'
    write_json(config, {**read_json(config), 'browser_port': 8766})
    report = {'mode': 'physical' if args.physical else 'fake'}
    restore_service = False
    try:
        if args.physical:
            from ax206_dashboard.service_manage import _sc, _status, _stop, _wait
            from ax206_dashboard.windows_service import RUNNING, STOPPED

            running = _status()
            if running is None or running.state != RUNNING:
                raise ValueError('Start the installed service before rehearsing rollback.')
            report['original_writes_before'] = verify_writes(Operator(physical_restore_state()), keys)
            restore_service = True
            _stop()
        with engine(stage, keys, args.physical) as operator:
            exercise(operator, keys, report)
        with engine(stage, keys, args.physical) as operator:
            report['stage_restored_writes'] = verify_writes(operator, keys)
    finally:
        try:
            if restore_service:
                current = _status()
                if current is None:
                    raise ValueError('The original service registration disappeared.')
                if current.state != RUNNING:
                    _wait(STOPPED)
                    _sc('start')
                    _wait(RUNNING)
                original = wait_for(lambda: reopen_original())
                report['original_writes_after'] = verify_writes(original, keys)
        finally:
            report['original_library_unchanged'] = file_manifest(installation) == manifest
            write_json(stage / 'rehearsal-report.json', report)
    if not report['original_library_unchanged']:
        raise ValueError('The original library changed during rehearsal.')
    print(json.dumps(report, indent=2))


def reopen_original():
    try:
        return Operator(physical_restore_state())
    except (OSError, ValueError, KeyError):
        return None


if __name__ == '__main__':
    main()
