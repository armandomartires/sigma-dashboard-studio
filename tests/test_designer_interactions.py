"""User gestures stay usable with long names and live telemetry."""

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
import tkinter as tk

import pytest

from ax206_dashboard.designer_page import DesignerPage
from ax206_dashboard.plugins import bundled_plugins
from tests.test_designer_page import _host
from tests.test_workspace import make_window


def page_for(root):
    for child in list(root.winfo_children()):
        child.destroy()
    return DesignerPage(tk.Frame(root), _host(root))


def test_sidebar_button_expands_labels_without_changing_workspace(tk_root, tmp_path):
    window = make_window(tk_root, tmp_path)
    try:
        window.show('designer')
        page = window.designer_page
        original = page.widgets
        assert int(window._nav_panel.cget('width')) == 56
        assert all(not button.cget('text') for _, _, button in window._nav.values())
        window._menu_icon.invoke()
        assert int(window._nav_panel.cget('width')) == 188
        assert window._nav['designer'][2].cget('text') == 'DESIGNER'
        assert window._nav['mosaic'][2].cget('text') == 'MOSAIC'
        assert window._page == 'designer' and page.widgets is original
        window._nav['sources'][2].invoke()
        assert window._page == 'sources'
        window._menu_icon.invoke()
        assert int(window._nav_panel.cget('width')) == 56
        assert not window._nav['sources'][2].cget('text')
    finally:
        window._close_engine()


def test_long_catalog_name_wraps_and_reserves_add_button(tk_root, monkeypatch):
    page = page_for(tk_root)
    plugin = bundled_plugins()[0]
    name = 'VERY LONG NETWORK INTERFACE NAME WITH MANY WORDS IP ADDRESS'
    field = replace(plugin.fields[0], label=name)
    monkeypatch.setattr(page, '_plugins', lambda: (replace(plugin, fields=(field,)),))
    page._draw_plugins()
    button = page.add_buttons[field.id]
    row = button.master
    row.pack_forget()
    # Lay out just this real row in the hidden root; no desktop interaction.
    row.place(x=0, y=0, width=208, height=150)
    tk_root.update_idletasks()
    label = next(child for child in row.winfo_children() if isinstance(child, tk.Label) and child.cget('text') == name)
    assert button.winfo_width() == button.winfo_reqwidth()
    assert button.winfo_x() + button.winfo_width() <= 208
    assert label.winfo_x() + label.winfo_width() <= button.winfo_x()
    assert 1 < int(label.cget('wraplength')) < 208
    assert label.winfo_reqheight() > 20
    before = len(page.widgets)
    button.invoke()
    assert len(page.widgets) == before + 1


@pytest.mark.parametrize('portrait,zoom', [(False, 125), (True, 150)])
def test_catalog_drag_drops_one_widget_at_snapped_canvas_position(tk_root, monkeypatch, portrait, zoom):
    page = page_for(tk_root)
    page._portrait, page.zoom = portrait, zoom
    page._redraw()
    canvas = page.canvas
    monkeypatch.setattr(canvas, 'winfo_ismapped', lambda: True)
    monkeypatch.setattr(canvas, 'winfo_rootx', lambda: 300)
    monkeypatch.setattr(canvas, 'winfo_rooty', lambda: 200)
    monkeypatch.setattr(canvas, 'winfo_width', lambda: page._view[0])
    monkeypatch.setattr(canvas, 'winfo_height', lambda: page._view[1])
    handle = page.add_buttons['net-io'].master
    before = len(page.widgets)
    event = SimpleNamespace(widget=handle, x_root=20, y_root=30)
    page._start_catalog_drag(event, ('system-monitor', 'net', 'SPARKLINE', 'NET UP'))
    event.x_root = 300 + round(83 * page._view[0] / 480)
    event.y_root = 200 + round(51 * page._view[1] / 320)
    page._move_catalog_drag(event)
    assert canvas.find_withtag('catalog-drop')
    assert len(page.widgets) == before
    page._drop_catalog_drag(event)
    assert not canvas.find_withtag('catalog-drop') and page._catalog_drag is None
    assert len(page.widgets) == before + 1
    added = page.widgets[-1]
    assert (added['x'], added['y']) == (80, 48)
    assert added['secondary_source'] == 'NET UP'
    page.undo_button.invoke()
    assert len(page.widgets) == before
    page.redo_button.invoke()
    assert page.widgets[-1]['id'] == added['id']
    # Outside release and Escape never create a widget.
    for cancel in (False, True):
        page._start_catalog_drag(event, ('system-monitor', 'cpu-load', 'GAUGE', None))
        event.x_root, event.y_root = 0, 0
        page._move_catalog_drag(event)
        page._cancel_catalog_drag() if cancel else page._drop_catalog_drag(event)
        assert len(page.widgets) == before + 1
        assert handle.grab_current() is None


def test_undo_redo_preserves_fresh_samples_and_coalesces_move(tk_root):
    page = page_for(tk_root)
    page.add_buttons['net-io'].invoke()
    widget = page.widgets[-1]
    ident = widget['id']
    before = (widget['x'], widget['y'])
    page._drag = ('move', 0, 0, {ident: deepcopy(widget)})
    for x in (8, 16, 24):
        widget.update(x=x, y=40)
        page._redraw()
    assert len(page.history.undo) == 1
    page._release(SimpleNamespace(x=0, y=0))
    assert len(page.history.undo) == 2
    page.apply_sensor_values({'NET DOWN': '7', 'NET UP': '3'}, {'NET DOWN': (6, 7), 'NET UP': (2, 3)})
    page.undo_button.invoke()
    widget = page._selected_widget()
    assert widget['id'] == ident and (widget['x'], widget['y']) == before
    assert (widget['value'], widget['secondary_value']) == ('7', '3')
    assert widget['history'] == [6, 7] and widget['secondary_history'] == [2, 3]
    page._select(page.widgets[0]['id'])
    page.grid.set(False)
    page._redraw()
    assert len(page.history.redo) == 1
    page.redo_button.invoke()
    assert page._selected_widget()['x'] == 24
    page.undo()
    page._remove(ident)
    assert not page.history.redo
    page.undo()
    assert any(item['id'] == ident for item in page.widgets)


def test_history_shortcuts_guard_text_focus_and_preview(tk_root, monkeypatch):
    page = page_for(tk_root)
    page.add_buttons['cpu-load'].invoke()
    before = len(page.widgets)
    entry = tk.Entry(tk_root)
    monkeypatch.setattr(page.canvas, 'focus_get', lambda: entry)
    assert page._history_shortcut(None) is None
    assert len(page.widgets) == before
    monkeypatch.setattr(page.canvas, 'focus_get', lambda: page.canvas)
    assert page._history_shortcut(None) == 'break'
    assert len(page.widgets) == before - 1
    page.shell.workspace_mode = 'preview'
    assert page._history_shortcut(None, True) is None
    page.redo()
    assert len(page.widgets) == before - 1
    page.shell.workspace_mode = 'edit'
    page.redo()
    assert len(page.widgets) == before


def test_view_toggle_text_and_colors_follow_variable_and_palette(tk_root):
    page = page_for(tk_root)
    for name, button in page.view_toggles.items():
        assert button.cget('text').endswith(' · ON')
        assert button.cget('fg') == page.p.cyan
        getattr(page, name).set(False)
        assert button.cget('text').endswith(' · OFF')
        assert button.cget('fg') == page.p.text3
    assert not page.history.undo


def test_history_restores_group_style_and_pending_inspector_edits(tk_root, monkeypatch):
    page = page_for(tk_root)
    page._choose({page.widgets[0]['id'], page.widgets[1]['id']})
    page._redraw()
    original = deepcopy(page.widgets)
    page._group()
    group = page.widgets[0]['group']
    assert page.widgets[1]['group'] == group
    page._set_accent('#ffc857')
    page.undo()
    assert page._selected_widget()['accent'] == next(item['accent'] for item in original if item['id'] == page.selected)
    page.undo()
    assert page.widgets == original
    assert page.selection == {original[0]['id'], original[1]['id']}
    page.redo()
    assert page.widgets[0]['group'] == group
    label = page._selected_widget()['label']
    page.label_entry.delete(0, 'end')
    page.label_entry.insert(0, 'PENDING LABEL')
    monkeypatch.setattr(page.canvas, 'focus_get', lambda: page.label_entry)
    page.undo()
    assert page._selected_widget()['label'] == label
    page.redo()
    assert page._selected_widget()['label'] == 'PENDING LABEL'


def test_history_limit_discards_old_edits_and_reset_clears_redo():
    from ax206_dashboard.editor_history import EditorHistory
    history = EditorHistory(limit=2)
    for x in range(4):
        history.remember([{'id': 'w', 'x': x}], {'w'}, 'w')
    assert len(history.undo) == 2
    assert history.step()[0][0]['x'] == 2
    assert history.step()[0][0]['x'] == 1
    assert history.step() is None
    history.reset()
    assert not history.undo and not history.redo and history.current is None
