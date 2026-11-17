"""Designer output contains widgets, current readings, and correct USB pixels."""

from dataclasses import replace

import pytest

from ax206_dashboard.catalog import DisplayDesk, DisplayStore
from ax206_dashboard.dashboard_art import default_widgets
from ax206_dashboard.packets import rgb565_be
from ax206_dashboard.present import dashboard_frame, rotate_clockwise, scale_brightness
from ax206_dashboard.render import frame_image, render_dashboard
from ax206_dashboard.settings import AppSettings
from ax206_dashboard.studio import Studio
from tests.test_displays import _scan


def test_empty_canvas_is_dark_rgb565_in_device_order() -> None:
    pixels = render_dashboard([])
    assert pixels == rgb565_be(7, 8, 10) * (480 * 320)
    image = frame_image(pixels)
    assert image.size == (480, 320)
    assert image.getpixel((0, 0)) == (0, 8, 8)
    # Primary colours catch swapped bytes and swapped channels.
    image = frame_image(b"\xf8\x00\x07\xe0\x00\x1f", 3, 1)
    assert [image.getpixel((x, 0)) for x in range(3)] == [(255, 0, 0), (0, 255, 0), (0, 0, 255)]


@pytest.mark.parametrize("kind", ["GAUGE", "READOUT", "CLOCK", "SPARKLINE", "METER", "TEXT"])
def test_each_widget_draws_and_uses_current_values_and_accent(kind) -> None:
    widget = next(item for item in default_widgets() if item["kind"] == kind)
    original = render_dashboard([widget])
    assert original != render_dashboard([])
    widget["value"] = "82"
    widget["label"] = "EDITED"
    widget["accent"] = "#ff0000"
    changed = render_dashboard([widget])
    assert changed != original
    rgb = frame_image(changed).tobytes()
    assert any(rgb[i] > 200 and rgb[i + 1] < 40 and rgb[i + 2] < 40 for i in range(0, len(rgb), 3))
    widget["x"] += 48
    assert render_dashboard([widget]) != changed


def test_widgets_clip_at_canvas_edges_and_unavailable_readings_draw() -> None:
    widget = dict(default_widgets()[0], x=-90, y=-50, value="—")
    pixels = render_dashboard([widget])
    assert len(pixels) == 480 * 320 * 2
    assert pixels != render_dashboard([])
    widget["x"] = 1000
    assert render_dashboard([widget]) == render_dashboard([])


def test_sparkline_renders_actual_samples_and_does_not_invent_history():
    widget = dict(default_widgets()[4], history=[0, 90, 10, 50])
    first = render_dashboard([widget])
    widget['history'] = [90, 0, 80, 50]
    assert render_dashboard([widget]) != first
    widget['history'] = []
    assert render_dashboard([widget]) != first


def test_interface_text_widgets_render_multiline_ip_addresses():
    from PIL import ImageChops
    widget = dict(default_widgets()[-1], x=0, y=0, w=320, h=104, label='LAN IP',
                  source='/NET/INTERFACE/fixture/IP', value='192.0.2.10\n2001:db8::1')
    image = frame_image(render_dashboard([widget]))
    box = ImageChops.difference(image, frame_image(render_dashboard([]))).getbbox()
    assert box is not None
    assert 0 <= box[0] < box[2] <= 320 and 0 <= box[1] < box[3] <= 104
    first = render_dashboard([widget])
    widget['value'] = '192.0.2.20\n2001:db8::2'
    assert render_dashboard([widget]) != first


def test_dashboard_applies_brightness_and_orientation_once() -> None:
    widgets = [default_widgets()[2]]
    pixels = render_dashboard(widgets)
    assert dashboard_frame(widgets) == pixels
    assert dashboard_frame(widgets, backlight=0) == bytes(len(pixels))
    assert dashboard_frame(widgets, backlight=40) == scale_brightness(pixels, 40)
    assert dashboard_frame(widgets, orientation=180) == b"".join(pixels[i:i + 2] for i in range(len(pixels) - 2, -1, -2))
    portrait = render_dashboard(widgets, 320, 480)
    assert dashboard_frame(widgets, orientation=90) == rotate_clockwise(portrait, 320, 480)
    other = rotate_clockwise(rotate_clockwise(rotate_clockwise(portrait, 320, 480), 480, 320), 320, 480)
    assert dashboard_frame(widgets, orientation=270) == other


def test_push_sends_designer_pixels_to_one_panel_without_color_fill(tmp_path) -> None:
    # Only the right panel is attached; the left panel must not be needed.
    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), lambda: _scan()[1:])
    desk.rescan()
    assert desk.add("port:2:8.4", "Right") is None
    shown = []
    studio = Studio(desk, AppSettings(None), show=lambda key, pixels: shown.append((key, pixels)))
    studio.paint = lambda *_args: pytest.fail("Push must render the design")
    assert studio.set_backlight("Right", 65) is None
    assert studio.set_orientation("Right", 90) is None
    # A prior identity plate or white fill must not replace the widgets.
    item = desk.store.displays[0]
    desk.store.displays[0] = replace(item, plate=True, color=(255, 255, 255))
    widgets = [dict(default_widgets()[2], value="42.1", label="ROOM TEMP")]
    assert studio.push_dashboard("Right", widgets) is None
    assert shown == [("port:2:8.4", dashboard_frame(widgets, backlight=65, orientation=90))]
    assert len(shown[0][1]) == 307200
    assert studio.push_dashboard("missing", widgets) == "That display is not saved."
    desk.attached = []
    assert studio.push_dashboard("Right", widgets) == "Right is not attached."
    assert len(shown) == 1


def test_push_reports_driver_failure(tmp_path) -> None:
    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), _scan)
    desk.rescan()
    desk.add("port:2:8.4", "Right")

    def fail(*_args):
        raise RuntimeError("USB disconnected")

    studio = Studio(desk, AppSettings(None), show=fail)
    assert studio.push_dashboard("Right", []) == "USB disconnected"


def test_push_buttons_capture_a_snapshot_before_the_background_worker() -> None:
    from types import SimpleNamespace

    from ax206_dashboard.shell import StudioWindow

    pending, sent = [], []
    host = SimpleNamespace(
        target_name=SimpleNamespace(get=lambda: "Right"),
        preview_name=SimpleNamespace(get=lambda: "Left"),
        designer_page=SimpleNamespace(widgets=default_widgets()),
        studio=SimpleNamespace(push_dashboard=lambda name, widgets: sent.append((name, widgets))),
        _run_panel=pending.append,
        _mosaic_pending=set(),
        live_dashboards=SimpleNamespace(start=lambda name, widgets: sent.append((name, [dict(w) for w in widgets]))),
        status=SimpleNamespace(configure=lambda **_kwargs: None),
        _named=lambda name: {"name": name, "color": "ffffff"},
        _paint_target=lambda _color: pytest.fail("Designer Push used the solid-colour placeholder"),
    )
    host._push_design = lambda name: StudioWindow._push_design(host, name)
    StudioWindow._push_target(host)
    StudioWindow._push_preview(host)
    before = [dict(widget) for widget in host.designer_page.widgets]
    host.designer_page.widgets[0]["value"] = "99"
    host.designer_page.widgets.clear()
    for action in pending:
        action()
    assert sent == [("Right", before), ("Left", before)]
