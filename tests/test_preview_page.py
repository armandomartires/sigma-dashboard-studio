"""The preview page follows the physical-display mockup."""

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
            self.identified = None
            self.saved_light = None
            self.saved_orient = None

        def show(self, page: str) -> None:
            self.shown = page

        def _push_preview(self) -> None:
            self.pushed = True

        def _identify(self, name: str) -> None:
            self.identified = name

        def _save_backlight(self, name, widget) -> None:
            self.saved_light = (name, int(widget.get()))

        def _save_orientation(self, name, value) -> None:
            self.saved_orient = (name, value)

        def _button(self, parent, text, command, small: bool = False, danger: bool = False):
            return StudioWindow._button(self, parent, text, command, small, danger)

    return Host()


def test_preview_page_simulates_the_selected_panel(tk_root) -> None:
    root = tk_root
    import tkinter as tk

    from ax206_dashboard.preview_page import PreviewPage

    for child in list(root.winfo_children()):
        child.destroy()
    host = _host(root)
    frame = tk.Frame(root)
    page = PreviewPage(frame, host)
    blob = "\n".join(_texts(frame))
    assert "SIMULATION" in blob
    assert "PHYSICAL PREVIEW" in blob
    assert "LINK TELEMETRY" in blob
    assert "REFRESH PLAN" in blob
    assert "DESIGNER DATA" in blob
    assert "PUSH TO DISPLAY" in blob
    assert host.preview_name is not None
    assert host.preview_menu is not None
    assert host.preview_lcd is not None
    page.fill({"displays": [{"name": "Right", "present": True, "backlight": 40, "orientation": 90, "color": "ff0000"}]})
    assert int(page.backlight.get()) == 40
    assert page.orientation.get() == "90°"
    assert host.saved_orient is None
    page.edit.invoke()
    assert host.shown == "designer"
    page.push.invoke()
    assert host.pushed is True
    page.live_check.invoke()
    assert page.canvas.find_withtag("art")
    page.live_check.invoke()
    assert page.canvas.find_withtag("art")


def test_preview_shows_the_edited_design_at_device_colour_depth(tk_root) -> None:
    import tkinter as tk
    from types import SimpleNamespace

    from PIL import Image, ImageTk

    from ax206_dashboard.dashboard_art import default_widgets
    from ax206_dashboard.present import dashboard_frame
    from ax206_dashboard.preview_page import PreviewPage
    from ax206_dashboard.render import frame_image

    for child in list(tk_root.winfo_children()):
        child.destroy()
    host = _host(tk_root)
    widgets = [dict(default_widgets()[2], value="23.5", label="EDITED", accent="#ff0000")]
    host.designer_page = SimpleNamespace(widgets=widgets)
    page = PreviewPage(tk.Frame(tk_root), host)
    page.fill({"displays": [
        {"name": "Right", "present": True, "backlight": 75, "orientation": 0},
        {"name": "Left", "present": True, "backlight": 30, "orientation": 90},
    ]})
    expected = frame_image(dashboard_frame(widgets, backlight=75)).resize((600, 400), Image.Resampling.NEAREST)
    assert ImageTk.getimage(page._photo).convert("RGB").tobytes() == expected.tobytes()
    page._pick("Left")
    assert int(page.backlight.get()) == 30
    assert page.orientation.get() == "90°"
    expected = frame_image(dashboard_frame(widgets, backlight=30, orientation=90)).resize((600, 400), Image.Resampling.NEAREST)
    assert ImageTk.getimage(page._photo).convert("RGB").tobytes() == expected.tobytes()
