"""Pre-migration Studio formats, output and restart behavior on synthetic data."""

from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import time

from PIL import __version__ as pillow_version, features
import pytest

from ax206_dashboard.catalog import DisplayStore
from ax206_dashboard.desktop import DesktopRuntime
from ax206_dashboard.engine_client import EngineClient
from ax206_dashboard.mosaic import MosaicArrangement, push_mosaic
from ax206_dashboard.present import dashboard_frame
from ax206_dashboard.session import SessionStore
from ax206_dashboard.shell import StudioWindow
from tests.test_general_runtime import Startup, Tray
from tests.test_workspace import make_window


@pytest.fixture
def legacy_library(tmp_path):
    fixtures = Path(__file__).with_name('fixtures') / 'legacy_studio'
    window_library = SessionStore(tmp_path / 'library')
    window_library.path.parent.mkdir(parents=True)
    shutil.copyfile(fixtures / 'last-session.json', window_library.path)
    return window_library, DisplayStore(fixtures / 'displays-v1.json')


@pytest.fixture
def baseline_frames(legacy_library):
    store, displays = legacy_library
    session = store.load()
    pushed = deepcopy(session['mosaic']['active']['widgets'])
    graph = pushed[1]
    graph.update(history=[0, 5, 1, 7.5], secondary_history=[3, 0, 2, 1.5], secondary_value='1.5')
    arrangement = MosaicArrangement.from_record(session['mosaic']['arrangement'])
    assert arrangement.size == (1062, 320)
    assert [arrangement.tile_box(i) for i in range(2)] == [(0, 0, 480, 320), (582, 0, 1062, 320)]
    panels = {panel.name: asdict(panel) for panel in displays.displays}
    slices = {}
    assert push_mosaic(arrangement, pushed, panels, slices.__setitem__) == {'Left': None, 'Right': None}
    right = panels['Right']
    return {
        'single': dashboard_frame(pushed, backlight=right['backlight'], orientation=right['orientation']),
        'draft': dashboard_frame(session['widgets']),
        **slices,
    }


def test_calibrated_legacy_outputs(legacy_library, baseline_frames):
    store, _ = legacy_library
    document = store.load()
    widgets = document['active']['Right']
    compound, graph = widgets
    cpu, status = compound['compound']['children']
    host, = status['compound']['children']
    assert (cpu['plugin'], cpu['source']) == ('system-monitor', 'CPU LOAD %')
    assert (host['plugin'], host['source']) == ('basic', 'HOST NAME')
    assert (graph['plugin'], graph['source'], graph['secondary_source']) == ('system-monitor', 'NET DOWN', 'NET UP')
    assert set(baseline_frames) == {'single', 'draft', 'port:2:8.1', 'port:2:8.4'}
    assert all(len(frame) == 480 * 320 * 2 for frame in baseline_frames.values())
    assert len(set(baseline_frames.values())) == 4


@pytest.mark.skipif(
    (sys.platform, pillow_version, features.version_module('freetype2')) != ('win32', '13.0.0', '2.14.3'),
    reason='Reference raster captured on Windows with Pillow 13.0.0 and FreeType 2.14.3',
)
def test_reference_raster_bytes(baseline_frames):
    assert {target: sha256(frame).hexdigest() for target, frame in baseline_frames.items()} == {
        'single': '440a5dd84e11232b76e1c71b68488fef55cae4fa7139ace10705b77bad76c016',
        'draft': '229d02678b47888f0748480f16014039ebf37fd6e4ed29ecd2e2581d1168511e',
        'port:2:8.1': '4cf70053d95bdf278e6d77c6fd1aa1e884af596c1cbf0f9d0bb99b4c6c7d09ad',
        'port:2:8.4': 'c7e2b6f126a7c469c76062c6db6f71f6b43c8b2235e854162f462b5f0743d6be',
    }


@pytest.mark.parametrize('restore', [True, False])
def test_legacy_studio_restore_then_push_and_stop(tk_root, tmp_path, monkeypatch, legacy_library, restore):
    store, displays = legacy_library
    monkeypatch.setattr(StudioWindow, '_tick_live', lambda self: None)
    window = make_window(tk_root, tmp_path)
    window.studio.desk.store.displays = displays.displays
    window.studio.settings.set_general(restore_dashboards=restore)
    runtime = DesktopRuntime(window, startup=Startup(), tray_factory=Tray)
    try:
        runtime.start()
        live = window.live_dashboards
        if restore:
            assert window.designer_page.widgets[0]['label'] == 'SYSTEM B'
            assert live.targets['Right'].widgets[0]['label'] == 'SYSTEM A'
            assert live.mosaic_session()['widgets'][0]['label'] == 'SYSTEM A'
            assert runtime.snapshot()['mosaic']['active']['excluded'] == ['Right']
            assert window.mosaic_page._arrangement().bezel_gap == 102
        else:
            assert window.designer_page.widgets[0]['label'] == 'CPU LOAD'
            assert not live.targets
            assert live.mosaic_session() is None

        window.designer_page.widgets = store.load()['widgets']
        window._push_design('Right')
        window.designer_page.widgets[0]['label'] = 'LATER EDIT'
        assert live.targets['Right'].widgets[0]['label'] == 'SYSTEM B'
        window._stop_live()
        runtime.save()
        saved = store.load()
        assert saved['widgets'][0]['label'] == 'LATER EDIT'
        assert saved['active'] == {}
        assert saved['mosaic']['active'] is None
    finally:
        runtime.close()
        window._close_engine()


@pytest.mark.parametrize('stop_offline', [False, True])
def test_engine_recovers_latest_intent_from_legacy_layouts_after_child_loss(legacy_library, monkeypatch, stop_offline):
    store, displays = legacy_library
    document = store.load()
    client = EngineClient(lambda: displays.displays, watch=False, fake=True)

    def wait_for_frame():
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            updates = client.tick([])
            if updates:
                assert [(name, error) for name, error, *_ in updates] == [('Right', None)]
                return
            time.sleep(.05)
        pytest.fail('Right did not report a frame')

    try:
        client.start('Right', document['active']['Right'])
        wait_for_frame()
        old = client.process
        old.kill()
        old.wait(timeout=3)
        client.events.put((old, {'event': 'frame', 'name': 'Right', 'error': 'old generation',
                                 'readings': {}, 'values': {}}))
        client.start('Right', document['widgets'])
        if stop_offline:
            client.stop()

        commands = []
        actual_write = client._write

        def record(message):
            commands.append(message)
            actual_write(message)

        monkeypatch.setattr(client, '_write', record)
        client.restart()
        assert client.request('ping') == 'ready'
        assert not [message for message in commands if message['op'] == 'start']
        state = client.request('assignment_state')
        if stop_offline:
            assert not state['targets']
            assert not client.targets
            assert client.tick([]) == []
        else:
            target = state['targets']['Right']
            assert target['panel']['key'] == 'port:2:8.4'
            assert target['widgets'] == document['widgets']
            wait_for_frame()
    finally:
        client.close()
