"""IPv6 visibility changes presentation without losing discovered addresses."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from ax206_dashboard.network_display import address_text
from ax206_dashboard.plugins import PluginLibrary
from ax206_dashboard.sensors import Reading
from ax206_dashboard.live import LiveDashboards
from tests.test_live import _complete


@pytest.mark.parametrize('source,value,expected', [
    ('NETWORK INTERFACES', 'LAN [UP]: 192.0.2.1, 2001:db8::1\nVPN [UP]: fe80::1%7\nNIC [DOWN]: NO IP ADDRESS',
     'LAN [UP]: 192.0.2.1\nVPN [UP]: NO IPV4 ADDRESS\nNIC [DOWN]: NO IP ADDRESS'),
    ('/NET/INTERFACE/abc/IP', '192.0.2.1\nfe80::1%7\n2001:db8::1\n[DOWN]', '192.0.2.1\n[DOWN]'),
    ('/NET/INTERFACE/abc/IP', '2001:db8::1\n[DOWN]', 'NO IPV4 ADDRESS\n[DOWN]'),
    ('/NET/INTERFACE/abc/IP', '—', '—'),
    ('NETWORK INTERFACES', 'NO NETWORK INTERFACES', 'NO NETWORK INTERFACES'),
    ('OTHER TEXT', '2001:db8::1', '2001:db8::1'),
    ('/NET/INTERFACE/abc/IN', '1.250', '1.250'),
])
def test_address_visibility_preserves_ipv4_status_and_other_sources(source, value, expected):
    assert address_text(value, source) == expected
    assert address_text(value, source, True) == value


def test_ipv6_preference_persists_without_modifying_raw_readings(tmp_path):
    path = tmp_path / 'plugins.json'
    library = PluginLibrary(path, None)
    raw = Reading('LAN [UP]: 192.0.2.1, 2001:db8::1', None, 0, 'READING', 'NETWORK', '/net/interfaces', 'WINDOWS', (), '—', '—')
    library.remember('system-monitor', 'network-interfaces', raw)
    assert not library.include_ipv6
    assert library.reading('system-monitor', 'network-interfaces').value == 'LAN [UP]: 192.0.2.1'
    assert library.set_include_ipv6(True) is None
    assert library.reading('system-monitor', 'network-interfaces') is raw
    assert PluginLibrary(path, None).include_ipv6
    assert library.set_include_ipv6(False) is None
    assert not PluginLibrary(path, None).include_ipv6


def test_pushed_widgets_follow_ipv6_preference_on_next_frame():
    library = PluginLibrary(None, None)
    item = next(item for item in library.view('system-monitor').fields if item.field.id == 'network-interfaces')
    raw = Reading('LAN [UP]: 192.0.2.1, 2001:db8::1', None, 0, 'READING', 'NETWORK', '/net/interfaces', 'WINDOWS', (), '—', '—')
    now, sent = [0], []
    sampler = SimpleNamespace(read=lambda **kwargs: SimpleNamespace(readings={item.field.id: raw}))
    live = LiveDashboards(lambda name, widgets: sent.append(widgets[0]['value']), lambda: sampler, lambda: now[0])
    live.start('Left', [{'source': item.field.source}])
    try:
        live.tick((item,))
        _complete(live)
        assert sent == ['LAN [UP]: 192.0.2.1']
        now[0] = 1
        live.tick((replace(item, include_ipv6=True),))
        _complete(live)
        assert sent[-1] == raw.value
    finally:
        live.close()


def test_library_switch_and_queued_frames_keep_current_address_preference(tk_root, tmp_path, monkeypatch):
    from tests.test_workspace import make_window
    window = make_window(tk_root, tmp_path)
    original_live = window.live_dashboards
    try:
        raw = Reading('LAN [UP]: 192.0.2.1, 2001:db8::1', None, 0, 'READING', 'NETWORK', '/net/interfaces', 'WINDOWS', (), '—', '—')
        window.plugins.remember('system-monitor', 'network-interfaces', raw)
        page = window.designer_page
        page.add_buttons['network-interfaces'].invoke()
        assert page.widgets[-1]['value'] == 'LAN [UP]: 192.0.2.1'
        window.plugins.set_include_ipv6(True)
        window.switch_library(tmp_path / 'another-library')
        assert window.sources_page.ipv6_var.get() is True
        assert page.widgets[-1]['value'] == raw.value
        assert window.plugins.reading('system-monitor', 'network-interfaces', raw=True) is raw
        window.plugins.set_include_ipv6(False)
        queued = (window.target_name.get(), None, {'network-interfaces': raw}, {'NETWORK INTERFACES': raw.value})
        monkeypatch.setattr(original_live, 'tick', lambda fields: [queued])
        window._poll_live()
        assert page.widgets[-1]['value'] == 'LAN [UP]: 192.0.2.1'
    finally:
        window._close_engine()
