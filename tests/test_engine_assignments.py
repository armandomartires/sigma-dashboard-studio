"""Engine intent survives Studio replacement and local-agent disconnects."""

import json
from copy import deepcopy
from queue import Empty, Queue
import shutil
from dataclasses import asdict
from pathlib import Path
from threading import Event, Thread
import time

import pytest

from ax206_dashboard.catalog import DisplayDesk, DisplayStore
from ax206_dashboard.assignments import Assignments
from ax206_dashboard.desktop import DesktopRuntime
from ax206_dashboard.driver import DisplaySessions
from ax206_dashboard.engine import serve
from ax206_dashboard.engine_client import EngineClient
from ax206_dashboard.fake import FakeDisplay
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.live import refresh_widgets
from ax206_dashboard.present import dashboard_frame
from ax206_dashboard.session import SessionStore
from ax206_dashboard.settings import AppSettings
from ax206_dashboard.shell import StudioWindow
from ax206_dashboard.studio import Studio
from tests.test_general_runtime import Startup, Tray


@pytest.fixture
def legacy(tmp_path):
    fixtures = Path(__file__).with_name('fixtures') / 'legacy_studio'
    store = SessionStore(tmp_path / 'library')
    store.path.parent.mkdir(parents=True)
    shutil.copyfile(fixtures / 'last-session.json', store.path)
    displays = DisplayStore(tmp_path / 'displays.json')
    for panel in DisplayStore(fixtures / 'displays-v1.json').displays:
        displays.add(panel)
    return store, displays


class EnginePipe:
    def __init__(self, factory):
        self.incoming = Queue()
        self.outgoing = Queue()
        self.sequence = 0
        self.thread = Thread(target=serve,
                             args=(iter(self.incoming.get, None), self), kwargs={'fake': True, 'agent_factory': factory},
                             daemon=True)
        self.thread.start()

    def write(self, text):
        self.outgoing.put(json.loads(text))

    def flush(self):
        pass

    def request(self, op, **fields):
        self.sequence += 1
        self.incoming.put(json.dumps({'id': self.sequence, 'op': op, **fields}))
        while True:
            reply = self.outgoing.get(timeout=8)
            if reply.get('id') == self.sequence:
                assert 'error' not in reply, reply
                return reply['result']

    def close(self):
        self.incoming.put(None)
        self.thread.join(8)
        assert not self.thread.is_alive()


@pytest.mark.parametrize('panel_count', [1, 2])
def test_offline_reassignment_and_stop_reconcile_with_first_actual_write(legacy, panel_count):
    store, displays = legacy
    document = store.load()
    panels = displays.displays[-panel_count:]
    draft, pushed = document['widgets'], document['active']['Right']
    frames = Queue()
    released = Queue()
    agents = []

    def factory():
        generation = len(agents)

        class Panel(FakeDisplay):
            def show_frame(self, pixels):
                super().show_frame(pixels)
                frames.put((generation, self.label, pixels))

            def close(self):
                super().close()
                released.put((generation, self.label))

        agent = LocalAgent('test-installation', sessions=DisplaySessions(Panel))
        agents.append(agent)
        return agent

    def expected(panel, widgets):
        widgets = deepcopy(widgets)
        refresh_widgets(widgets, (), None)
        return dashboard_frame(widgets, backlight=panel.backlight, orientation=panel.orientation)

    def first_frames(generation, layouts):
        received = {}
        deadline = time.monotonic() + 8
        while len(received) < len(panels):
            seen, key, pixels = frames.get(timeout=max(0.01, deadline - time.monotonic()))
            if seen == generation:
                received.setdefault(key, pixels)
        assert received == {panel.key: expected(panel, layouts[panel.name]) for panel in panels}

    engine = EnginePipe(factory)
    try:
        for panel in panels:
            engine.request('start', panel=asdict(panel), widgets=pushed)
        first_frames(0, dict.fromkeys((panel.name for panel in panels), pushed))
        stopped = engine.request('agent_disconnect')
        assert not stopped['connected']
        assert {released.get(timeout=2) for _ in panels} == {(0, panel.key) for panel in panels}
        right = panels[-1]
        replacement = engine.request('start', panel=asdict(right), widgets=draft)
        assert replacement['revision'] > stopped['revision']
        with pytest.raises(Empty):
            while True:
                assert frames.get(timeout=.1)[0] == 0
        engine.request('agent_connect')
        first_frames(1, {panel.name: draft if panel == right else pushed for panel in panels})
        engine.request('agent_disconnect')
        assert engine.request('stop')['targets'] == {}
        assert engine.request('agent_connect')['targets'] == {}
        deadline = time.monotonic() + 1.2
        while time.monotonic() < deadline:
            try:
                generation, *_ = frames.get(timeout=deadline - time.monotonic())
            except Empty:
                break
            assert generation < 2
        assert engine.request('agent_status')['agent_id'] == 'test-installation'
    finally:
        engine.close()


@pytest.mark.parametrize(('panel_count', 'restore'), [(1, True), (2, True), (2, False)])
def test_studio_reopens_draft_and_engine_restores_only_pushed_assignments(tk_root, legacy, tmp_path,
                                                                     monkeypatch, panel_count, restore):
    store, displays = legacy
    library = store.path.parent.parent
    document = store.load()
    draft, pushed = document['widgets'], document['active']['Right']
    settings = AppSettings(tmp_path / 'settings.json')
    settings.set_general(library_folder=str(library), restore_dashboards=False, start_minimized=False)
    panels = displays.displays[-panel_count:]
    displays.displays = panels
    monkeypatch.setattr(StudioWindow, '_tick_live', lambda self: None)

    def open_studio():
        for child in tk_root.winfo_children():
            child.destroy()
        client = EngineClient(lambda: panels, fake=True, watch=False, library_folder=library,
                              restore=settings.restore_dashboards)
        studio = Studio(DisplayDesk(displays, lambda: []), settings)
        window = StudioWindow(tk_root, studio, engine=client)
        runtime = DesktopRuntime(window, startup=Startup(), tray_factory=Tray)
        runtime.start()
        return client, window, runtime

    def wait_frames(client):
        received = set()
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and len(received) != len(panels):
            for name, error, *_ in client.tick([]):
                assert error is None
                received.add(name)
            time.sleep(.02)
        assert received == {panel.name for panel in panels}

    client, studio, runtime = open_studio()
    try:
        studio.designer_page.widgets = pushed
        for panel in panels:
            studio._push_design(panel.name)
        studio.designer_page.widgets = draft
        wait_frames(client)
        runtime.save()
    finally:
        runtime.close()
        client.close()


    settings.set_general(restore_dashboards=restore)
    client, studio, runtime = open_studio()
    try:
        original_engine = client.process
        client.restart_agent()
        assert client.process is original_engine
        if restore:
            assert studio.designer_page.widgets[0]['label'] == 'SYSTEM B'
            assert {widgets[0]['label'] for widgets in client.targets.values()} == {'SYSTEM A'}
            wait_frames(client)
        else:
            assert not client.targets
            assert studio.designer_page.widgets[0]['label'] == 'CPU LOAD'
        client.disconnect_agent()
        studio._stop_live()
        # The legacy session still contains the before-Stop data until Studio saves.
        # Engine replacement must use its acknowledged Stop from the assignment file.
        client.restart()
        assert client.request('assignment_state')['targets'] == {}
        assert not client.targets
    finally:
        runtime.close()
        client.close()


def test_engine_imports_legacy_mosaic_and_keeps_stopped_state_on_fresh_attach(legacy):
    store, displays = legacy
    library = store.path.parent.parent
    with_legacy = store.path.read_bytes()

    def open_engine():
        return EngineClient(lambda: displays.displays, fake=True, watch=False, library_folder=library)

    client = open_engine()
    try:
        state = client.request('assignment_state')
        assert state['targets']['Right']['widgets'][0]['label'] == 'SYSTEM A'
        assert state['mosaic']['arrangement']['bezel_gap'] == 102
        assert state['mosaic']['excluded'] == ['Right']
        client.restart_agent()
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            client.tick([])
            if client.mosaic_update and client.mosaic_update['active'] == ['Left']:
                break
            time.sleep(.03)
        assert client.mosaic_update['active'] == ['Left']
        client.disconnect_agent()
        client.stop()
    finally:
        client.close()
    client = open_engine()
    try:
        assert client.pushed_mosaic() is None
        assert not client.targets
        assert store.path.read_bytes() == with_legacy
    finally:
        client.close()


def test_new_revision_fences_previous_render_before_driver_write(legacy, monkeypatch):
    from ax206_dashboard import assignments

    store, displays = legacy
    document = store.load()
    panel = asdict(displays.displays[-1])
    started, release = Event(), Event()
    frames = Queue()

    class Panel(FakeDisplay):
        def show_frame(self, pixels):
            frames.put(pixels)

    def render(widgets, **options):
        label = widgets[0]['label']
        if label == 'SYSTEM A':
            started.set()
            assert release.wait(5)
        return label.encode('ascii')

    monkeypatch.setattr(assignments, 'dashboard_frame', render)
    engine = EnginePipe(lambda: LocalAgent('test-installation', sessions=DisplaySessions(Panel)))
    try:
        initial = engine.request('start', panel=panel, widgets=document['active']['Right'])
        assert started.wait(5)
        latest = engine.request('start', panel=panel, widgets=document['widgets'])
        assert latest['revision'] > initial['revision']
        release.set()
        assert frames.get(timeout=5) == b'SYSTEM B'
    finally:
        release.set()
        engine.close()


def test_failed_stop_keeps_last_commit_and_foreign_installation_cannot_restore_it(legacy, monkeypatch):
    store, displays = legacy
    folder = store.path.parent.parent
    panels = {panel.name: asdict(panel) for panel in displays.displays}
    output = Assignments(None, 'install-a')
    output.attach(folder, restore=True, panels=panels)
    committed = output.path.read_bytes()
    before = output.view()

    def fail_write(*args):
        raise OSError('disk write failed')

    monkeypatch.setattr(output, '_save', fail_write)
    with pytest.raises(OSError, match='disk write failed'):
        output.stop()
    assert output.view() == before
    assert output.path.read_bytes() == committed

    replacement = Assignments(None, 'install-b')
    with pytest.raises(ValueError, match='different installation'):
        replacement.attach(folder, restore=True, panels=panels)
    assert replacement.view()['targets'] == {}
    assert output.path.read_bytes() == committed
