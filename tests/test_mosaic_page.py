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

        def _push_mosaic(self) -> None:
            self.pushed = True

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
    assert host.pushed is True
    page.radios["1x2"].invoke()
    assert "480 × 640" in page.merged.cget("text")
