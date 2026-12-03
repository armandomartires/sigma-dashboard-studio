from ax206_dashboard.service_tray import tray_lifetime
from ax206_dashboard.state_json import read_json
from ax206_dashboard.studio_desktop import StudioDesktop


def test_windows_startup_request_waits_for_observed_policy_and_expires(tmp_path):
    clock = [10]
    mode = ['automatic']
    desktop = StudioDesktop(tmp_path / 'general.json', {'start_minimized': False, 'keep_in_tray': True},
                            startup_mode=lambda: mode[0], clock=lambda: clock[0])
    request = desktop.startup({'enabled': False})
    assert request['mode'] == 'automatic' and request['pending']['enabled'] is False
    assert read_json(desktop.path)['startup_request'] == request['pending']
    assert desktop.startup({'enabled': False}) == request
    mode[0] = 'manual'
    assert desktop.startup() == {'mode': 'manual', 'pending': None}
    assert desktop.startup({'enabled': True})['pending']['enabled'] is True
    clock[0] = 311
    assert desktop.startup() == {'mode': 'manual', 'pending': None}


def test_tray_presence_tracks_multiple_tabs_and_rejects_late_heartbeat(tmp_path):
    desktop = StudioDesktop(tmp_path / 'general.json', {'start_minimized': True, 'keep_in_tray': False},
                            clock=lambda: 10)
    assert tray_lifetime(read_json(desktop.path), False, now=10) == (False, False)
    for tab in ('a' * 32, 'b' * 32):
        desktop.presence({'tab': tab, 'open': True, 'sequence': 1})
    assert tray_lifetime(read_json(desktop.path), False, now=30) == (True, False)
    desktop.presence({'tab': 'a' * 32, 'open': False, 'sequence': 3})
    assert tray_lifetime(read_json(desktop.path), True, now=30) == (True, False)
    desktop.presence({'tab': 'b' * 32, 'open': False, 'sequence': 2})
    desktop.presence({'tab': 'a' * 32, 'open': True, 'sequence': 2})
    assert tray_lifetime(read_json(desktop.path), True, now=30) == (True, True)
    desktop.update_preferences({'start_minimized': False, 'keep_in_tray': True})
    assert read_json(desktop.path)['start_minimized'] is False
    assert tray_lifetime(read_json(desktop.path), True, now=30) == (True, False)
