from datetime import datetime
import os
from uuid import uuid4

import pytest

from ax206_dashboard import display_power
from ax206_dashboard.display_power import BLACK_FRAME, DisplayPower, PowerFrame
from ax206_dashboard.studio_settings import DEFAULTS


def test_idle_night_and_resume_preserve_each_saved_brightness(monkeypatch):
    tick = [0]
    monkeypatch.setattr(display_power, 'monotonic', lambda: tick[0])
    local = [datetime(2026, 12, 1, 22, 59)]
    idle = [59]
    preferences = {**DEFAULTS, 'dim_after_minutes': 1, 'night_schedule': True, 'sleep_behavior': 'off'}
    power = DisplayPower(local_time=lambda: local[0], idle_seconds=lambda: idle[0])
    keys = {'left', 'right'}
    left = {'backlight': 80, 'orientation': 0}
    right = {'backlight': 15, 'orientation': 90}
    render = lambda panel: panel['backlight']

    def levels():
        power.update(preferences, keys)
        return [power.state.frame(panel, render) for panel in (left, right)]

    assert levels() == [80, 15]
    tick[0], idle[0] = 1, 60
    assert levels() == [25, 15]
    local[0] = local[0].replace(hour=23, minute=0)
    assert levels() == [10, 10]
    local[0] = local[0].replace(day=2, hour=0)
    assert levels() == [10, 10]
    local[0] = local[0].replace(hour=7)
    assert levels() == [25, 15]

    power.set_sleeping(True)
    assert levels() == [BLACK_FRAME, BLACK_FRAME]
    assert power.should_send('left', power.state)
    assert power.should_send('right', power.state)
    assert not power.should_send('unattached', power.state)
    power.acknowledge('left', power.state)
    assert not power.should_send('left', power.state)
    assert power.should_send('right', power.state)
    assert not power.delivered.is_set()
    power.acknowledge('right', power.state)
    assert power.delivered.is_set()
    sleep_frame = power.state
    power.set_sleeping(False)
    tick[0], idle[0] = 2, 0
    assert levels() == [80, 15]
    assert not power.should_send('right', sleep_frame)
    assert power.should_send('right', power.state)
    assert [left['backlight'], right['backlight']] == [80, 15]


def test_sleep_clock_and_hold_modes_use_the_local_output_size():
    local = [datetime(2026, 12, 1, 23, 45)]
    power = DisplayPower(local_time=lambda: local[0])
    panel = {'backlight': 100, 'orientation': 90}
    settings = {**DEFAULTS, 'sleep_behavior': 'clock', 'time_format': '12', 'night_schedule': True}
    power.update(settings, {'panel'})
    power.set_sleeping(True)
    power.update(settings, {'panel'})
    assert power.state.clock == '11:45 PM'
    assert power.state.clock_date.endswith('2026-12-01')
    assert power.state.level == 10
    frame = power.state.frame(panel, lambda _: None)
    assert len(frame) == len(BLACK_FRAME) and frame != BLACK_FRAME
    local[0] = local[0].replace(day=2, hour=0)
    power.update(settings, {'panel'})
    assert power.state.clock == '11:45 PM'
    assert power.state.clock_date.endswith('2026-12-01')
    assert power.state.frame(panel, lambda _: None) == frame
    power.update({**settings, 'sleep_behavior': 'keep'}, {'panel'})
    assert power.state.frame(panel, lambda _: None) is None


def test_night_schedule_uses_local_minute_boundaries_and_updates_its_cap():
    local = [datetime(2026, 12, 1, 21, 14)]
    power = DisplayPower(local_time=lambda: local[0], idle_seconds=lambda: 120)
    settings = {**DEFAULTS, 'night_schedule': True, 'night_start': '21:15', 'night_end': '06:20',
                'night_brightness_cap': 35}

    def at(hour, minute, **changes):
        local[0] = local[0].replace(hour=hour, minute=minute)
        redraw = power.update({**settings, **changes}, {'panel'})
        return power.state.mode, power.state.level, redraw

    assert at(21, 14) == ('normal', None, False)
    assert at(21, 15) == ('night', 35, True)
    assert at(0, 0) == ('night', 35, False)
    assert at(6, 19, night_brightness_cap=15) == ('night', 15, True)
    assert at(6, 20) == ('normal', None, True)
    daytime = {'night_start': '12:00', 'night_end': '13:30'}
    assert at(12, 0, **daytime) == ('night', 35, True)
    assert at(12, 30, **daytime, dim_after_minutes=1) == ('night', 25, True)
    assert at(13, 30, **daytime) == ('normal', None, True)
    assert at(12, 0, night_start='12:00', night_end='12:00') == ('normal', None, False)


@pytest.mark.parametrize('mode', ['sleep-clock', 'shutdown-clock'])
def test_timestamp_brightness_honors_the_lowest_cap(monkeypatch, mode):
    monkeypatch.setattr(display_power, 'dashboard_frame', lambda _, *, backlight, orientation: backlight)
    for backlight, night_cap, expected in [(80, None, 25), (15, None, 15), (80, 10, 10), (5, 10, 5)]:
        panel = {'backlight': backlight, 'orientation': 0}
        timestamp = PowerFrame(mode, night_cap)
        assert timestamp.frame(panel, lambda _: pytest.fail('A timestamp should replace the dashboard.')) == expected
        assert panel['backlight'] == backlight


@pytest.mark.skipif(os.name != 'nt', reason='Uses Windows console input and named pipes')
def test_console_idle_pipe_reads_a_sample_after_the_client_closes(monkeypatch):
    from ax206_dashboard import windows_idle

    pipe = windows_idle.PIPE + '.test-' + uuid4().hex
    monkeypatch.setattr(windows_idle, 'PIPE', pipe)
    reporter = windows_idle.ConsoleIdleReporter()
    session = reporter.console()
    if not reporter.available or reporter.session.value != session:
        pytest.skip('Requires the active Windows console session')
    listener = windows_idle._IdlePipe()
    try:
        assert listener.poll(session) is None
        assert reporter()
        assert listener.poll(session) >= 0
        assert reporter()
        assert listener.poll(session + 1) is None
    finally:
        listener.close()
