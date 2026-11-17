"""Uptime measures the OS boot lifetime, not the Studio process."""

import ctypes
from types import SimpleNamespace

import pytest

from ax206_dashboard import system_uptime
from ax206_dashboard.sensors import SystemSampler


def test_windows_uptime_uses_64_bit_counter_without_a_shell(monkeypatch):
    ticks = 60 * 86400 * 1000 + 12345
    counter = lambda: ticks
    monkeypatch.setattr(system_uptime, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(system_uptime.ctypes, 'WinDLL', lambda *args, **kwargs: SimpleNamespace(GetTickCount64=counter), raising=False)
    assert system_uptime.uptime_seconds() == ticks / 1000
    assert counter.restype is ctypes.c_ulonglong and counter.argtypes == []


@pytest.mark.parametrize('seconds,expected', [(0, '00:00:00'), (3661.9, '01:01:01'),
                                            (86400 + 7384, '1d 02:03:04'), (60 * 86400, '60d 00:00:00')])
def test_uptime_format_and_unavailable_sampling(monkeypatch, seconds, expected):
    monkeypatch.setattr(system_uptime, 'uptime_seconds', lambda: seconds)
    sampler = SystemSampler(SimpleNamespace(read=lambda **kwargs: {'uptime': system_uptime.uptime_row()}, agent_cpu=lambda: None))
    reading = sampler.read().readings['uptime']
    assert reading.value == expected and reading.status == 'READING'
    assert reading.number is None
    monkeypatch.setattr(system_uptime, 'uptime_seconds', lambda: None)
    assert sampler.read().readings['uptime'].value == '—'


def test_boot_clock_is_used_and_bad_os_reads_are_unavailable(monkeypatch):
    monkeypatch.setattr(system_uptime, 'os', SimpleNamespace(name='posix'))
    clock = SimpleNamespace(CLOCK_BOOTTIME=7, clock_gettime=lambda clock_id: 12345 if clock_id == 7 else None)
    monkeypatch.setattr(system_uptime, 'time', clock)
    assert system_uptime.uptime_seconds() == 12345
    clock.clock_gettime = lambda clock_id: float('nan')
    assert system_uptime.uptime_seconds() is None
    def failed(clock_id):
        raise OSError('unavailable')
    clock.clock_gettime = failed
    assert system_uptime.uptime_seconds() is None


def test_uptime_source_and_matching_widget_update_live(tk_root, monkeypatch):
    import tkinter as tk
    from ax206_dashboard.designer_page import DesignerPage
    from ax206_dashboard.plugins import find_field
    from tests.test_designer_page import _host
    for child in list(tk_root.winfo_children()):
        child.destroy()
    _, field = find_field('system-monitor', 'uptime')
    assert field.source == 'SYSTEM UPTIME' and field.kind == 'READOUT' and field.refresh == '1000MS'
    now = [100]
    monkeypatch.setattr(system_uptime, 'uptime_seconds', lambda: now[0])
    sampler = SystemSampler()
    page = DesignerPage(tk.Frame(tk_root), _host(tk_root))
    page.add_buttons['uptime'].invoke()
    for seconds, expected in ((100, '00:01:40'), (101, '00:01:41')):
        now[0] = seconds
        reading = sampler.read().readings['uptime']
        page.apply_sensor_values({field.source: reading.value})
        assert page._selected_widget()['value'] == expected
        assert page.live_value.cget('text') == expected
