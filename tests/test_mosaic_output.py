"""Shared raster crop geometry and independent Mosaic transfer results."""

import threading
from dataclasses import asdict

import pytest

from ax206_dashboard.catalog import SavedDisplay
from ax206_dashboard.live import LiveDashboards
from ax206_dashboard.mosaic import MosaicArrangement, push_mosaic


@pytest.mark.parametrize("compensate", [True, False])
def test_mosaic_renders_once_and_sends_exact_quadrant_crops(monkeypatch, compensate):
    from ax206_dashboard import render

    arrangement = MosaicArrangement("2x2", ("Right", "", "Left", "Top"), compensate, 12)
    width, height = arrangement.size
    # Make both axes visible in the source pixels. Whole-color tiles alone
    # could hide a wrong crop offset or a flip.
    pixels = b"".join(bytes((x % 251, y % 251)) for y in range(height) for x in range(width))
    render_calls = []

    def raster(widgets, w, h):
        render_calls.append((widgets, w, h))
        return pixels

    monkeypatch.setattr(render, "render_dashboard", raster)
    sent = {}

    def show(key, frame):
        if key == "left-key":
            raise OSError("panel disappeared")
        sent[key] = frame

    panels = {name: asdict(SavedDisplay(name, name.lower() + "-key", orientation=angle, backlight=100))
              for name, angle in (("Left", 0), ("Right", 0), ("Top", 180))}
    widgets = [{"label": "SHARED"}]
    assert push_mosaic(arrangement, widgets, panels, show) == {
        "Right": None, "Left": "panel disappeared", "Top": None,
    }
    assert render_calls == [(widgets, width, height)]
    gap = 12 if compensate else 0
    assert sent["right-key"] == b"".join(bytes((x % 251, y % 251)) for y in range(320) for x in range(480))
    assert sent["top-key"] == b"".join(
        bytes((x % 251, y % 251)) for y in reversed(range(320 + gap, 640 + gap))
        for x in reversed(range(480 + gap, 960 + gap))
    )


def test_mosaic_handles_missing_portrait_and_backlight_independently():
    arrangement = MosaicArrangement("3x1", ("Missing", "Portrait", "Dim"))
    panels = {
        "Portrait": asdict(SavedDisplay("Portrait", "portrait-key", orientation=90)),
        "Dim": asdict(SavedDisplay("Dim", "dim-key", backlight=0)),
    }
    frames = {}
    result = push_mosaic(arrangement, [], panels, frames.__setitem__)
    assert "saved" in result["Missing"]
    assert "landscape" in result["Portrait"]
    assert result["Dim"] is None
    assert frames == {"dim-key": bytes(480 * 320 * 2)}


def test_live_targets_can_drain_and_stay_blocked_during_mosaic():
    started = threading.Event()
    finish = threading.Event()
    other_sent = threading.Event()
    writes = []

    def write(name, widgets):
        if name == "Left":
            started.set()
            finish.wait(5)
        writes.append((name, widgets))
        if name == "Other":
            other_sent.set()

    live = LiveDashboards(write, clock=lambda: 0)
    try:
        live.start("Left", [{"value": "old"}])
        live.tick([])
        assert started.wait(3)
        inflight, = live.stop_targets(("Left",))
        live.start("Left", [{"value": "new"}])
        live.start("Other", [])
        live.tick([], blocked={"Left"})
        assert other_sent.wait(3)
        finish.set()
        inflight.join(3)
        assert not inflight.is_alive()
        live.tick([], blocked={"Left"})
        assert writes == [("Other", []), ("Left", [{"value": "old"}])]
        live.tick([])
        live.close()
        assert writes[-1] == ("Left", [{"value": "new"}])
    finally:
        finish.set()
        live.close()
