"""Continuous frames reuse a panel claim rather than reconfiguring USB."""

import pytest

from ax206_dashboard import driver
from ax206_dashboard.driver import DisplaySessions


class Panel:
    def __init__(self, key):
        self.key = key
        self.events = []

    def open(self):
        self.events.append('open')

    def show_frame(self, pixels):
        self.events.append(pixels)
        if pixels == b'fail':
            raise RuntimeError('pipe')

    def fill(self, *rgb):
        self.events.append(rgb)

    def close(self):
        self.events.append('close')


def test_continuous_frames_and_fill_reuse_the_same_panel_claim():
    made = []

    def factory(key):
        panel = Panel(key)
        made.append(panel)
        return panel

    sessions = DisplaySessions(factory)
    sessions.show('left', b'first')
    sessions.show('left', b'second')
    sessions.fill('left', (1, 2, 3))
    assert len(made) == 1
    assert made[0].events == ['open', b'first', b'second', (1, 2, 3)]
    sessions.close()
    assert made[0].events[-1] == 'close'


def test_failure_releases_only_affected_panel_and_retry_reopens():
    sessions = DisplaySessions(Panel)
    sessions.show('right', b'right')
    right = sessions.panels['right']
    sessions.show('left', b'first')
    left = sessions.panels['left']
    with pytest.raises(RuntimeError, match='pipe'):
        sessions.show('left', b'fail')
    assert left.events[-1] == 'close'
    assert sessions.panels['right'] is right
    sessions.show('left', b'retry')
    assert sessions.panels['left'] is not left
    assert right.events == ['open', b'right']
    sessions.close()


def test_unchanged_frame_policy_is_per_panel_and_rechecks_connection(monkeypatch):
    now = [0]
    monkeypatch.setattr(driver, 'monotonic', lambda: now[0])
    sessions = DisplaySessions(Panel)
    sessions.changed_frames_only = True
    sessions.show('left', b'frame')
    sessions.show('left', b'frame')
    sessions.show('right', b'frame')
    assert sessions.panels['left'].events == ['open', b'frame']
    assert sessions.panels['right'].events == ['open', b'frame']
    now[0] = 5
    sessions.show('left', b'frame')
    sessions.show('left', b'new')
    assert sessions.panels['left'].events == ['open', b'frame', b'frame', b'new']
    sessions.release('left')
    sessions.show('left', b'new')
    assert sessions.panels['left'].events == ['open', b'new']
    sessions.close()


@pytest.mark.parametrize(('configured', 'recovering', 'expected'), [
    (True, False, ['claim']),
    (False, False, ['configure', 'claim', 0x01, 0x81]),
    (True, True, ['claim', 0x01, 0x81]),
])
def test_reopening_preserves_existing_usb_configuration_and_pipes(configured, recovering, expected):
    from types import SimpleNamespace
    from ax206_dashboard.ax206 import _prepare

    events = []
    class USBError(Exception):
        pass
    def configuration():
        if not configured:
            raise USBError('unconfigured')
        return object()
    device = SimpleNamespace(
        is_kernel_driver_active=lambda interface: False,
        get_active_configuration=configuration,
        set_configuration=lambda: events.append('configure'),
        clear_halt=lambda endpoint: events.append(endpoint),
    )
    util = SimpleNamespace(claim_interface=lambda dev, interface: events.append('claim'))
    _prepare(device, SimpleNamespace(USBError=USBError), util, recovering=recovering)
    assert events == expected
