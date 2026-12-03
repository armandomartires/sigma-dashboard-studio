"""Overlay placement and a paired Browser Studio push through a Windows window."""

from dataclasses import replace
import os
import socket
from time import monotonic, sleep
from uuid import uuid4

import pytest

from ax206_dashboard.desktop_monitors import Monitor, Placement, WindowsDesktop, monitor_key
from ax206_dashboard.desktop_overlay import DRIVER, OverlayControl, OverlayMailbox, OverlayPlacements
from ax206_dashboard.service_data import read_json, write_json
from test_pairing import certificate
from test_studio_api import service, stage


def test_monitor_keys_and_placement_follow_the_selected_work_area():
    left = monitor_key(r'\\.\DISPLAY2', 'monitor-a')
    assert left.startswith('Display 2 [')
    assert left == monitor_key(r'\\.\display2', 'MONITOR-A')
    assert left != monitor_key(r'\\.\DISPLAY2', 'monitor-b')
    assert Monitor(left, (-1920, -100, 0, 980)).overlay_bounds() == (-496, -84, 480, 320)
    assert Monitor(left, (-1920, -100, 0, 980)).overlay_bounds(Placement('Bottom left', 150)) == (-1904, 484, 720, 480)
    x, y, w, h = Monitor(left, (100, 200, 360, 410)).overlay_bounds()
    assert 100 <= x < x + w <= 360 and 200 <= y < y + h <= 410
    assert abs(w / h - 1.5) < .02
    screen = Monitor(left, (-1920, -100, 0, 980))
    for position, expected in {'Top center': (-1200, -84), 'Bottom center': (-1200, 644),
                               'Left center': (-1904, 280), 'Right center': (-496, 280)}.items():
        assert screen.overlay_bounds(Placement(position)) == (*expected, 480, 320)
    assert screen.drawer_bounds(Placement('Top center', drawer='top')) == (-1012, -100, 104, 18)
    assert screen.drawer_bounds(Placement('Bottom center', drawer='bottom')) == (-1012, 962, 104, 18)
    for edge, expected in {'left': (-1920, 280), 'right': (-480, 280),
                           'top': (-1200, -100), 'bottom': (-1200, 660)}.items():
        tucked = Placement(origin=(.5, .5), drawer=edge)
        opened = replace(tucked, drawer=None, origin=screen.drawer_open_origin(tucked))
        assert screen.overlay_bounds(opened) == (*expected, 480, 320)
    free = Placement(origin=screen.free_origin(Placement(), -1700, 240), opacity=70, drawer='left')
    assert screen.overlay_bounds(free) == (-1700, 240, 480, 320)
    assert screen.drawer_bounds(free) == (-1920, 348, 18, 104)

    def snapped_bounds(x, y):
        placement = Placement(origin=screen.free_origin(Placement(), x, y))
        return screen.overlay_bounds(replace(placement, origin=screen.snapped_origin(placement)))

    assert snapped_bounds(-1912, -84) == (-1920, -100, 480, 320)
    assert snapped_bounds(-485, 651) == (-480, 660, 480, 320)
    assert snapped_bounds(-1903, 200) == (-1903, 200, 480, 320)


def test_monitor_placements_round_trip_independently_and_preserve_failed_writes(tmp_path, monkeypatch):
    follow = OverlayPlacements(tmp_path)
    assert not follow.enabled
    assert follow.get('new-monitor') == Placement()
    left, right = Placement('Bottom left', 75, (.3, .8), 63, 'left'), Placement('Top left', 150)
    follow.set_enabled(True)
    follow.save('left', left)
    follow.save('right', right)
    reopened = OverlayPlacements(tmp_path)
    assert reopened.enabled
    assert reopened.get('left') == left and reopened.get('right') == right
    vertical = Placement('Bottom center', drawer='bottom', drawer_full_edge=True, drawer_edge='bottom', drawer_depth=257)
    reopened.save('bottom', vertical)
    reopened.save('disabled', Placement('Top center', drawer_mode=False))
    reloaded = OverlayPlacements(tmp_path)
    assert reloaded.get('bottom') == vertical
    assert reloaded.get('disabled') == Placement('Top center', drawer_mode=False)

    def refuse(*_):
        raise OSError('write denied')

    monkeypatch.setattr('ax206_dashboard.desktop_overlay.write_json', refuse)
    with pytest.raises(OSError, match='write denied'):
        reopened.save('left', Placement())
    assert reopened.get('left') == OverlayPlacements(tmp_path).get('left') == left


def test_full_drawer_spans_each_monitor_edge_and_uses_size_for_depth():
    monitor = Monitor('Secondary', (-1600, -880, 0, -40), (-1600, -900, 0, 0))
    placement = Placement(size=75, drawer_full_edge=True)
    for position, edge, opened, handle in (
        ('Left center', 'left', (-1600, -900, 360, 900), (-1600, -900, 18, 900)),
        ('Right center', 'right', (-360, -900, 360, 900), (-18, -900, 18, 900)),
        ('Top center', 'top', (-1600, -900, 1600, 240), (-1600, -900, 1600, 18)),
        ('Bottom center', 'bottom', (-1600, -240, 1600, 240), (-1600, -18, 1600, 18)),
    ):
        assert monitor.overlay_bounds(replace(placement, corner=position)) == opened
        assert monitor.drawer_bounds(replace(placement, drawer=edge)) == handle
        assert monitor.overlay_bounds(replace(placement, drawer_edge=edge)) == opened
    assert monitor.overlay_bounds(replace(placement, drawer_mode=False)) == (
        monitor.overlay_bounds(Placement(size=75)))
    assert monitor.overlay_bounds(replace(placement, corner='Right center', drawer_depth=257)) == (-257, -900, 257, 900)
    assert monitor.overlay_bounds(replace(placement, corner='Top center', drawer_depth=257)) == (-1600, -900, 1600, 257)
    assert monitor.overlay_bounds(replace(placement, corner='Top center', drawer_depth=1000)) == (-1600, -900, 1600, 900)


def test_native_drag_depth_follows_acknowledged_browser_policy():
    from ax206_dashboard.screen_overlay import overlay_canvas_size, overlay_settings

    monitor = {'controls_version': 6, 'corner': 'Right center', 'drawer_full_edge': True,
               'reserve_desktop_space': True, 'resize_token': 7, 'drawer_depth': 520,
               'screen': {'width': 3440, 'height': 1440, 'drawer_edge': 'right'}, 'dock_size': [520, 1392]}
    policy = {'resize_token': 7, 'drawer_depth': 480, 'reserve_desktop_space': True}
    assert overlay_canvas_size(overlay_settings(monitor, policy)) == (520, 1392)
    assert overlay_canvas_size(overlay_settings(monitor, {**policy, 'resize_token': 8})) == (480, 1440)


@pytest.mark.skipif(os.name != 'nt', reason='requires a Windows desktop')
@pytest.mark.skipif(os.environ.get('AX206_TEST_NATIVE_APPBAR') != '1',
                    reason='requires opting into a temporary work-area change on the signed-in desktop')
def test_windows_reserved_drawer_restores_work_area_and_tracks_grip_drag():
    import ctypes as ct
    from ctypes import wintypes as wt
    import tkinter as tk
    from types import SimpleNamespace

    from ax206_dashboard.overlay_window import OverlayWindow

    desktop = WindowsDesktop()
    desktop.enable_monitor_dpi()
    if not (monitors := desktop.monitors()):
        pytest.skip('No interactive Windows monitor.')
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip('No Tk desktop available.')
    root.withdraw()
    monitor = next(iter(monitors.values()))
    if monitor.work[2] != (monitor.screen or monitor.work)[2]:
        root.destroy()
        pytest.skip('A pre-existing appbar occupies the test monitor’s right edge.')

    def wait_for(check):
        deadline = monotonic() + 6
        while monotonic() < deadline:
            root.update()
            if check():
                return
            sleep(.025)
        pytest.fail('The Windows appbar did not reach the expected bounds.')

    saved = []

    def save(placement):
        saved.append(placement)
        return True

    view = OverlayWindow(root, desktop, monitor, save)
    placement = Placement('Right center', drawer_full_edge=True, drawer_depth=120, reserve_desktop_space=True)
    app = tk.Toplevel(root)
    app.geometry(f'300x200+{monitor.work[0] + 30}+{monitor.work[1] + 30}')
    app.state('zoomed')
    root.update()
    desktop.user.GetWindowRect.argtypes = (wt.HWND, ct.POINTER(wt.RECT))
    desktop.user.GetWindowRect.restype = wt.BOOL

    def app_right():
        rect = wt.RECT()
        assert desktop.user.GetWindowRect(desktop.handle(app), ct.byref(rect))
        return rect.right

    original_app_right = app_right()
    try:
        view.present(bytes(480 * 320 * 2), monitor, placement)
        wait_for(lambda: desktop.monitors()[monitor.key].work[2] == monitor.work[2] - 120)
        wait_for(lambda: app_right() == original_app_right - 120)
        assert view.bounds[2] == 120 and view.resize_grip.winfo_viewable()
        assert view.label.winfo_width() == view.photo.width()
        assert view.label.winfo_height() == view.photo.height()
        x, y = view.resize_grip.winfo_rootx(), view.resize_grip.winfo_rooty()
        view.start_drawer_resize(SimpleNamespace(x_root=x, y_root=y))
        view.drag_drawer_resize(SimpleNamespace(x_root=x - 37, y_root=y))
        wait_for(lambda: desktop.monitors()[monitor.key].work[2] == monitor.work[2] - 157)
        wait_for(lambda: app_right() == original_app_right - 157)
        view.finish_drawer_resize(SimpleNamespace(x_root=x - 37, y_root=y))
        assert saved[-1].drawer_depth == 157
        view.set_drawer('right')
        wait_for(lambda: desktop.monitors()[monitor.key].work == monitor.work and view.handle.winfo_viewable())
        wait_for(lambda: app_right() == original_app_right)
        assert view.bounds[2] == 18
        view.set_drawer(None)
        wait_for(lambda: desktop.monitors()[monitor.key].work[2] == monitor.work[2] - 157 and view.slide_after is None)
        assert view.bounds[2] == 157
    finally:
        view.close()
        try:
            wait_for(lambda: desktop.monitors()[monitor.key].work == monitor.work)
        finally:
            root.destroy()


def test_helper_only_advertises_edge_settings_to_an_upgraded_service():
    from ax206_dashboard.agent_output import AgentOutput

    monitor = 'Display 1 [test]'
    mailbox = OverlayMailbox()
    mailbox.monitors = {monitor: {'corner': 'Bottom center', 'enabled': False, 'drawer_mode': False,
                                  'drawer_full_edge': True, 'drawer_depth': 257,
                                  'screen': {'width': 1920, 'height': 1080, 'drawer_edge': None}}}
    body = []

    class Server:
        version = 1

        def call(self, endpoint, request, _session):
            assert endpoint == 'outputs'
            body.append(request)
            response = {'overlays': {monitor: {'enabled': False}}}
            if self.version >= 2:
                response['overlay_version'] = self.version
            if self.version == 2:
                assert 'drawer_full_edge' not in request['overlay_monitors'][monitor]
            return response

    server = Server()
    output = AgentOutput(server, 'session', mailbox.agent(str(uuid4())))
    try:
        legacy = {monitor: {'corner': 'Bottom right', 'enabled': False}}
        assert body[-1]['overlay_monitors'] == legacy
        output.refresh()
        assert body[-1]['overlay_monitors'] == legacy
        server.version = 2
        output.refresh()
        output.refresh()
        assert body[-1]['overlay_version'] == 2
        assert body[-1]['overlay_monitors'] == {monitor: {'corner': 'Bottom center', 'enabled': False,
                                                         'drawer_mode': False}}
        server.version = 3
        output.refresh()
        output.refresh()
        assert body[-1]['overlay_version'] == 3
        assert 'screen' not in body[-1]['overlay_monitors'][monitor]
        assert 'drawer_depth' not in body[-1]['overlay_monitors'][monitor]
        server.version = 4
        output.refresh()
        output.refresh()
        assert body[-1]['overlay_version'] == 4
        assert body[-1]['overlay_monitors'] == mailbox.monitors
    finally:
        output.close()


@pytest.mark.skipif(os.name != 'nt', reason='requires a Windows desktop')
def test_browser_selects_an_overlay_target_and_recovers_its_monitor(stage, certificate, tmp_path):
    import ctypes as ct
    from ctypes import wintypes as wt
    import tkinter as tk
    from types import SimpleNamespace

    desktop = WindowsDesktop()
    desktop.enable_monitor_dpi()
    actual = desktop.monitors()
    if not actual:
        pytest.skip('No interactive Windows monitor.')
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip('No Tk desktop available.')
    root.withdraw()
    second = next(iter(actual.values()))
    left, top, right, bottom = second.work
    middle = (left + right) // 2
    # Exercise routing to a real monitor while offering a separate test target.
    first = Monitor('Test secondary', (left, top, middle, bottom))
    detected = {monitor.key: monitor for monitor in (first, second)}
    desktop.monitors = detected.copy
    installation = tmp_path / 'overlay'
    installation.mkdir()
    control = OverlayControl(root, desktop, installation, SimpleNamespace(marker=installation / 'activate'))
    control.tick()
    assert not control.mailbox.keys
    control.enabled.set(True)
    control.set_enabled()

    def wait_for(test, seconds=14):
        limit = monotonic() + seconds
        while monotonic() < limit:
            root.update()
            if result := test():
                return result
            sleep(.04)
        pytest.fail('The expected Windows overlay state did not arrive.')

    def close_control():
        if not control.stopped.is_set():
            control.close()
        if control.worker is not None:
            control.worker.join(timeout=6)

    try:
        _, config, _ = stage
        cert, key = certificate
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        write_json(config, {**read_json(config), 'pairing': {
            'host': '127.0.0.1', 'port': port, 'certificate': str(cert), 'key': str(key)}})
        with service(stage) as (browser, code, _, local_devices):
            browser.unlock(code)
            code, invite = browser.call('/api/v1/agent-invitations', 'POST', {})
            assert code == 201
            invitation = tmp_path / 'invitation.json'
            write_json(invitation, {**invite, 'endpoint': f'https://localhost:{port}', 'ca_pem': cert.read_text()})
            control.connect(invitation)

            def displays():
                return {row['display_ref']['device_key']: row for row in browser.get('status')['panels']
                        if row['display_ref']['driver'] == DRIVER}

            def command(action, **fields):
                current = browser.get('status')
                result = browser.call(f'/api/v1/{action}', 'POST', {
                    **{key: current[key] for key in ('epoch', 'revision')}, **fields},
                    {'Idempotency-Key': str(uuid4())})
                assert result[0] == 200, result

            def monitors():
                return {row['device_key']: row for row in browser.get('status')['overlay_monitors']}

            wait_for(lambda: set(monitors()) == set(detected))
            assert not displays()
            reference = monitors()[second.key]
            command('add-screen-overlay', display_ref=reference)
            wait_for(lambda: set(displays()) == {second.key} and displays()[second.key]['attached'])
            command('push', display_ref=reference, design_id=browser.get('designs')['designs'][0]['id'])
            written = wait_for(lambda: displays()[second.key]['last_write'])
            assert set(control.windows) == {second.key} and not local_devices
            window = control.windows[second.key].window
            assert window.winfo_viewable()
            rect = wt.RECT()
            desktop.user.GetWindowRect.argtypes = (wt.HWND, ct.POINTER(wt.RECT))
            desktop.user.GetWindowRect.restype = wt.BOOL
            assert desktop.user.GetWindowRect(desktop.handle(window), ct.byref(rect))
            assert (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top) == second.overlay_bounds()
            assert desktop.user.GetWindowLongW(desktop.handle(window), -20) & 0x08000000
            first_frame = control.windows[second.key].last_frame
            # No Browser Studio calls while the windows receive another frame.
            wait_for(lambda: control.windows[second.key].last_frame > first_frame)

            control.identify_button.invoke()
            assert set(control.identifiers) == {first.key, second.key}
            for monitor in (first, second):
                badge = control.identifiers[monitor.key]
                assert badge.winfo_viewable()
                assert next(iter(badge.children.values())).cget('text') == f'windows-overlay / {monitor.key}'
                assert desktop.user.GetWindowRect(desktop.handle(badge), ct.byref(rect))
                assert (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top) == monitor.identification_bounds()
            wait_for(lambda: not control.identifiers)

            placement = Placement('Bottom left', 125)
            control.selected_monitor.set(second.key)
            control.load_placement()
            control.corner_choice.set(placement.corner)
            control.save_placement()
            control.size_slider.set(placement.size)
            assert control.windows[second.key].bounds == second.overlay_bounds(placement)
            assert desktop.user.GetWindowRect(desktop.handle(window), ct.byref(rect))
            assert (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top) == second.overlay_bounds(placement)

            view = control.windows[second.key]
            assert view.label.cget('cursor') == 'fleur'
            pointer = lambda x, y: SimpleNamespace(x_root=x, y_root=y)
            x, y, width, height = view.bounds
            center_x, center_y = x + width // 2, y + height // 2
            target = pointer(center_x + 85, center_y - 50)
            view.start(pointer(center_x, center_y))
            view.drag(target)
            view.finish(target)
            moved = control.placements.get(second.key)
            assert moved.origin is not None and control.corner.get() == 'Free position'
            assert view.bounds[:2] != second.overlay_bounds(placement)[:2]

            for horizontal, vertical in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                x, y, width, height = view.bounds
                mouse_x = x + (2 if horizontal < 0 else width - 2)
                mouse_y = y + (2 if vertical < 0 else height - 2)
                view.label.event_generate('<Motion>', rootx=mouse_x, rooty=mouse_y)
                assert view.label.cget('cursor') == ('size_nw_se' if horizontal == vertical else 'size_ne_sw')
                target = pointer(mouse_x + 24 * horizontal, mouse_y)
                view.start(pointer(mouse_x, mouse_y))
                view.drag(target)
                view.finish(target)
                new_x, new_y, new_width, new_height = view.bounds
                assert new_width > width and new_height > height
                anchor = (x + width if horizontal < 0 else x, y + height if vertical < 0 else y)
                assert (new_x + new_width if horizontal < 0 else new_x,
                        new_y + new_height if vertical < 0 else new_y) == anchor
            resized = control.placements.get(second.key)
            control.transparency_slider.set(37)
            expanded = control.placements.get(second.key)
            assert expanded.size > moved.size and expanded.opacity == 63
            assert expanded.origin == resized.origin
            assert view.window.attributes('-alpha') == pytest.approx(.63, abs=.01)
            x, y, width, height = view.bounds
            center_x, center_y = x + width // 2, y + height // 2
            _, top, right, _ = second.work
            target = pointer(center_x + right - width - x - 8, center_y + top - y + 8)
            view.start(pointer(center_x, center_y))
            assert view.label.cget('cursor') == 'fleur'
            view.drag(target)
            assert view.bounds[:2] == (right - width - 8, top + 8)
            view.finish(target)
            expanded = control.placements.get(second.key)
            assert expanded.origin == (1, 0) and view.bounds[:2] == (right - width, top)

            view.window.event_generate('<Leave>', rootx=right, rooty=top)
            assert not view.drawer_left.winfo_manager() and not view.drawer_right.winfo_manager()
            view.label.event_generate('<Enter>', rootx=right - width // 2, rooty=top + height // 2)
            assert view.drawer_left.cget('text') == '<' and view.drawer_right.cget('text') == '>'
            for button, photo, side_x in zip((view.drawer_left, view.drawer_right), view.drawer_photos[:2],
                                             (0, width - 18), strict=True):
                position = button.place_info()
                assert (int(position['x']), int(position['y'])) == (side_x, (height - 36) // 2)
                rgb = window.tk.call(str(view.photo), 'get', side_x, position['y'])
                blended = window.tk.call(str(photo), 'get', 0, 0)
                assert blended == tuple(int(.75 * pixel + .25 * tint) for pixel, tint in zip(rgb, (25, 43, 54)))
            view.label.event_generate('<Leave>', rootx=right - 2, rooty=top + height // 2)
            assert view.drawer_right.winfo_manager() == 'place'
            view.drawer_left.invoke()
            assert control.placements.get(second.key).drawer == 'left'
            assert view.slide_after is not None
            moving = wait_for(lambda: view.bounds if view.slide_after and view.bounds != second.overlay_bounds(expanded)
                              else None)
            assert second.work[0] <= moving[0] < right - width
            assert desktop.user.GetWindowRect(desktop.handle(window), ct.byref(rect))
            assert (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top) == moving
            wait_for(view.handle_arrow.winfo_viewable)
            assert view.handle_arrow.cget('text') == '▶'
            view.handle_arrow.event_generate('<ButtonRelease-1>', x=9, y=52)
            expanded = replace(expanded, origin=(0, 0))
            assert control.placements.get(second.key) == expanded
            assert view.slide_after is not None
            opening = wait_for(lambda: view.bounds if view.slide_after and view.bounds[3] == height else None)
            assert opening[0] == second.work[0] and 0 < opening[2] < width
            wait_for(lambda: view.slide_after is None)
            assert view.bounds == second.overlay_bounds(expanded)
            assert view.arrow_window.state() == 'withdrawn'
            view.drawer_right.invoke()
            drawer = control.placements.get(second.key)
            wait_for(lambda: view.slide_after is None)
            assert drawer.drawer == 'right' and view.bounds == second.drawer_bounds(drawer)
            assert view.handle.winfo_ismapped() and view.window.attributes('-alpha') == .25
            wait_for(view.handle_arrow.winfo_viewable)
            assert view.handle_arrow.cget('text') == '◀'
            assert str(view.arrow_window.attributes('-transparentcolor')) == 'black'
            assert view.arrow_window.attributes('-alpha') == 1.0
            assert desktop.user.GetWindowRect(desktop.handle(view.arrow_window), ct.byref(rect))
            assert (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top) == view.bounds

            # Restart the helper against the same engine, identity and local placement file.
            original_control = control
            original_control.close()
            original_control.worker.join(timeout=6)
            assert not original_control.worker.is_alive()
            root = tk.Tk()
            root.withdraw()
            control = OverlayControl(root, desktop, installation, SimpleNamespace(marker=installation / 'activate'))
            control.tick()
            control.connect()
            control.selected_monitor.set(second.key)
            control.load_placement()
            assert (control.corner.get(), control.size_slider.get(), control.transparency_slider.get()) == (
                'Free position', expanded.size, 37)
            wait_for(lambda: second.key in control.windows and control.windows[second.key].handle_arrow.winfo_viewable())
            reopened = control.windows[second.key]
            assert reopened.bounds == second.drawer_bounds(drawer)
            assert reopened.handle_arrow.winfo_viewable() and reopened.window.attributes('-alpha') == .25
            reopened.handle.invoke()
            expanded = replace(expanded, origin=(1, 0))
            assert control.placements.get(second.key) == expanded
            assert reopened.slide_after is not None
            wait_for(lambda: reopened.slide_after is None)
            assert reopened.bounds == second.overlay_bounds(expanded)
            assert (reopened.label.winfo_width(), reopened.label.winfo_height()) == reopened.bounds[2:]
            assert reopened.window.attributes('-alpha') == pytest.approx(.63, abs=.01)

            del detected[second.key]
            wait_for(lambda: second.key not in control.windows and not displays()[second.key]['attached'])
            assert first.key not in control.windows
            detected[second.key] = second
            wait_for(lambda: displays()[second.key]['last_write'] > written and second.key in control.windows)

            command('configure-screen-overlay', display_ref=reference,
                    changes={'corner': 'Bottom center', 'size': 75, 'transparency': 45})
            expected = Placement('Bottom center', 75, opacity=55)
            wait_for(lambda: control.windows[second.key].placement == expected)
            assert control.windows[second.key].bounds == second.overlay_bounds(expected)
            assert control.windows[second.key].window.attributes('-alpha') == pytest.approx(.55, abs=.01)
            view = control.windows[second.key]
            view.drawer_buttons['top'].invoke()
            wait_for(lambda: view.slide_after is None and view.handle_arrow.winfo_viewable())
            assert view.bounds == second.drawer_bounds(replace(expected, drawer='top'))
            assert view.handle_arrow.cget('text') == '▼'
            view.handle.invoke()
            expanded_x, _, width, height = second.overlay_bounds(expected)
            top_edge, bottom_edge = second.work[1], second.work[3]
            wait_for(lambda: view.slide_after is None and view.bounds == (expanded_x, top_edge, width, height))
            view.drawer_buttons['bottom'].invoke()
            wait_for(lambda: view.slide_after is None and view.handle_arrow.winfo_viewable())
            assert view.bounds == second.drawer_bounds(replace(expected, drawer='bottom'))
            assert view.handle_arrow.cget('text') == '▲'
            command('configure-screen-overlay', display_ref=reference, changes={'drawer_mode': False})
            wait_for(lambda: not view.placement.drawer_mode and view.label.winfo_viewable())
            assert view.bounds == (expanded_x, bottom_edge - height, width, height)
            assert control.placements.get(second.key).origin[1] == 1
            view.show_drawer_buttons_at(view.bounds[0], view.bounds[1])
            assert not any(button.winfo_manager() for button in view.drawer_buttons.values())
            command('configure-screen-overlay', display_ref=reference, changes={'drawer_mode': True})
            wait_for(lambda: view.placement.drawer_mode)
            assert view.bounds == (expanded_x, bottom_edge - height, width, height)
            command('configure-screen-overlay', display_ref=reference, changes={'drawer_full_edge': True})
            screen_left, screen_top, screen_right, screen_bottom = second.screen or second.work
            wait_for(lambda: view.bounds == (screen_left, screen_bottom - height, screen_right - screen_left, height))
            depth = 257
            command('configure-screen-overlay', display_ref=reference, changes={'drawer_depth': depth})
            wait_for(lambda: view.bounds == (screen_left, screen_bottom - depth, screen_right - screen_left, depth))
            geometry = displays()[second.key]['overlay']['screen']
            assert geometry['width'] == screen_right - screen_left
            assert geometry['height'] == screen_bottom - screen_top
            view.drawer_buttons['left'].invoke()
            wait_for(lambda: view.slide_after is None and view.handle_arrow.winfo_viewable())
            assert view.bounds == (screen_left, screen_top, 18, screen_bottom - screen_top)
            assert desktop.user.GetWindowRect(desktop.handle(view.arrow_window), ct.byref(rect))
            assert (rect.left, rect.top, rect.right, rect.bottom) == (screen_left, screen_top, screen_left + 18, screen_bottom)
            view.handle.invoke()
            wait_for(lambda: view.slide_after is None and view.bounds == (screen_left, screen_top, depth, screen_bottom - screen_top))
            saved = OverlayPlacements(control.placements.path.parent).get(second.key)
            assert (saved.drawer_edge, saved.drawer_depth) == ('left', depth)
            from io import BytesIO
            from PIL import Image, ImageChops

            canvas_size = [depth, screen_bottom - screen_top]
            wait_for(lambda: displays()[second.key]['overlay']['canvas_size'] == canvas_size)
            artwork = {'id': 'below-ax206', 'kind': 'TEXT', 'x': 10, 'y': canvas_size[1] - 100, 'w': 100, 'h': 55,
                       'accent': '#ffffff', 'label': 'Native canvas', 'value': 'Preview'}
            document = {'format': 'ax206-canvas', 'version': 1, 'name': 'Tall overlay', 'size': canvas_size,
                        'widgets': [artwork]}
            status, data = browser.call('/api/v1/preview-draft', 'POST', {'document': document, 'display_ref': reference})
            assert status == 200
            with Image.open(BytesIO(data)) as preview:
                assert preview.size == tuple(canvas_size)
                command('push-draft', document=document, display_ref=reference)
                wait_for(lambda: view.image_size == tuple(canvas_size) and view.image is not None
                         and ImageChops.difference(preview, view.image).getbbox() is None)
                lower = preview.crop((0, canvas_size[1] - 100, depth, canvas_size[1] - 45))
                assert lower.getextrema() != ((7, 7), (8, 8), (10, 10))
            resize_x, resize_y = view.resize_grip.winfo_rootx(), view.resize_grip.winfo_rooty()
            view.start_drawer_resize(SimpleNamespace(x_root=resize_x, y_root=resize_y))
            view.finish_drawer_resize(SimpleNamespace(x_root=resize_x + 37, y_root=resize_y))
            wait_for(lambda: displays()[second.key]['overlay']['drawer_depth'] == depth + 37)
            command('configure-screen-overlay', display_ref=reference, changes={'drawer_depth': depth})
            wait_for(lambda: view.bounds[2] == depth)
            command('configure-screen-overlay', display_ref=reference, changes={'drawer_depth': None})
            wait_for(lambda: view.bounds == (screen_left, screen_top, width, screen_bottom - screen_top))
            wait_for(lambda: displays()[second.key]['overlay']['drawer_depth'] is None)
            command('configure-screen-overlay', display_ref=reference, changes={'drawer_full_edge': False})
            view = wait_for(lambda: window if (window := control.windows.get(second.key))
                            and not window.placement.drawer_full_edge else None)
            assert view.bounds[2:] == (width, height)
            view.set_drawer('left')
            wait_for(lambda: view.slide_after is None and view.handle_arrow.winfo_viewable())
            before_disable = displays()[second.key]['assignment_revision']
            command('configure-screen-overlay', display_ref=reference, changes={'enabled': False})
            wait_for(lambda: not control.windows and not displays()[second.key]['attached'])
            assert displays()[second.key]['overlay']['enabled'] is False
            assert displays()[second.key]['assignment_revision'] == before_disable
            command('configure-screen-overlay', display_ref=reference, changes={'enabled': True})
            view = wait_for(lambda: control.windows.get(second.key))
            assert view.placement.drawer is None and view.label.winfo_viewable()
            assert displays()[second.key]['overlay']['show_token'] > before_disable
            assert displays()[second.key]['assignment_revision'] == before_disable
            command('remove-display', display_ref=reference)
            wait_for(lambda: not control.windows and not displays() and second.key in monitors())
            command('add-screen-overlay', display_ref=reference)
            assert displays()[second.key]['assignment'] is None
            assert not control.windows
            command('push', display_ref=reference, design_id=browser.get('designs')['designs'][0]['id'])
            wait_for(lambda: second.key in control.windows)
            worker = control.worker
            control.instance.marker.touch()
            wait_for(lambda: root.state() == 'normal')
            control.dismiss()
            assert root.state() == 'withdrawn' and worker.is_alive()
            view = control.windows[second.key]
            assert view.label.winfo_viewable()
            view.set_drawer('right')
            wait_for(lambda: view.slide_after is None and view.handle_arrow.winfo_viewable())

        wait_for(lambda: second.key not in control.windows)
        with service(stage) as (browser, code, _, _):
            browser.unlock(code)
            wait_for(lambda: second.key in control.windows and displays()[second.key]['last_write'])
            assert control.worker is worker
            view = control.windows[second.key]
            assert view.placement.drawer == 'right' and view.handle_arrow.winfo_viewable()
            view.handle.invoke()
            wait_for(lambda: view.slide_after is None and view.label.winfo_viewable())
            assert (view.label.winfo_width(), view.label.winfo_height()) == view.bounds[2:]
    finally:
        close_control()
