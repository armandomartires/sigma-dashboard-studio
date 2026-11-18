"""The mosaic page follows the merged-canvas mockup."""

from ax206_dashboard.theme import palette_for


def _texts(widget) -> list[str]:
    found = []
    for kind in ("Label", "Button", "Radiobutton", "Checkbutton"):
        if widget.winfo_class() == kind:
            found.append(str(widget.cget("text")))
    for child in widget.winfo_children():
        found.extend(_texts(child))
    return found


def _host(root):
    from types import SimpleNamespace

    from ax206_dashboard.shell import StudioWindow

    class Host:
        def __init__(self) -> None:
            self.root = root
            self.p = palette_for("dark")
            self.shown = None
            self.pushed = False
            self.designer_page = SimpleNamespace(widgets=[])

        def show(self, page: str) -> None:
            self.shown = page

        def _push_mosaic(self, arrangement, revision, *, widgets=None, excluded=()):
            self.pushed = arrangement.displays, revision

        def _retry_mosaic(self, name, revision):
            self.retried = name
            return {"revision": revision, "results": {}, "active": ["Left"], "pending": [name]}

        def _stop_live(self):
            self.page.stop_updates()

        def _act(self, error, ok: str = "") -> None:
            self.acted = error

        def _button(self, parent, text, command, small: bool = False, danger: bool = False):
            return StudioWindow._button(self, parent, text, command, small, danger)

    return Host()


def test_mosaic_page_matches_the_mockup_and_assigns_panels(tk_root) -> None:
    root = tk_root
    from ax206_dashboard.mosaic_page import MosaicPage

    for child in list(root.winfo_children()):
        child.destroy()
    host = _host(root)
    frame = __import__("tkinter").Frame(root)
    page = MosaicPage(frame, host)
    host.page = page
    blob = "\n".join(_texts(frame))
    assert "ARRANGEMENT" in blob
    assert "MOSAIC CANVAS" in blob
    assert "SLICES" in blob
    assert "SAVE MOSAIC" in blob
    assert "CURRENT DESIGNER CANVAS" in blob
    assert host.mosaic_name.get() == "DESK-WALL"
    assert host.tiles.winfo_class() == "Frame"
    page.fill(
        {
            "displays": [
                {"name": "Right", "present": True},
                {"name": "Left", "present": True},
            ]
        }
    )
    shown = "\n".join(_texts(frame))
    assert "Right" in shown
    assert "Left" in shown
    page.push.invoke()
    assert host.pushed == (("Right", "Left"), 1)
    update = {"revision": 1, "results": {"Right": None, "Left": "Disconnected"}, "active": ["Right"]}
    page.apply_live_update(update)
    assert {"LIVE", "FAILED", "Disconnected"} <= set(_texts(host.tiles))
    page.stop.invoke()
    page.apply_live_update(update)
    assert page.live_status.cget("text") == "STOPPED"
    page.radios["1x2"].invoke()
    assert "480 × 664" in page.merged.cget("text")
    assert "X 0-479 · Y 344-663" in _texts(host.tiles)
    page.radios["2x1"].invoke()
    page.gap_scale.set(102)
    assert page.bezel_state.cget("text") == "ON"
    assert page.bezel_toggle.coords("knob")[0] == 16
    assert page.gap_scale.readout.cget("text") == "102PX"
    fill = page.gap_scale.track.coords("fill")
    assert fill[-2] == page.gap_scale.track.coords("thumb")[0] + 1
    page.bezel_toggle.invoke()
    assert page.bezel_state.cget("text") == "OFF"
    assert page.bezel_toggle.coords("knob")[0] == 2
    assert "960 × 320" in page.merged.cget("text")
    assert "X 480-959 · Y 0-319" in _texts(host.tiles)
    assert page.gap_scale.get() == 102
    page.bezel_toggle.invoke()
    assert "1062 × 320" in page.merged.cget("text")
    assert "X 582-1061 · Y 0-319" in _texts(host.tiles)


def test_mosaic_draft_changes_do_not_hide_pushed_slices(tk_root):
    import tkinter as tk
    from types import SimpleNamespace

    from ax206_dashboard.mosaic_page import MosaicPage

    host = _host(tk_root)
    host.frame_renderer = SimpleNamespace(request=lambda *_args, **_kwargs: None)
    widget = {"label": "Load", "source": "CPU LOAD %", "value": "42", "x": 0}
    host.designer_page.widgets = [widget]
    page = MosaicPage(tk.Frame(tk_root), host)
    page.fill({"displays": [{"name": name, "present": True} for name in ("Left", "Right", "Spare")]})
    page.set_visible(True)
    assert page.push_status.cget("text") == "PUSH TO START LIVE OUTPUT"
    page.push.invoke()
    page.apply_live_update({"revision": 1, "results": {}, "active": ["Left", "Right"]})
    assert page.push_status.cget("text") == "PREVIEW MATCHES LAST PUSH"

    widget.update(value="52", history=[42, 52])
    page.refresh_preview()
    assert page.push_status.cget("text") == "PREVIEW MATCHES LAST PUSH"
    widget["x"] = 20
    page.refresh_preview()
    assert "PUSH TO APPLY" in page.push_status.cget("text")
    widget["x"] = 0
    page.refresh_preview()
    assert page.push_status.cget("text") == "PREVIEW MATCHES LAST PUSH"

    page.gap_scale.set(102)
    page._on_gap()
    assert "PUSH TO APPLY" in page.push_status.cget("text")
    page.radios["1x2"].invoke()
    page.slots[1].set("Spare")
    pending = _texts(host.tiles)
    assert page.slices_title.cget("text") == "PUSHED SLICES"
    assert pending.count("LIVE") == 2 and "Spare" not in pending
    assert "X 504-983 · Y 0-319" in pending
    failure = {"revision": 1, "results": {"Right": "USB disconnected"}, "active": ["Left"]}
    page.apply_live_update(failure)
    assert {"Right", "FAILED", "USB disconnected"} <= set(_texts(host.tiles))

    block = host.tiles.winfo_children()[1]
    retry = next(widget for widget in block.winfo_children()
                 if widget.winfo_class() == "Button" and widget.cget("text") == "RETRY")
    retry.invoke()
    assert host.retried == "Right"
    page.apply_live_update(failure)
    assert {"LIVE", "RETRYING", "X 504-983 · Y 0-319"} <= set(_texts(host.tiles))
    assert "PUSH TO APPLY" in page.push_status.cget("text")

    page.push.invoke()
    page.apply_live_update(failure)
    assert page.push_status.cget("text") == "PREVIEW MATCHES LAST PUSH"
    assert "Right" not in _texts(host.tiles)
    assert {"Spare", "STARTING", "X 0-479 · Y 422-741"} <= set(_texts(host.tiles))


def test_saved_mosaic_round_trips_through_the_page(tk_root, tmp_path):
    import tkinter as tk

    from ax206_dashboard.catalog import DisplayDesk, DisplayStore
    from ax206_dashboard.mosaic_page import MosaicPage
    from ax206_dashboard.settings import AppSettings
    from ax206_dashboard.studio import Studio
    from tests.test_displays import _scan

    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), _scan)
    desk.rescan()
    desk.add("port:2:8.4", "Right")
    desk.add("port:2:8.1", "Left")
    settings_path = tmp_path / "settings.json"
    host = _host(tk_root)
    host.studio = Studio(desk, AppSettings(settings_path))
    host.studio.select("Right", True)
    page = MosaicPage(tk.Frame(tk_root), host)
    page.fill(host.studio.snapshot())
    page.radios["2x2"].invoke()
    page.slots[3].set("Right")
    page.gap_scale.set(90)
    page._save()
    assert host.acted is None
    assert host.studio.selected == {"Right"}

    host.studio.settings = AppSettings(settings_path)
    page._cancel()
    page.fill(host.studio.snapshot())
    page.saved_menu.invoke(0)
    assert page.layout.get() == "2x2"
    assert [slot.get() for slot in page.slots] == ["", "Left", "", "Right"]
    assert page.compensate.get() and page.gap_scale.get() == 90
    assert page.bezel_state.cget("text") == "ON"
    assert "1050 × 730" in page.merged.cget("text")
    assert "X 570-1049 · Y 410-729" in _texts(host.tiles)

    # Refreshing a draft preserves both holes and an unavailable saved assignment.
    snapshot = host.studio.snapshot()
    snapshot["displays"] = [item for item in snapshot["displays"] if item["name"] == "Left"]
    page.fill(snapshot)
    assert [slot.get() for slot in page.slots] == ["", "Left", "", "Right"]
    assert "OFFLINE" in _texts(host.tiles)


def test_arrangement_controls_protect_saved_calibration_and_keep_pushed_slices(tk_root, tmp_path, monkeypatch):
    import tkinter as tk
    from tkinter import messagebox

    from ax206_dashboard.catalog import DisplayDesk, DisplayStore
    from ax206_dashboard.mosaic import MosaicArrangement
    from ax206_dashboard.mosaic_page import MosaicPage
    from ax206_dashboard.settings import AppSettings
    from ax206_dashboard.studio import Studio
    from tests.test_displays import _scan

    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), _scan)
    desk.rescan()
    desk.add("port:2:8.1", "Left")
    desk.add("port:2:8.4", "Right")
    settings_path = tmp_path / "settings.json"
    host = _host(tk_root)
    host.studio = Studio(desk, AppSettings(settings_path))
    calibrated = MosaicArrangement("2x1", ("Left", "Right"), bezel_gap=102)
    name = "Desk AX206 calibrated"
    assert host.studio.save_mosaic(name, arrangement=calibrated) is None
    original = settings_path.read_bytes()
    unconfirmed = MosaicArrangement("1x2", ("Left", "Right"), bezel_gap=90)
    assert host.studio.save_mosaic(name, arrangement=unconfirmed)
    assert settings_path.read_bytes() == original
    page = MosaicPage(tk.Frame(tk_root), host)
    page.fill(host.studio.snapshot())
    page.saved_menu.invoke(0)
    page.push.invoke()
    page.apply_live_update({"revision": 1, "results": {}, "active": ["Left", "Right"]})

    assert page.templates_menu.index("end") == 3
    assert page._arrangement() == calibrated
    page.templates_menu.invoke("1 × 2 · STACKED")
    assert page._arrangement().grid == (1, 2)
    assert page.gap_scale.get() == 102
    page.custom_menu.invoke("4 × 1 GRID")
    page.slots[3].set("Right")
    page.bezel_toggle.invoke()
    page._set_name("  desk ax206 CALIBRATED  ")
    custom = MosaicArrangement("4x1", ("Left", "", "", "Right"), False, 102)
    assert page._arrangement() == custom
    legacy = MosaicArrangement.from_record({"layout": "4 × 1", "displays": ["Left", "Right"]})
    assert legacy.grid == (4, 1) and legacy.slots == ("Left", "Right", "", "")
    assert page.push_status.cget("text") == "UNAPPLIED CHANGES · PUSH TO APPLY"

    prompts = []
    answers = iter((False, True))

    def confirm(title, detail, **options):
        prompts.append((title, detail, options))
        return next(answers)

    monkeypatch.setattr(messagebox, "askyesno", confirm)
    page._save()
    assert page._arrangement() == custom and host.mosaic_name.get() == "  desk ax206 CALIBRATED  "
    assert settings_path.read_bytes() == original
    assert name in prompts[0][1] and prompts[0][2]["default"] == messagebox.NO
    page._cancel()
    assert host.mosaic_name.get() == name and page._arrangement() == calibrated
    assert page.push_status.cget("text") == "PREVIEW MATCHES LAST PUSH"

    page._show_arrangement(name, custom)
    page._save()
    page.fill(host.studio.snapshot())
    page.templates_menu.invoke("2 × 2 · QUAD")
    page._cancel()
    assert page._arrangement() == custom
    assert AppSettings(settings_path).mosaics == [custom.record(name)]

    # A restored live session may still be using the previous calibration.
    page.restore_session({"arrangement": calibrated.record(name), "active": {"widgets": []}})
    page.apply_live_update({"revision": 2, "results": {}, "active": ["Left", "Right"]})
    page._cancel()
    assert page._arrangement() == custom
    assert host.pushed == (("Left", "Right"), 2)
    assert "X 582-1061 · Y 0-319" in _texts(host.tiles)
    assert page.live_status.cget("text") == "LIVE · 2"


def test_mosaic_preview_uses_designer_widgets_and_discards_old_geometry(tk_root):
    import tkinter as tk
    from types import SimpleNamespace

    from PIL import Image, ImageColor, ImageTk

    from ax206_dashboard.mosaic_page import MosaicPage

    host = _host(tk_root)
    widgets = [{"label": "Current design"}]
    host.designer_page = SimpleNamespace(widgets=widgets)
    requests = []
    host.frame_renderer = SimpleNamespace(request=lambda key, values, **options: requests.append((key, values, options)))
    page = MosaicPage(tk.Frame(tk_root), host)
    page.fill({"displays": [{"name": "Only", "present": True}]})
    assert not requests
    page.set_visible(True)
    key, values, old = requests[-1]
    assert key == "mosaic" and values is widgets
    assert (old["width"], old["height"]) == (984, 320)
    page.radios["1x2"].invoke()
    current = requests[-1][2]
    assert (current["width"], current["height"]) == (480, 664)
    page.canvas.winfo_width = lambda: 488
    page.canvas.winfo_height = lambda: 672
    image = Image.new("RGB", (480, 664), "red")
    current["callback"](image)
    old["callback"](Image.new("RGB", (984, 320)))
    assert page._preview is image
    masked = ImageTk.getimage(page._photo)
    assert masked.size == (480, 640)
    assert masked.getpixel((0, 319))[:3] == (255, 0, 0)
    assert masked.getpixel((0, 320))[:3] == ImageColor.getrgb(page.p.void)
    page.set_visible(False)
    page.refresh_preview()
    assert len(requests) == 2
    current["callback"](Image.new("RGB", image.size))
    assert page._preview is image


def test_mosaic_preview_abuts_tiles_and_blends_bezel_once_at_crossing(tk_root):
    import tkinter as tk
    from types import SimpleNamespace

    from PIL import Image, ImageColor, ImageTk

    from ax206_dashboard.mosaic import MosaicArrangement
    from ax206_dashboard.mosaic_page import MosaicPage

    host = _host(tk_root)
    host.designer_page = SimpleNamespace(widgets=[])
    requests = []
    host.frame_renderer = SimpleNamespace(request=lambda _key, _widgets, **options: requests.append(options))
    page = MosaicPage(tk.Frame(tk_root), host)
    arrangement = MosaicArrangement("2x2", ("A", "B", "C", "D"), bezel_gap=24)
    page._open("Quad", arrangement)
    page.canvas.winfo_width = lambda: 968
    page.canvas.winfo_height = lambda: 648
    page.set_visible(True)
    colors = ((255, 0, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255))

    def finish_preview():
        selected = page._arrangement()
        raster = Image.new("RGB", selected.size, (0, 255, 0))
        for index, color in enumerate(colors):
            raster.paste(color, selected.tile_box(index))
        requests[-1]["callback"](raster)
        return ImageTk.getimage(page._photo).convert("RGB")

    pictured = finish_preview()
    assert pictured.size == (960, 640)
    assert pictured.getpixel((467, 120)) == colors[0]
    assert pictured.getpixel((492, 120)) == colors[1]
    assert pictured.getpixel((120, 307)) == colors[0]
    assert pictured.getpixel((120, 332)) == colors[2]
    bezel = ImageColor.getrgb(page.p.line_strong)
    half = lambda color: tuple((pixel * 127 + ink * 128 + 127) // 255 for pixel, ink in zip(color, bezel))
    assert pictured.getpixel((479, 120)) == half(colors[0])
    assert pictured.getpixel((480, 120)) == half(colors[1])
    assert pictured.getpixel((120, 319)) == half(colors[0])
    assert pictured.getpixel((120, 320)) == half(colors[2])
    assert pictured.getpixel((480, 320)) == half(colors[3])

    page.bezel_toggle.invoke()
    pictured = finish_preview()
    assert pictured.size == (960, 640)
    assert pictured.getpixel((479, 319)) == colors[0]
    assert pictured.getpixel((480, 319)) == colors[1]
    assert pictured.getpixel((479, 320)) == colors[2]
    assert pictured.getpixel((480, 320)) == colors[3]


def test_studio_mosaic_push_uses_current_widgets_and_actual_results(tk_root, tmp_path, monkeypatch):
    import time

    from ax206_dashboard import render
    from tests.test_workspace import make_window

    window = make_window(tk_root, tmp_path)
    window.live_dashboards.clock = lambda: 0
    page = window.mosaic_page
    writes = []
    seen = []

    def raster(widgets, width, height):
        seen.append((widgets[0]["label"], width, height))
        # Use a different flat color on either side of the 24-pixel gap.
        return (b"\xf8\x00" * 480 + b"\xff\xff" * 24 + b"\x00\x1f" * 480) * 320

    def show(key, pixels):
        writes.append((key, pixels))
        if key == "right":
            raise OSError("USB disconnected")

    window.studio.show = show
    window.designer_page.widgets[0]["label"] = "Unsaved designer edit"
    window.show("mosaic")
    monkeypatch.setattr(render, "render_dashboard", raster)
    try:
        page.push.invoke()
        assert page.live_status.cget("text") == "STARTING"
        end = time.monotonic() + 5
        while page._live_update is None and time.monotonic() < end:
            window._poll_live()
            time.sleep(.01)
        assert seen == [("Unsaved designer edit", 984, 320)]
        assert [key for key, _ in writes] == ["left", "right"]
        assert len(writes[0][1]) == len(writes[1][1]) == 480 * 320 * 2
        assert page.live_status.cget("text") == "LIVE · 1"
        assert {"LIVE", "FAILED", "USB disconnected"} <= set(_texts(window.tiles))
        page.stop.invoke()
        assert page.live_status.cget("text") == "STOPPED"
    finally:
        window._close_engine()
