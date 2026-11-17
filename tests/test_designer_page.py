"""The designer page follows the single-display mockup."""

import tkinter as tk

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
    from ax206_dashboard.shell import StudioWindow

    class Host:
        def __init__(self) -> None:
            self.root = root
            self.p = palette_for("dark")
            self.shown = None
            self.pushed = False

        def show(self, page: str) -> None:
            self.shown = page

        def _push_target(self) -> None:
            self.pushed = True

        def _button(self, parent, text, command, small: bool = False, danger: bool = False):
            return StudioWindow._button(self, parent, text, command, small, danger)

    return Host()


def test_designer_page_edits_an_example_board(tk_root) -> None:
    from ax206_dashboard.designer_page import DesignerPage

    for child in list(tk_root.winfo_children()):
        child.destroy()
    host = _host(tk_root)
    frame = tk.Frame(tk_root)
    page = DesignerPage(frame, host)
    blob = "\n".join(_texts(frame))
    assert "WIDGETS" in blob
    assert "CANVAS" in blob
    assert "INSPECTOR" in blob
    assert "EXAMPLE DATA" in blob
    assert "PUSH TO DISPLAY" in blob
    assert host.target_name.get() == ""
    assert host.target_menu is not None
    assert host.designer_lcd is not None
    assert host.link.cget("text") == "NO TARGET"
    host.target_name.set("Right")
    page.fill({"displays": [{"name": "Right", "site": "Desk left", "present": True, "backlight": 80, "orientation": 0}]})
    assert host.link.cget("text") == "CONNECTED"
    before = len(page.widgets)
    assert "SYSTEM MONITOR" in blob
    assert "BUNDLED" in blob
    page.add_buttons["cpu-load"].invoke()
    assert len(page.widgets) == before + 1
    assert page.widgets[-1]["plugin"] == "system-monitor"
    added = page.selected
    page.remove_buttons[added].invoke()
    assert added not in {item["id"] for item in page.widgets}
    page.add_buttons["fan"].invoke()
    assert "<Key-Delete>" in page.canvas.bind()
    page._on_delete()
    assert all(item["label"] != "FAN 1" for item in page.widgets)
    page.preview_button.invoke()
    assert host.shown == "preview"
    page.push_button.invoke()
    assert host.pushed is True


def test_designer_raster_matches_output_before_panel_rotation(tk_root) -> None:
    from PIL import Image, ImageTk

    from ax206_dashboard.designer_page import DesignerPage
    from ax206_dashboard.present import scale_brightness
    from ax206_dashboard.render import frame_image, render_dashboard

    for child in list(tk_root.winfo_children()):
        child.destroy()
    host = _host(tk_root)
    page = DesignerPage(tk.Frame(tk_root), host)
    page.widgets = [dict(page.widgets[2], value="24.8", label="ROOM", accent="#ffc857")]
    page.selected = page.widgets[0]["id"]
    host.target_name.set("Right")
    page.sync({"present": True, "backlight": 50, "orientation": 90})
    expected = frame_image(scale_brightness(render_dashboard(page.widgets, 320, 480), 50), 320, 480)
    expected = expected.resize((400, 600), Image.Resampling.NEAREST)
    assert ImageTk.getimage(page._photo).convert("RGB").tobytes() == expected.tobytes()
    assert "320×480" in page.header_name.cget("text")
    assert page.canvas.find_withtag("handle")
    page.grid.set(False)
    page.selected = None
    page._redraw()
    # Editor grid and handles are overlays; neither affects the exported frame.
    assert ImageTk.getimage(page._photo).convert("RGB").tobytes() == expected.tobytes()


def test_designer_rejects_nonpositive_widget_sizes(tk_root) -> None:
    from ax206_dashboard.designer_page import DesignerPage

    for child in list(tk_root.winfo_children()):
        child.destroy()
    page = DesignerPage(tk.Frame(tk_root), _host(tk_root))
    before = page.widgets[0]["w"]
    page.w_entry.delete(0, "end")
    page.w_entry.insert(0, "0")
    page._commit(page.w_entry, "w", True)
    assert page.widgets[0]["w"] == before
    assert page.w_entry.get() == str(before)


def test_designer_can_show_a_metric_as_live_graph(tk_root):
    from ax206_dashboard.designer_page import DesignerPage
    for child in list(tk_root.winfo_children()):
        child.destroy()
    page = DesignerPage(tk.Frame(tk_root), _host(tk_root))
    page._set_kind('SPARKLINE')
    page.apply_sensor_values({'CPU LOAD %': '53'}, {'CPU LOAD %': (10, 20, 53)})
    assert page.widgets[0]['kind'] == 'SPARKLINE'
    assert page.widgets[0]['value'] == '53'
    assert page.widgets[0]['history'] == [10, 20, 53]
    page.widgets[0].update(source='RAM USED GiB', unit='GiB')
    page.apply_sensor_values({'RAM USED GiB': '16'}, {'RAM USED GiB': (8, 16)},
                             {'RAM TOTAL GiB': 63.91})
    assert page.widgets[0]['history_max'] == 63.91
    page.apply_sensor_values({'RAM USED GiB': '16'}, {'RAM USED GiB': (8, 16)}, {})
    assert 'history_max' not in page.widgets[0]


def test_center_guides_scale_with_canvas_and_never_change_device_art(tk_root):
    from PIL import ImageTk
    from ax206_dashboard.designer_page import DesignerPage
    from ax206_dashboard.canvas_library import canvas_document
    for child in list(tk_root.winfo_children()):
        child.destroy()
    page = DesignerPage(tk.Frame(tk_root), _host(tk_root))
    for portrait, zoom in ((False, 100), (False, 200), (True, 125)):
        page._portrait = portrait
        page.zoom = zoom
        page.grid.set(False)
        page.guides.set(True)
        page._redraw()
        width, height = page._view
        guides = page.canvas.find_withtag('center-guide')
        assert len(guides) == 1
        assert page.canvas.coords(guides[0]) == [0, 0]
        overlay = ImageTk.getimage(page._guides_photo)
        assert overlay.size == (width, height)
        # Every pixel along both lines is solid cyan at half opacity,
        # including their intersection; all other pixels are transparent.
        assert all(overlay.getpixel((width // 2, y)) == (127, 231, 255, 128) for y in range(height))
        assert all(overlay.getpixel((x, height // 2)) == (127, 231, 255, 128) for x in range(width))
        assert overlay.getpixel((0, 0))[3] == 0
        pixels = ImageTk.getimage(page._photo).tobytes()
        page.guides.set(False)
        page._redraw()
        assert not page.canvas.find_withtag('center-guide')
        assert ImageTk.getimage(page._photo).tobytes() == pixels
    assert page.canvas_document()['guides'] is False
    assert page.session_canvas_ref()['guides'] is False
    legacy = page.canvas_document()
    legacy.pop('guides')
    assert canvas_document(legacy)['guides'] is True


def test_view_buttons_toggle_independently_in_one_horizontal_row(tk_root):
    from ax206_dashboard.designer_page import DesignerPage
    for child in list(tk_root.winfo_children()):
        child.destroy()
    page = DesignerPage(tk.Frame(tk_root), _host(tk_root))
    for name, button in page.view_toggles.items():
        assert isinstance(button, tk.Checkbutton)
        assert not int(button.cget('indicatoron'))
        assert button.master is page.edit_tools
        assert button.pack_info()['side'] == 'left'
        button.invoke()
        assert not getattr(page, name).get()
        assert all(getattr(page, other).get() for other in page.view_toggles if other != name)
        if name == 'guides':
            assert not page.canvas.find_withtag('center-guide')
        button.invoke()
        assert getattr(page, name).get()
    page.restore_canvas_ref({'name': 'Restored', 'grid': False, 'snap': False, 'guides': False})
    for name, button in page.view_toggles.items():
        assert not getattr(page, name).get()
        button.invoke()
        assert getattr(page, name).get()


def test_combined_network_picker_uses_both_live_sources(tk_root):
    from ax206_dashboard.designer_page import DesignerPage
    for child in list(tk_root.winfo_children()):
        child.destroy()
    page = DesignerPage(tk.Frame(tk_root), _host(tk_root))
    page.add_buttons['net-io'].invoke()
    widget = page.widgets[-1]
    assert widget['label'] == 'NET IN / OUT'
    assert widget['source'] == 'NET DOWN' and widget['secondary_source'] == 'NET UP'
    assert widget['kind'] == 'SPARKLINE'
    page.apply_sensor_values({'NET DOWN': '2.0', 'NET UP': '0.5'},
                             {'NET DOWN': (1, 2), 'NET UP': (0.1, 0.5)})
    assert widget['value'] == '2.0' and widget['secondary_value'] == '0.5'
    assert widget['history'] == [1, 2] and widget['secondary_history'] == [0.1, 0.5]
    assert 'OUT 0.5' in page.live_value.cget('text')
    saved = page.canvas_document()['widgets'][-1]
    assert saved['secondary_source'] == 'NET UP'
    assert 'secondary_history' not in saved
    page.apply_sensor_values({'NET DOWN': '2.0', 'NET UP': '—'}, {'NET DOWN': (1, 2), 'NET UP': ()})
    assert widget['secondary_value'] == '—' and widget['secondary_history'] == []
