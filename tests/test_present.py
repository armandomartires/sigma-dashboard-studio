"""Backlight dims the frame. Portrait turns it clockwise into 480×320."""

from types import SimpleNamespace

from ax206_dashboard.plate import ink_bounds
from ax206_dashboard.present import PHYSICAL_HEIGHT, PHYSICAL_WIDTH, present_frame


def _item(**overrides):
    values = {
        "name": "Left",
        "alias": "",
        "color": (255, 0, 0),
        "plate": False,
        "backlight": 100,
        "orientation": 0,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_zero_backlight_sends_black() -> None:
    frame = present_frame(_item(backlight=0, plate=True), text=False)
    assert frame == bytes(len(frame))
    assert len(frame) == PHYSICAL_WIDTH * PHYSICAL_HEIGHT * 2


def test_quarter_turns_change_the_name() -> None:
    upright = present_frame(_item(plate=True, orientation=0), text=True)
    side = present_frame(_item(plate=True, orientation=90), text=True)
    upside = present_frame(_item(plate=True, orientation=180), text=True)
    other = present_frame(_item(plate=True, orientation=270), text=True)
    full = present_frame(_item(plate=True, orientation=360), text=True)
    assert full == upside
    assert upright != upside
    assert side != other
    wide = ink_bounds(upright, PHYSICAL_WIDTH, PHYSICAL_HEIGHT)
    tall = ink_bounds(side, PHYSICAL_WIDTH, PHYSICAL_HEIGHT)
    assert wide is not None and tall is not None
    assert wide[2] - wide[0] > wide[3] - wide[1]
    assert tall[3] - tall[1] > tall[2] - tall[0]
