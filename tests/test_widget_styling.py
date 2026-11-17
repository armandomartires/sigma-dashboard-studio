"""Presentation edits survive live feeds, history and real persistence paths."""

from copy import deepcopy
import tkinter as tk

import pytest

from ax206_dashboard.canvas_library import CanvasLibrary
from ax206_dashboard.dashboard_art import default_widgets, paint_single
from ax206_dashboard.designer_page import DesignerPage
from ax206_dashboard.render import frame_image, render_dashboard
from ax206_dashboard.session import SessionStore, clean_widgets
from ax206_dashboard.widget_style import WidgetDefaults, clean_style
from tests.test_designer_page import _host


def style(**elements):
    return {'version': 1, 'padding': dict(top=8, right=10, bottom=8, left=10), 'elements': elements}


def page_for(root, tmp_path):
    for child in list(root.winfo_children()):
        child.destroy()
    page = DesignerPage(tk.Frame(root), _host(root))
    page.canvas_library = lambda: CanvasLibrary(tmp_path)
    page.default_controls._loaded = None
    return page


def enter(entry, text):
    entry.delete(0, 'end')
    entry.insert(0, str(text))


def test_styles_roundtrip_canvas_session_and_active_panel(tmp_path):
    widget = dict(default_widgets()[2], style=style(label={'visible': False}, value={'font': {'mode': 'px', 'size': 24}},
                                                  unit={'font': {'mode': 'percent', 'size': 15}}),
                  history=[1, 2], weather_live_location='Paris')
    library = CanvasLibrary(tmp_path)
    document = dict(format='ax206-canvas', version=1, name='Styled', size=[480, 320], widgets=[widget])
    saved = library.read(library.save(document))
    restored = saved['widgets'][0]
    assert restored['style'] == widget['style']
    assert 'history' not in restored and 'weather_live_location' not in restored
    assert restored['style'] is not widget['style']
    store = SessionStore(tmp_path)
    store.save(dict(version=1, widgets=[widget], active={'left': [widget]}, zoom=100))
    session = store.load()
    assert session['widgets'][0] == session['active']['left'][0] == restored


@pytest.mark.parametrize('bad', [None, {}, {'version': True}, {'version': 2},
    {'version': 1, 'padding': dict(top=-1, right=0, bottom=0, left=0)},
    {'version': 1, 'padding': dict(top=1, left=1)},
    {'version': 1, 'elements': {'value': {'font': {'mode': 'px', 'size': True}}}},
    {'version': 1, 'elements': {'value': {'font': {'mode': 'px', 'size': 0}}}},
    {'version': 1, 'elements': {'value': {'font': {'mode': 'percent', 'size': 257}}}},
    {'version': 1, 'elements': {'label': {'visible': 'false'}}},
    {'version': 1, 'elements': {'a.b': {}}}])
def test_invalid_saved_styles_are_rejected(bad):
    with pytest.raises(ValueError):
        clean_widgets([dict(default_widgets()[0], style=bad)])


def test_element_styles_can_address_future_compound_parts():
    raw = {'version': 1, 'elements': {'cpu-temperature': {'font': {'mode': 'px', 'size': 18}}}}
    assert clean_style(raw) == raw


@pytest.mark.parametrize('kind', ['READOUT', 'GAUGE', 'METER', 'SPARKLINE', 'CLOCK', 'TEXT'])
def test_each_type_hides_label_and_keeps_other_content(tk_root, kind):
    canvas = tk.Canvas(tk_root)
    widget = dict(default_widgets()[2], kind=kind, x=0, y=0, w=300, h=180,
                  value='42', label='PRIVATE LABEL', history=[0, 50, 100],
                  style=style(label={'visible': True}, value={'font': {'mode': 'px', 'size': 22}}))
    paint_single(canvas, 0, 0, 480, 320, [widget])
    assert canvas.find_withtag('widget-label')
    before = canvas.coords(canvas.find_withtag('widget-value')[0])
    widget['style']['elements']['label']['visible'] = False
    paint_single(canvas, 0, 0, 480, 320, [widget])
    assert not canvas.find_withtag('widget-label')
    assert canvas.find_withtag('widget-value')
    after = canvas.coords(canvas.find_withtag('widget-value')[0])
    if kind != 'GAUGE':
        assert after[1] <= before[1]  # Hidden title reclaims its vertical space.
    for item in canvas.find_all():
        if canvas.type(item) == 'text':
            assert 'PRIVATE LABEL' not in canvas.itemcget(item, 'text')
    canvas.destroy()


def test_independent_fonts_padding_scaling_and_unit(tk_root):
    import tkinter.font as tkfont
    canvas = tk.Canvas(tk_root)
    widget = dict(default_widgets()[2], x=0, y=0, w=300, h=180, label='LOAD', value='42', unit='%',
                  style=style(label={'font': {'mode': 'px', 'size': 12}},
                              value={'font': {'mode': 'percent', 'size': 20}},
                              unit={'font': {'mode': 'px', 'size': 9}}))
    def size(ident):
        item = canvas.find_withtag('widget-' + ident)[0]
        return abs(tkfont.Font(root=canvas, font=canvas.itemcget(item, 'font')).actual('size'))
    paint_single(canvas, 0, 0, 480, 320, [widget])
    assert (size('label'), size('value'), size('unit')) == (12, 33, 9)
    assert canvas.coords(canvas.find_withtag('widget-label')[0]) == [10, 8]
    widget['h'] = 240
    paint_single(canvas, 0, 0, 480, 320, [widget])
    assert size('label') == 12 and size('value') == 45 and size('unit') == 9
    paint_single(canvas, 0, 0, 240, 160, [widget])
    assert size('label') == 6 and size('value') == 22
    canvas.destroy()


def test_empty_style_is_pixel_identical_to_legacy():
    widgets = default_widgets()
    original = render_dashboard(widgets)
    for widget in widgets:
        widget['style'] = {'version': 1, 'elements': {'label': {}}}
    assert render_dashboard(widgets) == original


def test_styled_network_graph_retains_identity_filters_and_shared_scale(tk_root):
    canvas = tk.Canvas(tk_root)
    widget = dict(default_widgets()[4], x=0, y=0, w=320, h=180, label='LAN IN / OUT',
                  source='/NET/INTERFACE/test/IN', network_name='LAN', network_address='192.0.2.10',
                  secondary_source='/NET/INTERFACE/test/OUT', secondary_value='5',
                  history=[0, 10, 5], secondary_history=[5, 5, 0], style=style())
    paint_single(canvas, 0, 0, 480, 320, [widget])
    assert canvas.find_withtag('widget-interface_name') and canvas.find_withtag('widget-ip_address')
    assert canvas.find_withtag('widget-secondary_value') and canvas.find_withtag('widget-secondary_unit')
    before = canvas.coords(canvas.find_withtag('spark-reference')[0])[1]
    incoming, outgoing = [canvas.coords(line) for line in canvas.find_withtag('spark-series')]
    assert incoming[-1] == outgoing[1]
    widget.update(show_interface_name=False, show_ip_address=False)
    paint_single(canvas, 0, 0, 480, 320, [widget])
    assert not canvas.find_withtag('widget-interface_name') and not canvas.find_withtag('widget-ip_address')
    assert canvas.itemcget(canvas.find_withtag('widget-label')[0], 'text') == 'NET IN / OUT'
    assert canvas.coords(canvas.find_withtag('spark-reference')[0])[1] > before
    widget.update(source='CPU LOAD %', secondary_source=None, network_name='', network_address='')
    paint_single(canvas, 0, 0, 480, 320, [widget])
    assert not canvas.find_withtag('widget-ip_address')
    canvas.destroy()


@pytest.mark.parametrize('kind', ['READOUT', 'GAUGE', 'METER', 'SPARKLINE', 'CLOCK', 'TEXT'])
def test_styled_raster_stays_inside_frame(kind):
    widget = dict(default_widgets()[2], kind=kind, x=50, y=40, w=220, h=120,
                  label='A very long label ' * 10, value='192.0.2.10\n2001:db8::1', history=[10, 40],
                  style=style(label={'visible': True}, value={'font': {'mode': 'px', 'size': 200}}))
    image = frame_image(render_dashboard([widget]))
    background = image.getpixel((0, 0))
    # Supersampling can affect the immediately adjacent pixel at the frame edge.
    assert all(image.getpixel((x, y)) == background for x in (46, 273) for y in range(320))
    assert all(image.getpixel((x, y)) == background for y in (36, 163) for x in range(480))
    widget['style']['padding'] = dict.fromkeys(('top', 'right', 'bottom', 'left'), 4096)
    assert len(render_dashboard([widget])) == 480 * 320 * 2


def test_creation_defaults_are_copied_scoped_and_do_not_change_existing(tmp_path):
    store = WidgetDefaults(tmp_path / 'first')
    preset = dict(w=260, h=120, style=style(label={'visible': False}))
    existing = dict(default_widgets()[2])
    original = deepcopy(existing)
    store.save('READOUT', preset)
    first, second = deepcopy(existing), deepcopy(existing)
    store.apply(first)
    store.apply(second)
    first['style']['elements']['label']['visible'] = True
    assert second['style']['elements']['label']['visible'] is False
    assert existing == original
    assert WidgetDefaults(tmp_path / 'second').load() == {}
    store.save('GAUGE', dict(w=148, h=148))
    store.save('READOUT')
    assert set(store.load()) == {'GAUGE'}
    assert second['w'] == 260


def test_push_freezes_nested_styles_until_next_push():
    from ax206_dashboard.live import LiveDashboards
    widget = dict(default_widgets()[2], style=style(label={'visible': False}))
    live = LiveDashboards(lambda *_args: None)
    live.start('Left', [widget])
    widget['style']['elements']['label']['visible'] = True
    assert not live.targets['Left'].widgets[0]['style']['elements']['label']['visible']
    live.start('Left', [widget])
    widget['style']['elements']['label']['visible'] = False
    assert live.targets['Left'].widgets[0]['style']['elements']['label']['visible']
    live.close()


def test_inspector_style_edits_undo_and_live_ticks_preserve_pending_input(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    page._select('w3')
    controls = page.style_controls
    controls._padding('left')  # FocusOut without an edit preserves legacy art.
    controls._font('value')
    assert 'style' not in page._selected_widget()
    controls.label_row._activate()
    assert page._selected_widget()['style']['elements']['label']['visible'] is False
    page.undo()
    assert 'style' not in page._selected_widget()
    page.redo()
    assert not controls.show_label.get()
    enter(controls.padding['left'], 11)
    controls._padding('left')
    assert set(page._selected_widget()['style']['padding'].values()) == {11}
    controls.linked.set(False)
    enter(controls.padding['left'], 19)
    controls._padding('left')
    assert page._selected_widget()['style']['padding']['right'] == 11
    _row, mode, entry = controls.elements['value']
    mode.set('PX')
    controls._font_mode('value')
    enter(entry, 27)
    controls._font('value')
    assert page._selected_widget()['style']['elements']['value']['font']['size'] == 27
    enter(entry, 'unfinished')
    page.apply_sensor_values({'CPU TEMP °C': '64.5'})
    assert entry.get() == 'unfinished'
    assert page._selected_widget()['value'] == '64.5'
    enter(entry, -1)
    controls._font('value')
    assert entry.get() == '27'
    controls._reset()
    assert 'style' not in page._selected_widget()
    page.undo()
    assert page._selected_widget()['style']['elements']['value']['font']['size'] == 27
    assert page._selected_widget()['value'] == '64.5'


def test_inspector_defaults_apply_to_catalog_add_and_drag_size(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    page._select('w3')
    page.style_controls.label_row._activate()
    controls = page.default_controls
    enter(controls.entries['w'], 280)
    enter(controls.entries['h'], 104)
    controls.save()
    original = deepcopy(page._selected_widget())
    page._add_field('system-monitor', 'cpu-temp')
    added = page._selected_widget()
    assert (added['w'], added['h']) == (280, 104)
    assert added['style']['elements']['label']['visible'] is False
    assert next(widget for widget in page.widgets if widget['id'] == 'w3') == original
    _plugin, field = page._resolve('system-monitor', 'cpu-temp')
    assert page._field_size(field, 'READOUT', None) == (280, 104)
    assert 'Custom defaults' in controls.status.cget('text')
    controls.reset()
    assert page._field_size(field, 'READOUT', None) == (160, 72)
    assert added['w'] == 280
    page.canvas_library = lambda: CanvasLibrary(tmp_path / 'other-library')
    page.refresh_catalog()
    assert page._field_size(field, 'READOUT', None) == (160, 72)


def _assert_inspector_geometry(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    tk_root.winfo_children()[0].pack(fill='both', expand=True)
    previous_geometry = tk_root.geometry()
    try:
        tk_root.geometry('1360x900')
        tk_root.deiconify()
        page._select('w5')
        page._show_tab('style')
        tk_root.update()
        scroll_canvas = page.style_controls.frame.master.master.master
        assert isinstance(scroll_canvas, tk.Canvas)
        assert 200 <= scroll_canvas.winfo_width() <= 300
        assert scroll_canvas.yview()[1] < 1
        scroll_canvas.yview_moveto(1)
        tk_root.update()
        last = page.style_controls.frame.winfo_children()[-1]
        assert scroll_canvas.winfo_rooty() <= last.winfo_rooty()
        assert last.winfo_rooty() + last.winfo_height() <= scroll_canvas.winfo_rooty() + scroll_canvas.winfo_height() + 1
    finally:
        tk_root.withdraw()
        tk_root.geometry(previous_geometry)


def test_style_inspector_scrolls_to_last_control_without_widening_workspace(tmp_path):
    # Mapping the suite's shared root would also dispatch lingering shell timers
    # and bindings from earlier tests. Measure a fresh window in its own process.
    import subprocess
    import sys
    result = subprocess.run([sys.executable, '-c',
        'import sys, tkinter as tk; from pathlib import Path; '
        'from tests.test_widget_styling import _assert_inspector_geometry; '
        'root=tk.Tk(); _assert_inspector_geometry(root, Path(sys.argv[1])); root.destroy()',
        str(tmp_path)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
