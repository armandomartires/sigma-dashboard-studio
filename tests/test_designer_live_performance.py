"""Live readings preserve the editor controls and never rasterize on Tk."""

import tkinter as tk
from types import SimpleNamespace

from PIL import Image

from ax206_dashboard.dashboard_art import default_widgets
from ax206_dashboard.designer_page import DesignerPage
from tests.test_designer_page import _host


def test_many_widget_sensor_updates_preserve_layers_drafts_and_overlays(tk_root, monkeypatch):
    from ax206_dashboard import designer_page
    for child in list(tk_root.winfo_children()):
        child.destroy()
    host = _host(tk_root)
    page = DesignerPage(tk.Frame(tk_root), host)
    requests = []
    host.frame_renderer = SimpleNamespace(request=lambda *args, **kwargs: requests.append((args, kwargs)))
    base = default_widgets()
    page.widgets = [dict(base[index % len(base)], id=f'w{index+1}') for index in range(80)]
    page._redraw()
    before = tuple(page.layer_body.winfo_children())
    guides = page.canvas.find_withtag('center-guide')
    page.label_entry.delete(0, 'end')
    page.label_entry.insert(0, 'DRAFT LABEL')
    page.x_entry.delete(0, 'end')
    page.x_entry.insert(0, '123')
    def forbidden(*args, **kwargs):
        raise AssertionError('Raster work ran on the UI thread')
    monkeypatch.setattr(designer_page, 'render_dashboard', forbidden)
    for value in ('31', '32', '33'):
        page.apply_sensor_values({'CPU LOAD %': value}, {'CPU LOAD %': [1, 2, int(value)]})
    assert tuple(page.layer_body.winfo_children()) == before
    assert page.canvas.find_withtag('center-guide') == guides
    assert page.label_entry.get() == 'DRAFT LABEL' and page.x_entry.get() == '123'
    assert page.live_value.cget('text') == '33 %'
    page._select('w2')
    assert tuple(page.layer_body.winfo_children()) == before
    assert page._layer_rows['w2'][0].cget('bg') == page.p.raised
    host._page = 'settings'
    count = len(requests)
    page.apply_sensor_values({'CPU LOAD %': '34'}, {'CPU LOAD %': [1, 34]})
    assert len(requests) == count


def test_old_zoom_result_is_ignored_and_complete_frames_keep_one_canvas_item(tk_root):
    for child in list(tk_root.winfo_children()):
        child.destroy()
    host = _host(tk_root)
    page = DesignerPage(tk.Frame(tk_root), host)
    original = page._photo
    requests = []
    host.frame_renderer = SimpleNamespace(request=lambda *args, **kwargs: requests.append(kwargs))
    page._redraw()
    old = requests[-1]
    page.zoom = 200
    page._redraw()
    current = requests[-1]
    old['callback'](Image.new('RGB', (480, 320), 'red'))
    assert page._photo is original
    item = page._raster_item
    current['callback'](Image.new('RGB', (480, 320), 'blue'))
    assert page._raster_item == item
    assert len(page.canvas.find_withtag('raster')) == 1
    assert page._photo.width() == 960
