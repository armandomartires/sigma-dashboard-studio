"""Real subprocess IPC, design retention and backend replacement without USB."""

import time

from ax206_dashboard.catalog import SavedDisplay
from ax206_dashboard.dashboard_art import default_widgets
from ax206_dashboard.engine_client import EngineClient


def _frame(client, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        updates = client.tick([])
        if updates:
            assert updates[0][1] is None
            return updates[0]
        time.sleep(.05)
    raise AssertionError('No engine frame received')


def test_real_engine_restarts_and_retains_active_design():
    panel = SavedDisplay('Left', 'port:2:8.1', backlight=100)
    client = EngineClient(lambda: [panel], watch=False, fake=True)
    try:
        assert client.request('ping') == 'ready'
        widgets = default_widgets()
        widgets[0]['label'] = 'MY DESIGN'
        client.start('Left', widgets)
        widgets.clear()
        assert _frame(client)[0] == 'Left'
        retained = client.targets['Left']
        old = client.process
        client.restart()
        assert old.poll() is not None
        assert client.process.pid != old.pid
        assert _frame(client)[0] == 'Left'
        assert client.targets['Left'] is retained
        assert retained[0]['label'] == 'MY DESIGN'
        client.stop()
        client.restart()
        assert not client.targets
        assert client.request('ping') == 'ready'
    finally:
        client.close()
    assert client.process.poll() is not None


def test_real_engine_can_retry_a_fully_failed_mosaic_after_engine_restart():
    from dataclasses import asdict

    from ax206_dashboard.mosaic import MosaicArrangement

    panel = SavedDisplay('Right', 'right')
    client = EngineClient(lambda: [panel], watch=False, fake=True)

    def wait_until(predicate):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            client.tick([])
            update = client.mosaic_update
            if update is not None and predicate(update):
                return update
            time.sleep(.05)
        raise AssertionError('Mosaic retry timed out')

    try:
        client.start_mosaic(MosaicArrangement('2x1', ('', 'Right')), default_widgets(), {}, revision=1)
        wait_until(lambda update: update['results'].get('Right'))
        assert client.mosaic_session() is None
        client.restart()
        update = client.retry_mosaic('Right', asdict(panel), revision=2)
        assert update['pending'] == ['Right'] and update['active'] == []
        update = wait_until(lambda update: update['active'] == ['Right'])
        assert update['revision'] == 2 and update['pending'] == [] and update['results']['Right'] is None
        client.stop()
        assert client.mosaic_update is None
    finally:
        client.close()


def test_real_engine_replays_live_mosaic_and_keeps_unrelated_refreshes():
    from dataclasses import asdict

    from ax206_dashboard.mosaic import MosaicArrangement

    left = SavedDisplay('Left', 'left')
    other = SavedDisplay('Other', 'other')
    client = EngineClient(lambda: [left, other], watch=False, fake=True)

    def next_mosaic(previous=None):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            client.tick([])
            if client.mosaic_update is not None and client.mosaic_update is not previous:
                return client.mosaic_update
            time.sleep(.05)
        raise AssertionError('No live Mosaic frame received')

    try:
        client.start('Left', default_widgets())
        assert _frame(client)[0] == 'Left'
        client.start('Other', default_widgets())
        client.start_mosaic(MosaicArrangement('2x1', ('Left', 'Missing')), default_widgets(),
                            {'Left': asdict(left)}, revision=1)
        assert set(client.targets) == {'Other'}
        first = next_mosaic()
        assert first['active'] == ['Left']
        assert first['results'] == {
            'Left': None, 'Missing': 'Display is no longer saved.',
        }
        second = next_mosaic(first)
        client.restart()
        assert next_mosaic(second)['active'] == ['Left']
        assert _frame(client)[0] == 'Other'
        client.start_mosaic(MosaicArrangement('2x1', ('Left', 'Other'), bezel_gap=102), default_widgets(),
                            {'Left': asdict(left), 'Other': asdict(other)}, revision=2, excluded=('Other',))
        assert set(client.targets) == {'Other'}
        assert next_mosaic()['active'] == ['Left']
        assert client.mosaic_session()['excluded'] == ['Other']
        client.stop()
        client.restart()
        assert client.mosaic_update is None
        assert client._mosaic is None
    finally:
        client.close()


def test_engine_crash_and_source_changes_restore_active_targets():
    client = EngineClient(lambda: [SavedDisplay('Left', 'fake')], fake=True)
    try:
        client.start('Left', default_widgets())
        _frame(client)
        old = client.process
        old.kill()
        old.wait(timeout=3)
        _frame(client)
        assert client.process.pid != old.pid
        old = client.process
        client._sources = lambda: ('modified backend',)
        _frame(client)
        deadline = time.monotonic() + 5
        while client.process is old and time.monotonic() < deadline:
            client.tick([])
            time.sleep(.05)
        assert client.process is not old
        _frame(client)
    finally:
        client.close()


def test_window_design_and_selection_survive_engine_restart(tk_root, tmp_path):
    from ax206_dashboard.catalog import DisplayDesk, DisplayStore
    from ax206_dashboard.settings import AppSettings
    from ax206_dashboard.shell import StudioWindow
    from ax206_dashboard.studio import Studio

    for child in list(tk_root.winfo_children()):
        child.destroy()
    store = DisplayStore(tmp_path / 'displays.json')
    store.add(SavedDisplay('Left', 'fake'))
    client = EngineClient(lambda: store.displays, watch=False, fake=True)
    try:
        studio = Studio(DisplayDesk(store, client.scan), AppSettings(None), client.paint, client.show)
        window = StudioWindow(tk_root, studio, engine=client)
        page = window.designer_page
        page.widgets[0]['label'] = 'UNSAVED EDIT'
        page.selected = 'w3'
        page.zoom = 150
        window.target_name.set('Left')
        window._push_design('Left')
        window._restart_engine()
        assert window.designer_page is page
        assert page.widgets[0]['label'] == 'UNSAVED EDIT'
        assert page.selected == 'w3'
        assert page.zoom == 150
        assert window.target_name.get() == 'Left'
        assert _frame(client)[0] == 'Left'
    finally:
        client.close()
        for child in list(tk_root.winfo_children()):
            child.destroy()


def test_engine_commands_and_panel_removal_are_independent():
    panels = [SavedDisplay('Left', 'fake-left'), SavedDisplay('Right', 'fake-right')]
    client = EngineClient(lambda: panels, watch=False, fake=True)
    try:
        assert client.scan() == []
        client.paint('fake-left', 255, 0, 0)
        client.show('fake-left', bytes(480 * 320 * 2))
        client.present(panels[0], text=True)
        assert 'clock' in client.read().readings
        client.start('Left', default_widgets())
        client.start('Right', default_widgets())
        _frame(client)
        panels.pop(0)
        client.tick([])
        assert set(client.targets) == {'Right'}
        client.restart()
        assert _frame(client)[0] == 'Right'
    finally:
        client.close()


def test_render_error_keeps_layout_for_next_engine_restart():
    panel = SavedDisplay('Left', 'fake', orientation=45)
    client = EngineClient(lambda: [panel], watch=False, fake=True)
    try:
        client.start('Left', default_widgets())
        deadline = time.monotonic() + 5
        updates = []
        while not updates and time.monotonic() < deadline:
            updates = client.tick([])
            time.sleep(.05)
        assert updates[0][1] == 'unsupported orientation'
        assert 'Left' in client.targets
        panel = SavedDisplay('Left', 'fake')
        client.restart()
        assert _frame(client)[0] == 'Left'
    finally:
        client.close()


def test_telemetry_and_history_flow_without_pushing_to_usb():
    client = EngineClient(lambda: [], watch=False, fake=True)
    try:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            assert client.tick([]) == []
            if client.telemetry and len(client.telemetry.readings['cpu-load'].history) >= 2:
                break
            time.sleep(.05)
        assert client.telemetry.readings['cpu-load'].status == 'READING'
        assert len(client.telemetry.readings['cpu-load'].history) >= 2
        assert 'ram-total' in {field.id for field in client.telemetry.fields}
        assert not client.targets
    finally:
        client.close()
