"""Studio bars keep native scrolling while using app palette elements."""

import tkinter as tk
from tkinter import ttk

import pytest

from ax206_dashboard.scrollbar import StudioScrollbar
from ax206_dashboard.theme import palette_for


@pytest.mark.parametrize('orientation', ['vertical', 'horizontal'])
def test_scrollbar_preserves_scrolling_and_palette_states(tk_root, orientation):
    for child in list(tk_root.winfo_children()):
        child.destroy()
    style = ttk.Style(tk_root)
    original_theme = style.theme_use()
    canvas = tk.Canvas(tk_root, scrollregion=(0, 0, 1000, 1000), xscrollincrement=10, yscrollincrement=10)
    view = canvas.yview if orientation == 'vertical' else canvas.xview
    bar = StudioScrollbar(tk_root, palette_for('dark'), orient=orientation, command=view)
    canvas.configure(**{('yscrollcommand' if orientation == 'vertical' else 'xscrollcommand'): bar.set})
    for theme in ('dark', 'light', 'contrast'):
        p = palette_for(theme)
        bar.set_palette(p)
        name = bar.cget('style')
        assert style.lookup(name, 'troughcolor') == p.void
        assert style.lookup(name, 'background') == p.line_strong
        assert style.lookup(name, 'background', ('pressed',)) == p.cyan
        assert style.lookup(name, 'background', ('disabled',)) == p.line
        assert style.lookup(name, 'bordercolor', ('focus',)) == p.cyan
    assert style.theme_use() == original_theme
    before = view()[0]
    bar._send('scroll', 1, 'units')
    tk_root.update_idletasks()
    assert view()[0] > before
    assert bar.get() == view()
    bar._send('moveto', 0.5)
    assert view()[0] >= 0.49
    position = view()
    bar.state(['disabled'])
    bar._send('scroll', -1, 'pages')
    assert view() == position
    assert int(bar.cget('takefocus')) == 1


def test_existing_studio_bars_follow_live_theme_changes(tk_root, tmp_path):
    from tests.test_workspace import make_window
    window = make_window(tk_root, tmp_path)
    def descendants(widget):
        for child in widget.winfo_children():
            yield child
            yield from descendants(child)
    try:
        bars = [widget for widget in descendants(tk_root) if isinstance(widget, StudioScrollbar)]
        assert len(bars) >= 5
        assert not any(widget.winfo_class() == 'Scrollbar' for widget in descendants(tk_root))
        window._apply_palette(palette_for('light'))
        bars = [widget for widget in descendants(tk_root) if isinstance(widget, StudioScrollbar)]
        assert all(bar.p.name == 'light' and '.light.' in bar.cget('style') for bar in bars)
        assert window.designer_page.p.name == 'light'
        window._apply_palette(palette_for('contrast'))
        bars = [widget for widget in descendants(tk_root) if isinstance(widget, StudioScrollbar)]
        assert all(bar.p.name == 'contrast' for bar in bars)
    finally:
        window._close_engine()
