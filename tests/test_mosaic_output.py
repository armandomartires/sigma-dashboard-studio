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


def test_live_mosaic_renders_once_per_second_with_fresh_samples_and_failed_tile_removed(monkeypatch):
    from types import SimpleNamespace

    from ax206_dashboard import render
    from ax206_dashboard.plugins import Field, FieldView
    from ax206_dashboard.sensors import Reading

    now = 0
    renders, writes = [], []
    field = Field("load", "Load", "READOUT", "%", "CPU LOAD %", "")
    fields = (FieldView(field, "Load", "LIVE", 1000, True, plugin_id="system-monitor"),)

    def read(*, hardware):
        value = str(10 + int(now))
        reading = Reading(value, float(value), 0, "OK", "", "", "", (), value, value)
        return SimpleNamespace(readings={"load": reading})

    def raster(widgets, width, height):
        renders.append((widgets[0]["value"], widgets[0]["label"], width, height))
        return bytes(width * height * 2)

    def show(key, pixels):
        writes.append(key)
        if key == "right":
            raise OSError("disconnected")

    monkeypatch.setattr(render, "render_dashboard", raster)
    live = LiveDashboards(lambda *_: None, lambda: SimpleNamespace(read=read), lambda: now, show_mosaic=show)
    panels = {name: asdict(SavedDisplay(name, name.lower(), backlight=100)) for name in ("Left", "Right")}
    widgets = [{"kind": "READOUT", "source": field.source, "label": "Pushed", "value": "old"}]
    try:
        live.start_mosaic(MosaicArrangement("2x1", ("Left", "Right")), widgets, panels, revision=1)
        widgets[0]["label"] = "Unpushed edit"
        live.tick(fields)
        live._mosaic_worker.join(3)
        now = .99
        live.tick(fields)
        assert live.mosaic_update["active"] == ["Left"]
        assert live.mosaic_update["results"] == {"Left": None, "Right": "disconnected"}
        assert renders == [("10", "Pushed", 984, 320)]
        now = 1
        live.tick(fields)
        live._mosaic_worker.join(3)
        live.tick(fields)
        assert renders == [("10", "Pushed", 984, 320), ("11", "Pushed", 984, 320)]
        assert writes == ["left", "right", "left"]
    finally:
        live.close()


def test_live_mosaic_skips_busy_ticks_and_stop_skips_unsent_tiles(monkeypatch):
    from ax206_dashboard import render

    started = threading.Event()
    release = threading.Event()
    now = 0
    renders, writes = [], []

    def raster(widgets, width, height):
        renders.append(now)
        return bytes(width * height * 2)

    def show(key, pixels):
        writes.append(key)
        started.set()
        release.wait(5)

    monkeypatch.setattr(render, "render_dashboard", raster)
    live = LiveDashboards(lambda *_: None, clock=lambda: now, show_mosaic=show)
    panels = {name: asdict(SavedDisplay(name, name.lower(), backlight=100)) for name in ("Left", "Right")}
    try:
        live.start_mosaic(MosaicArrangement("2x1", ("Left", "Right")), [], panels, revision=1)
        live.tick([])
        assert started.wait(3)
        now = 4
        live.tick([])
        assert renders == [0]
        live.stop()
        release.set()
        live.close()
        live.tick([])
        assert writes == ["left"]
        assert live.mosaic_update is None
    finally:
        release.set()
        live.close()


def test_live_panel_ownership_handoffs_drain_the_previous_writer(monkeypatch):
    from ax206_dashboard import render

    old_started, old_done = threading.Event(), threading.Event()
    mosaic_started, mosaic_done = threading.Event(), threading.Event()
    rendered = threading.Event()
    writes = []

    def designer(name, widgets):
        if widgets[0]["label"] == "old":
            old_started.set()
            old_done.wait(5)
        writes.append(widgets[0]["label"])

    def raster(widgets, width, height):
        rendered.set()
        return bytes(width * height * 2)

    def mosaic(key, pixels):
        mosaic_started.set()
        mosaic_done.wait(5)
        writes.append("mosaic")

    monkeypatch.setattr(render, "render_dashboard", raster)
    live = LiveDashboards(designer, clock=lambda: 0, show_mosaic=mosaic)
    try:
        live.start("Left", [{"label": "old"}])
        live.tick([])
        assert old_started.wait(3)
        live.start_mosaic(MosaicArrangement("2x1", ("Left", "")), [],
                          {"Left": asdict(SavedDisplay("Left", "left", backlight=100))}, revision=1)
        live.tick([])
        assert rendered.wait(3)
        assert not mosaic_started.is_set()
        old_done.set()
        assert mosaic_started.wait(3)
        live.start("Left", [{"label": "new"}])
        live.tick([])
        assert writes == ["old"]
        mosaic_done.set()
        live._mosaic_worker.join(3)
        live.tick([])
        live.close()
        assert writes == ["old", "mosaic", "new"]
    finally:
        old_done.set()
        mosaic_done.set()
        live.close()


def test_retry_failed_slice_keeps_healthy_frames_moving(monkeypatch):
    from ax206_dashboard import render

    started, release = threading.Event(), threading.Event()
    now = 0
    writes = []
    right_attempt = 0

    def raster(widgets, width, height):
        assert widgets[0]['label'] == 'Pushed' and (width, height) == (1062, 320)
        return (b'\xf8\0' * 480 + b'\xff\xff' * 102 + b'\0\x1f' * 480) * height

    def show(key, pixels):
        nonlocal right_attempt
        assert pixels[:2] == (b'\xf8\0' if key == 'left' else b'\0\x1f')
        writes.append(key)
        if key == 'right':
            right_attempt += 1
            if right_attempt == 2:
                started.set()
                assert release.wait(5)
            if right_attempt < 3:
                raise OSError('Disconnected')

    monkeypatch.setattr(render, 'render_dashboard', raster)
    live = LiveDashboards(lambda *_: None, clock=lambda: now, show_mosaic=show)
    panels = {name: asdict(SavedDisplay(name, name.lower(), backlight=100)) for name in ('Left', 'Right')}
    draft = [{'label': 'Pushed'}]
    arrangement = MosaicArrangement('2x1', ('Left', 'Right'), bezel_gap=102)
    try:
        live.start_mosaic(arrangement, draft, panels, revision=1)
        draft[0]['label'] = 'Unpushed'
        live.tick([])
        live._mosaic_worker.join(3)
        live.tick([])
        assert live.mosaic_update['results']['Right'] == 'Disconnected'
        update = live.retry_mosaic('Right', panels['Right'], revision=2)
        assert update['active'] == ['Left'] and update['pending'] == ['Right']
        live.tick([])
        assert started.wait(3)
        now = 1
        live.tick([])
        live._mosaic_worker.join(3)
        live.tick([])
        assert writes == ['left', 'right', 'right', 'left']
        assert live.mosaic_update['pending'] == ['Right']
        release.set()
        live._retry_workers['Right'].join(3)
        live.tick([])
        assert live.mosaic_update['results']['Right'] == 'Disconnected'
        live.retry_mosaic('Right', panels['Right'], revision=3)
        live.tick([])
        live._retry_workers['Right'].join(3)
        live.tick([])
        assert live.mosaic_update['active'] == ['Left', 'Right']
        assert live.mosaic_session()['excluded'] == []
        now = 2
        live.tick([])
        live._mosaic_worker.join(3)
        assert writes[-2:] == ['left', 'right']
    finally:
        release.set()
        live.close()
