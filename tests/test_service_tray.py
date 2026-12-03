"""Menu actions use Browser Studio and intentional Windows service controls."""

import os
from types import SimpleNamespace

import pytest

from ax206_dashboard import service_tray as tray


def test_tray_opens_each_browser_destination(monkeypatch):
    opened = []
    monkeypatch.setattr(tray, 'open_studio', opened.append)

    for action in ('studio', 'source-settings'):
        tray.dispatch(action)

    assert opened == ['', '#plugin-settings']
    assert [label for label, action in tray.ENTRIES if action in tray.SECTIONS] == [
        'Open Browser Studio', 'Data Source Settings']
    assert 'Open Designer' not in [label for label, _ in tray.ENTRIES]


def test_tray_opens_the_overlay_helper(monkeypatch):
    launched = []
    monkeypatch.setattr(tray.subprocess, 'CREATE_NO_WINDOW', 0, raising=False)
    monkeypatch.setattr(tray.subprocess, 'Popen', lambda args, **kwargs: launched.append(args))
    tray.dispatch('overlay')
    assert launched == [[tray.sys.executable, '-m', 'ax206_dashboard', 'overlay']]
    assert ('Open Overlay Controls', 'overlay') in tray.ENTRIES


@pytest.mark.parametrize('action', ['restart', 'stop'])
def test_tray_needs_confirmation_before_interrupting_running_outputs(monkeypatch, action):
    dispatched = []
    current = SimpleNamespace(state=tray.RUNNING)
    monkeypatch.setattr(tray, '_status', lambda: current)
    monkeypatch.setattr(tray, 'manage', dispatched.append)
    monkeypatch.setattr(tray, 'notice', lambda *args: 7)
    tray.dispatch(action)
    assert not dispatched

    monkeypatch.setattr(tray, 'notice', lambda *args: 6)
    tray.dispatch(action)
    assert dispatched == [action]


def test_tray_starts_stopped_service_and_rejects_pending_state(monkeypatch):
    dispatched = []
    current = SimpleNamespace(state=tray.STOPPED)
    monkeypatch.setattr(tray, '_status', lambda: current)
    monkeypatch.setattr(tray, 'manage', dispatched.append)
    monkeypatch.setattr(tray, 'notice', lambda *args: None)

    tray.dispatch('start')
    tray.dispatch('stop')
    tray.dispatch('restart')
    current.state = tray.START_PENDING
    with pytest.raises(OSError, match='changing state'):
        tray.dispatch('restart')

    assert dispatched == ['start']


def test_tray_restart_is_ignored_if_service_stops_during_confirmation(monkeypatch):
    current = SimpleNamespace(state=tray.RUNNING)
    dispatched = []

    def confirm(*args):
        current.state = tray.STOPPED
        return 6

    monkeypatch.setattr(tray, '_status', lambda: current)
    monkeypatch.setattr(tray, 'notice', confirm)
    monkeypatch.setattr(tray, 'manage', dispatched.append)
    tray.dispatch('restart')
    assert not dispatched


@pytest.mark.parametrize(('state', 'disabled'), [
    (tray.STOPPED, {'stop', 'restart'}), (tray.RUNNING, {'start'}),
    (tray.START_PENDING, {'start', 'stop', 'restart'}), (tray.STOP_PENDING, {'start', 'stop', 'restart'}),
    (None, {'start', 'stop', 'restart'}),
])
def test_tray_disables_service_actions_for_current_state(monkeypatch, state, disabled):
    monkeypatch.setattr(tray, '_status', lambda: None if state is None else SimpleNamespace(state=state))
    assert tray.disabled_service_actions() == disabled


@pytest.mark.parametrize(('confirmed', 'expected'), [(6, ['manual-start']), (7, [])])
def test_browser_startup_request_uses_existing_elevated_manager(monkeypatch, confirmed, expected):
    dispatched = []
    request = {'id': 'request', 'enabled': False, 'expires_at': 200}
    monkeypatch.setattr(tray, 'startup_request', lambda: request)
    monkeypatch.setattr(tray, 'notice', lambda *_: confirmed)
    monkeypatch.setattr(tray, 'manage', dispatched.append)
    tray.dispatch('apply-startup')
    assert dispatched == expected


@pytest.mark.skipif(os.name != 'nt', reason='requires the Windows notification area')
def test_windows_tray_menu_queues_every_action():
    queued = []
    icon = tray.TrayIcon(queued.append, name='AX206TrayTest', title='AX206 Tray Test', entries=tray.ENTRIES)
    try:
        assert icon.icon.visible
        for item in icon.icon.menu:
            item(icon.icon)
        assert queued == [action for _, action in tray.ENTRIES]
    finally:
        icon.close()


@pytest.mark.skipif(os.name != 'nt', reason='requires a Windows native menu')
def test_windows_tray_rebuilds_native_menu_for_current_state(monkeypatch):
    import ctypes as ct
    from ctypes import wintypes as wt

    from pystray._util import win32

    current = SimpleNamespace(state=tray.RUNNING)
    monkeypatch.setattr(tray, '_status', lambda: current)
    get_state = ct.windll.user32.GetMenuState
    get_state.argtypes = (wt.HMENU, wt.UINT, wt.UINT)
    get_state.restype = wt.UINT
    menus = []

    def track(menu, *_):
        menus.append({action for index, (_, action) in enumerate(tray.ENTRIES)
                      if get_state(menu, index, 0x400) & win32.MFS_DISABLED})  # MF_BYPOSITION
        return 0

    monkeypatch.setattr(win32, 'SetForegroundWindow', lambda *_: None)
    monkeypatch.setattr(win32, 'GetCursorPos', lambda *_: None)
    monkeypatch.setattr(win32, 'TrackPopupMenuEx', track)
    icon = tray.TrayIcon(lambda action: pytest.fail(action), name='AX206StateTest', title='AX206 Tray State Test',
                        entries=tray.ENTRIES, disabled_actions=tray.disabled_service_actions)
    try:
        icon.icon._on_notify(0, win32.WM_RBUTTONUP)
        current.state = tray.STOPPED
        icon.icon._on_notify(0, win32.WM_RBUTTONUP)
        current.state = tray.RUNNING
        icon.icon._on_notify(0, win32.WM_RBUTTONUP)
        assert menus == [{'start'}, {'stop', 'restart'}, {'start'}]
    finally:
        icon.close()
