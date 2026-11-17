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
    from ax206_dashboard.shell import StudioWindow

    class Host:
        def __init__(self) -> None:
            self.root = root
            self.p = palette_for("dark")
            self.shown = None
            self.pushed = False

        def show(self, page: str) -> None:
            self.shown = page

        def _push_mosaic(self, names):
            self.pushed = names
            return names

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
    blob = "\n".join(_texts(frame))
    assert "ARRANGEMENT" in blob
    assert "MOSAIC CANVAS" in blob
    assert "SLICES" in blob
    assert "SAVE MOSAIC" in blob
    assert "EXAMPLE DATA" in blob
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
    assert host.pushed == ("Right", "Left")
    page.radios["1x2"].invoke()
    assert "480 × 664" in page.merged.cget("text")
    assert "X 0-479 · Y 344-663" in _texts(host.tiles)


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
    page.gap_scale.set(12)
    page._save()
    assert host.acted is None
    assert host.studio.selected == {"Right"}

    host.studio.settings = AppSettings(settings_path)
    page._cancel()
    page.fill(host.studio.snapshot())
    page.saved_menu.invoke(0)
    assert page.layout.get() == "2x2"
    assert [slot.get() for slot in page.slots] == ["", "Left", "", "Right"]
    assert page.compensate.get() and page.gap_scale.get() == 12
    assert "972 × 652" in page.merged.cget("text")
    assert "X 492-971 · Y 332-651" in _texts(host.tiles)

    # Refreshing a draft preserves both holes and an unavailable saved assignment.
    snapshot = host.studio.snapshot()
    snapshot["displays"] = [item for item in snapshot["displays"] if item["name"] == "Left"]
    page.fill(snapshot)
    assert [slot.get() for slot in page.slots] == ["", "Left", "", "Right"]
    assert "OFFLINE" in _texts(host.tiles)
