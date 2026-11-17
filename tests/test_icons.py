"""Side-rail glyphs match the studio mockup."""

from ax206_dashboard.icons import render_icon
from ax206_dashboard.shell import NAV_ICONS


def test_nav_icons_match_the_mockup_rail() -> None:
    assert NAV_ICONS == {
        "displays": "monitor",
        "designer": "edit-pencil",
        "mosaic": "view-grid",
        "sources": "database",
        "settings": "settings",
    }
    for name in NAV_ICONS.values():
        image = render_icon(name, "#e8ecef", 24)
        assert image.size == (24, 24)
        assert image.getextrema()[-1][1] > 0
