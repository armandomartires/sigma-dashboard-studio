"""Exercise the service data contract and headless runtime without changing SCM."""

from contextlib import nullcontext
from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
from threading import Event, Thread
import time

import pytest

from ax206_dashboard.assignments import Assignments
from ax206_dashboard.catalog import DisplayStore
from ax206_dashboard.compatibility import local_agent_id
from ax206_dashboard.driver import DisplaySessions
from ax206_dashboard.fake import FakeDisplay
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.panels import PanelSighting
from ax206_dashboard.service_data import ServicePaths, read_json, stage_import, write_json
from ax206_dashboard import service_manage, windows_service
from ax206_dashboard.service_runtime import run_service
from ax206_dashboard.session import SessionStore


KEYS = ('port:2:8.1', 'port:2:8.4')


def test_native_token_check_rejects_missing_service_sid(monkeypatch):
    import os
    import subprocess

    if os.name != 'nt':
        pytest.skip('Windows access token query.')
    monkeypatch.setattr(subprocess, 'Popen', lambda *_args, **_kwargs: pytest.fail('A subprocess was started.'))
    monkeypatch.setattr(windows_service, 'service_sid', lambda: 'S-1-5-80-0-0-0-0-0')
    identity = windows_service._token_identity()
    assert identity['account_sid'].startswith('S-1-')
    assert not identity['service_sid_enabled']
    assert identity['service_sid'] is None


@pytest.mark.parametrize('action', ['browser-access', 'start', 'restart', 'agents', 'agent-invite', 'agent-revoke'])
def test_missing_service_reports_install_before_reading_payload(tmp_path, monkeypatch, capsys, action):
    from types import SimpleNamespace
    import os
    import sys

    if os.name != 'nt':
        pytest.skip('Windows service manager entry point.')
    monkeypatch.setattr(sys, 'argv', ['service_manage', action])
    monkeypatch.setattr(service_manage.ct, 'WinDLL', lambda *_args, **_kwargs:
                        SimpleNamespace(IsUserAnAdmin=lambda: True))
    monkeypatch.setattr(service_manage, '_known_folder', lambda _guid: tmp_path)
    monkeypatch.setattr(service_manage, '_status', lambda: None)
    monkeypatch.setattr(service_manage, '_owned', lambda *_args: pytest.fail('Read missing payload before status.'))
    with pytest.raises(SystemExit) as error:
        service_manage.main()
    assert error.value.code == 1
    message = capsys.readouterr().err
    assert 'service is not installed' in message and '--package' in message


@pytest.fixture
def installation(tmp_path):
    fixtures = Path(__file__).with_name('fixtures') / 'legacy_studio'
    root = tmp_path / 'desktop'
    root.mkdir()
    session = SessionStore(root / 'workspace')
    session.path.parent.mkdir(parents=True)
    shutil.copyfile(fixtures / 'displays-v1.json', root / 'displays.json')
    shutil.copyfile(fixtures / 'last-session.json', session.path)
    write_json(root / 'settings.json', {'library_folder': 'workspace', 'restore_dashboards': True,
                                       'access_token': 'excluded-credential'})
    write_json(root / 'plugins.json', {'weather': {'enabled': False}, 'fields': {
        'system-monitor/cpu-load': {'display': 'CPU', 'token': 'excluded-credential'}}})
    (root / '.env').write_text('never-copy', encoding='utf-8')
    agent_id = local_agent_id(root)
    panel_map = {item.name: asdict(item) for item in DisplayStore(root / 'displays.json').displays}
    assignments = Assignments(None, agent_id)
    assert assignments.attach(session.path.parent.parent, restore=True, panels=panel_map)['targets']
    assignments.stop()
    return root, session, agent_id


def test_stage_preserves_uuid_and_persisted_stop_and_excludes_desktop_secrets(installation, tmp_path):
    source, draft, agent_id = installation
    originals = {path: path.read_bytes() for path in source.rglob('*') if path.is_file()}
    staged = tmp_path / 'staged'
    stage_import(staged, staged, installation=source)
    paths = ServicePaths.load(staged / 'config' / 'service.json')
    assert paths.restore
    assert local_agent_id(paths.state) == agent_id
    saved = SessionStore(paths.library).load()
    assert saved['widgets'] == draft.load()['widgets'] and saved['active']
    assignments = read_json(paths.library / 'layouts' / 'assignments.json')
    assert assignments['targets'] == {} and assignments['mosaic'] is None
    assert not (paths.state / '.env').exists()
    assert read_json(paths.state / 'settings.json') == {'mosaics': []}
    plugin = read_json(paths.state / 'plugins.json')
    assert plugin['fields']['system-monitor/cpu-load'] == {'display': 'CPU'}
    assert {path: path.read_bytes() for path in originals} == originals


@pytest.mark.parametrize('keys', [(), KEYS[:1], KEYS])
def test_service_rehearsal_read_write_and_explicit_probe(installation, tmp_path, keys):
    source, _draft, agent_id = installation
    stage = tmp_path / 'staged'
    stage_import(stage, stage, installation=source, verify_keys=keys)
    stopped, ready = Event(), Event()
    devices = {}
    errors = []

    def factory(_state):
        def panel(key):
            devices[key] = FakeDisplay(key)
            return devices[key]

        return LocalAgent(agent_id, sessions=DisplaySessions(panel),
                          scan=lambda: [PanelSighting(key, '20201115', key) for key in KEYS])

    def execute():
        try:
            run_service(stage / 'config' / 'service.json', stopped, ready.set,
                        identity={'simulated': True}, agent_factory=factory, ownership=nullcontext)
        except Exception as exc:
            errors.append(exc)
            ready.set()

    thread = Thread(target=execute, daemon=True)
    thread.start()
    report_path = stage / 'state' / 'service-verification.json'
    try:
        assert ready.wait(5) and not errors, errors
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            assert not errors, errors
            report = read_json(report_path)
            if tuple(report['usb']) == keys:
                break
            time.sleep(.02)
        assert report['read_write_check'] and report['agent_id'] == agent_id
        assert report['draft_widgets'] > 0 and report['active_designers'] == []
        expected_reader = 'optional protected sensor feed' if os.name == 'nt' else 'unavailable'
        assert report['privileged_sensor_reader'] == expected_reader
        assert tuple(report['usb']) == keys
        for key in keys:
            assert report['usb'][key] == {'discovered': True, 'written': True, 'released': True}
            assert devices[key].events == ['open', ('frame', 480 * 320 * 2), 'close']
        assert set(devices) == set(keys)
    finally:
        stopped.set()
        thread.join(8)
    assert not thread.is_alive() and not errors, errors
    assert read_json(report_path)['phase'] == 'stopped'
    assert (stage / 'logs' / 'ax206-engine.log').is_file()


def test_paths_cannot_redirect_service_into_a_user_directory(tmp_path):
    stage = tmp_path / 'staged'
    stage_import(stage, stage)
    config = stage / 'config' / 'service.json'
    document = json.loads(config.read_text(encoding='utf-8'))
    write_json(config, {**document, 'library_directory': str(tmp_path)})
    with pytest.raises(ValueError, match='library_directory'):
        ServicePaths.load(config)


def test_restored_output_starts_while_the_first_sensor_read_is_blocked(installation, tmp_path):
    source, draft, agent_id = installation
    stage = tmp_path / 'staged'
    stage_import(stage, stage, installation=source)
    paths = ServicePaths.load(stage / 'config' / 'service.json')
    panels = {panel.name: asdict(panel) for panel in DisplayStore(paths.state / 'displays.json').displays}
    assignments = Assignments(None, agent_id)
    assignments.attach(paths.library, restore=True, panels=panels)
    for panel in panels.values():
        assignments.start(panel, draft.load()['widgets'])

    stopped, ready, sampling, release_sample = Event(), Event(), Event(), Event()
    delivered = {key: Event() for key in KEYS}
    errors = []

    class SlowAgent(LocalAgent):
        def read(self, hardware=False):
            sampling.set()
            release_sample.wait(10)
            return super().read(hardware=hardware)

        def show(self, target, pixels, *, cancelled=None):
            super().show(target, pixels, cancelled=cancelled)
            delivered[target.device_key].set()

    def execute():
        agent = SlowAgent(agent_id, sessions=DisplaySessions(FakeDisplay))
        try:
            run_service(stage / 'config' / 'service.json', stopped, ready.set,
                        identity={'simulated': True}, agent_factory=lambda _: agent, ownership=nullcontext)
        except Exception as exc:
            errors.append(exc)

    thread = Thread(target=execute, daemon=True)
    thread.start()
    try:
        assert sampling.wait(5)
        assert ready.wait(4), errors
        assert all(event.wait(4) for event in delivered.values())
    finally:
        release_sample.set()
        stopped.set()
        thread.join(8)
    assert not thread.is_alive() and not errors, errors


def test_uninstall_retries_locked_runtime_before_removing_ownership_marker(tmp_path, monkeypatch):
    payload = tmp_path / service_manage.PRODUCT
    runtime = payload / 'runtime'
    runtime.mkdir(parents=True)
    service_manage._mark(payload)
    remove = shutil.rmtree
    attempts = []

    def interrupted(path):
        assert path == runtime and (payload / service_manage.MARKER).is_file()
        attempts.append(path)
        if len(attempts) == 1:
            exc = PermissionError('The service process is releasing its runtime.')
            exc.winerror = 5
            raise exc
        remove(path)

    monkeypatch.setattr(service_manage.shutil, 'rmtree', interrupted)
    service_manage._remove_payload(payload, tmp_path)
    assert len(attempts) == 2 and not payload.exists()
