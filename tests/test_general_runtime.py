"""General settings drive startup, tray lifetime, libraries and restoration."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from ax206_dashboard.catalog import SavedDisplay
from ax206_dashboard.dashboard_art import default_widgets
from ax206_dashboard.desktop import DesktopRuntime
from ax206_dashboard.session import SessionStore
from ax206_dashboard.settings import AppSettings


class Value:
    def __init__(self, value):
        self.value = value
    def get(self):
        return self.value
    def set(self, value):
        self.value = value


class Root:
    def __init__(self):
        self.hidden = False
        self.destroyed = False
        self.callbacks = []
    def withdraw(self):
        self.hidden = True
    def deiconify(self):
        self.hidden = False
    def lift(self):
        pass
    def destroy(self):
        self.destroyed = True
    def protocol(self, *args):
        pass
    def bind(self, *args, **kwargs):
        pass
    def after(self, *args):
        self.callbacks.append(args)


class Tray:
    def __init__(self, enqueue):
        self.enqueue = enqueue
        self.closed = False
    def close(self):
        self.closed = True


class Startup:
    def __init__(self):
        self.calls = []
    def set_enabled(self, value):
        self.calls.append(value)


def host(tmp_path):
    settings = AppSettings(tmp_path / 'settings.json')
    settings.set_general(library_folder=str(tmp_path / 'library'))
    notes = []
    active = {}
    window = SimpleNamespace(root=Root(), studio=SimpleNamespace(settings=settings,
        desk=SimpleNamespace(store=SimpleNamespace(displays=[SavedDisplay('Left', 'left'), SavedDisplay('Right', 'right')]))),
        designer_page=SimpleNamespace(widgets=default_widgets(), selected='w3', zoom=150, _redraw=lambda: None),
        target_name=Value('Left'), preview_name=Value('Right'), _page='designer',
        _pages={'designer': None, 'preview': None, 'settings': None},
        live_dashboards=SimpleNamespace(targets=active),
        status=SimpleNamespace(configure=lambda **kwargs: notes.append(kwargs.get('text'))),
        switch_library=lambda folder: None, _restart_engine=lambda: notes.append('restart'))
    window.show = lambda page: setattr(window, '_page', page)
    window.live_dashboards.start = lambda name, widgets: active.update({name: widgets})
    return window, notes


def test_start_minimized_close_to_tray_show_and_explicit_quit(tmp_path):
    window, notes = host(tmp_path)
    runtime = DesktopRuntime(window, startup=Startup(), tray_factory=Tray)
    runtime.start()
    assert window.root.hidden
    assert not window.root.destroyed
    tray = runtime.tray
    tray.enqueue('show')
    runtime.poll()
    assert not window.root.hidden
    runtime.close_requested()
    assert window.root.hidden
    assert not window.root.destroyed
    tray.enqueue('restart')
    runtime.poll()
    assert 'restart' in notes
    tray.enqueue('quit')
    runtime.poll()
    assert window.root.destroyed
    assert tray.closed
    assert runtime.store.path.exists()


def test_close_without_keep_in_tray_really_exits(tmp_path):
    window, notes = host(tmp_path)
    window.studio.settings.set_general(start_minimized=False, keep_in_tray=False)
    runtime = DesktopRuntime(window, startup=Startup(), tray_factory=Tray)
    runtime.start()
    assert runtime.tray is None
    assert not window.root.hidden
    runtime.close_requested()
    assert window.root.destroyed


def test_failed_tray_never_hides_the_window(tmp_path):
    window, notes = host(tmp_path)
    def failure(*args):
        raise OSError('tray unavailable')
    runtime = DesktopRuntime(window, startup=Startup(), tray_factory=failure)
    runtime.start()
    assert not window.root.hidden
    runtime.close_requested()
    assert not window.root.hidden
    assert not window.root.destroyed
    assert any('tray unavailable' in note for note in notes)


def test_restart_restores_unsaved_editor_and_each_pushed_layout(tmp_path):
    window, notes = host(tmp_path)
    runtime = DesktopRuntime(window, startup=Startup(), tray_factory=Tray)
    runtime.start()
    window.designer_page.widgets[0]['label'] = 'UNSAVED LABEL'
    window.live_dashboards.start('Left', default_widgets()[:2])
    window.live_dashboards.start('Right', default_widgets()[2:4])
    runtime.save()
    runtime.close()

    restored, _notes = host(tmp_path)
    new_runtime = DesktopRuntime(restored, startup=Startup(), tray_factory=Tray)
    new_runtime.start()
    assert restored.designer_page.widgets[0]['label'] == 'UNSAVED LABEL'
    assert restored.designer_page.selected == 'w3'
    assert restored.designer_page.zoom == 150
    assert restored.target_name.get() == 'Left'
    assert restored.preview_name.get() == 'Right'
    assert [widget['id'] for widget in restored.live_dashboards.targets['Left']] == ['w1', 'w2']
    assert [widget['id'] for widget in restored.live_dashboards.targets['Right']] == ['w3', 'w4']
    new_runtime.close()


def test_restore_disabled_starts_fresh_and_does_not_push_saved_panels(tmp_path):
    window, _ = host(tmp_path)
    runtime = DesktopRuntime(window, startup=Startup(), tray_factory=Tray)
    runtime.start()
    window.designer_page.widgets[0]['label'] = 'OLD DESIGN'
    window.live_dashboards.start('Left', default_widgets())
    runtime.save()
    runtime.close()
    fresh, _ = host(tmp_path)
    fresh.studio.settings.set_general(restore_dashboards=False)
    restarted = DesktopRuntime(fresh, startup=Startup(), tray_factory=Tray)
    restarted.start()
    assert fresh.designer_page.widgets[0]['label'] == 'CPU LOAD'
    assert not fresh.live_dashboards.targets
    restarted.close()


@pytest.mark.parametrize('restart_mode', ['live', 'stopped', 'disabled', 'designer-handoff'])
def test_studio_restart_restores_calibrated_mosaic_and_pushed_widgets(tk_root, tmp_path, monkeypatch, restart_mode):
    from ax206_dashboard.mosaic import MosaicArrangement
    from ax206_dashboard.shell import StudioWindow
    from tests.test_workspace import make_window

    monkeypatch.setattr(StudioWindow, '_tick_live', lambda self: None)
    arrangement = MosaicArrangement('2x1', ('Left', 'Right'), bezel_gap=102)
    window = make_window(tk_root, tmp_path)
    runtime = DesktopRuntime(window, startup=Startup(), tray_factory=Tray)
    runtime.start()
    try:
        window.show('mosaic')
        window.mosaic_page._open('Desk AX206 calibrated', arrangement)
        window.designer_page.widgets[0]['label'] = 'LAST PUSHED LAYOUT'
        window.mosaic_page.push.invoke()
        window.designer_page.widgets[0]['label'] = 'NEWER UNPUSHED DRAFT'
        if restart_mode == 'stopped':
            window.mosaic_page.stop.invoke()
        elif restart_mode == 'designer-handoff':
            window._push_design('Right')
        elif restart_mode == 'live':
            window.mosaic_page.gap_scale.set(24)
        runtime.save()
        saved = runtime.store.load()
        if restart_mode == 'disabled':
            window.studio.settings.set_general(restore_dashboards=False)
        else:
            assert saved['mosaic']['arrangement']['bezel_gap'] == 102
    finally:
        runtime.close()
        window._close_engine()

    restored = make_window(tk_root, tmp_path)
    restarted = DesktopRuntime(restored, startup=Startup(), tray_factory=Tray)
    restarted.start()
    try:
        active = restored.live_dashboards.mosaic_session()
        if restart_mode == 'disabled':
            assert restored.mosaic_name.get() == 'DESK-WALL'
            assert active is None
        else:
            assert restored.mosaic_name.get() == 'Desk AX206 calibrated'
            assert restored.mosaic_page._arrangement() == arrangement
            assert restored.designer_page.widgets[0]['label'] == 'NEWER UNPUSHED DRAFT'
            if restart_mode == 'stopped':
                assert active is None
            else:
                assert active['widgets'][0]['label'] == 'LAST PUSHED LAYOUT'
                assert 'PUSH TO APPLY' in restored.mosaic_page.push_status.cget('text')
                assert active['excluded'] == (['Right'] if restart_mode == 'designer-handoff' else [])
                assert set(restored.live_dashboards.targets) == ({'Right'} if restart_mode == 'designer-handoff' else set())
    finally:
        restarted.close()
        restored._close_engine()


def test_library_switch_writes_current_layout_without_moving_old_files(tmp_path):
    window, _ = host(tmp_path)
    changes = []
    window.switch_library = changes.append
    startup = Startup()
    runtime = DesktopRuntime(window, startup=startup, tray_factory=Tray)
    runtime.start()
    runtime.save()
    old = runtime.store.path
    previous = window.studio.settings._document()
    new = tmp_path / 'other library'
    window.studio.settings.set_general(library_folder=str(new), start_with_os=False)
    runtime.apply(previous)
    assert runtime.store.path == new / 'layouts/last-session.json'
    assert old.exists()
    assert runtime.store.load()['widgets'][0]['label'] == 'CPU LOAD'
    assert changes[-1] == new
    assert startup.calls == [True, False]
    runtime.close()


def test_session_validation_preserves_bad_file_and_starts_with_visible_editor(tmp_path):
    window, notes = host(tmp_path)
    store = SessionStore(window.studio.settings.library_folder)
    store.save({'version': 1, 'widgets': [{'kind': 'READOUT'}]})
    runtime = DesktopRuntime(window, startup=Startup(), tray_factory=Tray)
    runtime.start()
    assert not window.root.hidden
    assert window.designer_page.widgets[0]['id'] == 'w1'
    assert list(store.path.parent.glob('last-session.invalid-*.json'))
    assert any('Could not restore dashboard' in note for note in notes)
    runtime.close()


def test_live_sensor_changes_do_not_continuously_rewrite_saved_design(tmp_path):
    window, _ = host(tmp_path)
    runtime = DesktopRuntime(window, startup=Startup(), tray_factory=Tray)
    first = runtime.signature(runtime.snapshot())
    window.designer_page.widgets[0]['value'] = '80'
    window.designer_page.widgets[0]['history'] = [30, 80]
    assert runtime.signature(runtime.snapshot()) == first
    window.designer_page.widgets[0]['label'] = 'NEW LABEL'
    assert runtime.signature(runtime.snapshot()) != first


def test_failed_runtime_change_rolls_back_saved_general_settings(tmp_path):
    from ax206_dashboard.catalog import DisplayDesk, DisplayStore
    from ax206_dashboard.studio import Studio
    settings = AppSettings(tmp_path / 'settings.json')
    studio = Studio(DisplayDesk(DisplayStore(tmp_path / 'displays.json'), lambda: []), settings)
    def fail(previous):
        raise OSError('startup permission denied')
    studio.general_changed = fail
    before = settings.start_with_os
    assert 'startup permission denied' in studio.set_general(start_with_os=not before)
    assert settings.start_with_os == before
    assert AppSettings(settings.path).start_with_os == before


def test_failed_settings_write_keeps_in_memory_general_values(tmp_path, monkeypatch):
    settings = AppSettings(tmp_path / 'settings.json')
    def fail():
        raise OSError('read-only')
    monkeypatch.setattr(settings, '_write', fail)
    assert settings.set_general(start_with_os=False) is not None
    assert settings.start_with_os is True


def test_settings_import_and_reset_apply_runtime_changes(tmp_path):
    from ax206_dashboard.catalog import DisplayDesk, DisplayStore
    from ax206_dashboard.studio import Studio
    settings = AppSettings(tmp_path / 'settings.json')
    studio = Studio(DisplayDesk(DisplayStore(tmp_path / 'displays.json'), lambda: []), settings)
    applied = []
    studio.general_changed = lambda previous: applied.append((previous['start_with_os'], settings.start_with_os))
    imported = tmp_path / 'import.json'
    imported.write_text(json.dumps(dict(settings._document(), start_with_os=False)), encoding='utf-8')
    assert studio.import_settings(imported) is None
    assert applied == [(True, False)]
    assert studio.reset_general() is None
    assert applied[-1] == (False, True)


def test_startup_entry_changes_only_its_own_value_and_is_idempotent():
    from ax206_dashboard.windows_startup import StartupRegistration, startup_command
    class Registry:
        HKEY_CURRENT_USER, KEY_READ, KEY_SET_VALUE, REG_SZ = 1, 2, 4, 1
        def __init__(self):
            self.values = {'Other app': 'leave alone'}
            self.writes = []
        def CreateKeyEx(self, *args):
            from contextlib import nullcontext
            return nullcontext(self)
        def QueryValueEx(self, key, name):
            if name not in self.values:
                raise FileNotFoundError(name)
            return self.values[name], self.REG_SZ
        def SetValueEx(self, key, name, reserved, kind, value):
            self.values[name] = value
            self.writes.append(name)
        def DeleteValue(self, key, name):
            del self.values[name]
    registry = Registry()
    # This fixture never touches the filesystem. Use a short workdir so the
    # Windows Run command limit does not obscure the registry operation.
    folder = Path(Path.cwd().anchor)
    registration = StartupRegistration(folder, registry=registry)
    registration.set_enabled(False)
    registration.set_enabled(True)
    registration.set_enabled(True)
    assert registry.values[registration.name] == startup_command(folder)
    assert len(registry.writes) == 1
    registration.set_enabled(False)
    assert registry.values == {'Other app': 'leave alone'}


def test_real_settings_controls_and_library_switch(tk_root, tmp_path):
    from ax206_dashboard.catalog import DisplayDesk, DisplayStore
    from ax206_dashboard.shell import StudioWindow
    from ax206_dashboard.studio import Studio
    from tests.test_plugin_library import _manifest
    for child in list(tk_root.winfo_children()):
        child.destroy()
    settings = AppSettings(tmp_path / 'settings.json')
    settings.set_general(library_folder=str(tmp_path / 'first'))
    studio = Studio(DisplayDesk(DisplayStore(tmp_path / 'displays.json'), lambda: []), settings)
    window = StudioWindow(tk_root, studio)
    runtime = DesktopRuntime(window, startup=Startup(), tray_factory=Tray)
    studio.general_changed = runtime.apply
    try:
        runtime.start()
        page = window.settings_page
        before = settings.update_channel
        for radio in page.channel_radios:
            assert not radio.enabled
            radio._activate()
        assert settings.update_channel == before
        download = page.general_checks[-1]
        assert not download.enabled
        assert download.state.cget('text') == 'UNAVAILABLE'
        download._activate()
        assert settings.download_updates is True
        new = tmp_path / 'second'
        plugin = new / 'plugins/room-temp'
        plugin.mkdir(parents=True)
        (plugin / 'plugin.json').write_text(json.dumps(_manifest()), encoding='utf-8')
        window.designer_page.widgets[0]['label'] = 'KEEP CURRENT DESIGN'
        assert studio.set_general(library_folder=str(new)) is None
        assert window.plugins.view('room-temp').plugin.name == 'ROOM TEMP'
        assert window.sources_page.library is window.plugins
        assert window.plugins.folder == new / 'plugins'
        assert window.designer_page.widgets[0]['label'] == 'KEEP CURRENT DESIGN'
        assert runtime.store.load()['widgets'][0]['label'] == 'KEEP CURRENT DESIGN'
    finally:
        runtime.close()
        window._close_engine()
