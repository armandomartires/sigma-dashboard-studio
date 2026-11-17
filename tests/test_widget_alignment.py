"""Widget contents align inside padding; label docking reclaims real space."""

from copy import deepcopy

import pytest

from ax206_dashboard.dashboard_art import paint_single
from ax206_dashboard.render import render_dashboard, frame_image
from ax206_dashboard.session import clean_widgets, SessionStore
from ax206_dashboard.widget_style import WidgetDefaults
from ax206_dashboard.canvas_library import CanvasLibrary
from tests.test_widget_autofit import RecordingCanvas, widget_for
from tests.test_widget_styling import page_for, enter


def drawn_boxes(widget):
    canvas = RecordingCanvas()
    paint_single(canvas, 0, 0, 480, 320, [widget])
    boxes = {}
    for coords, options in canvas.text:
        x, y = coords
        width, height = canvas.text_size(options['text'], options['font'])
        anchor = options.get('anchor', 'center')
        if anchor == 'n':
            x -= width / 2
        elif anchor == 'ne':
            x -= width
        boxes.setdefault(options['tags'][1], []).append((x, y, x + width, y + height))
    return boxes


@pytest.mark.parametrize('align', ['left', 'center', 'right'])
@pytest.mark.parametrize('valign', ['top', 'middle', 'bottom'])
def test_text_aligns_on_both_axes_inside_padding(align, valign):
    widget = widget_for(value='42', size=18, w=160, h=96)
    widget['style'].update(align=align, valign=valign)
    left, top, right, bottom = drawn_boxes(widget)['widget-value'][0]
    if align == 'left':
        assert left == pytest.approx(24)
    elif align == 'right':
        assert right == pytest.approx(176)
    else:
        assert (left + right) / 2 == pytest.approx(100)
    if valign == 'top':
        assert top == pytest.approx(24)
    elif valign == 'bottom':
        assert bottom == pytest.approx(112)
    else:
        assert (top + bottom) / 2 == pytest.approx(68)


@pytest.mark.parametrize('align', ['left', 'center', 'right'])
def test_value_and_unit_align_as_one_group(align):
    widget = widget_for('READOUT', value='42', unit='°C', size=24, w=240, h=100)
    widget['style'].update(align=align, valign='middle')
    boxes = drawn_boxes(widget)
    value, unit = boxes['widget-value'][0], boxes['widget-unit'][0]
    assert 0 < unit[0] - value[2] <= 4
    left, right = min(value[0], unit[0]), max(value[2], unit[2])
    assert (value[1] + value[3]) / 2 == pytest.approx(70)
    assert (unit[1] + unit[3]) / 2 == pytest.approx(70)
    if align == 'left':
        assert left == pytest.approx(24)
    elif align == 'right':
        assert right == pytest.approx(256)
    else:
        assert (left + right) / 2 == pytest.approx(140)


@pytest.mark.parametrize('kind', ['TEXT', 'READOUT', 'GAUGE', 'METER', 'CLOCK', 'SPARKLINE'])
@pytest.mark.parametrize('position', ['top', 'bottom', 'left', 'right'])
def test_label_can_dock_on_each_side_for_all_types(kind, position):
    widget = widget_for(kind, size=20, value='42', w=240, h=160)
    widget['style'].update(align='center', valign='middle', label_position=position)
    widget['style']['elements']['label'] = {'visible': True, 'font': {'mode': 'px', 'size': 12}, 'autofit': False}
    boxes = drawn_boxes(widget)
    label, value = boxes['widget-label'][0], boxes['widget-value'][0]
    if position == 'left':
        assert label[2] < value[0]
    elif position == 'right':
        assert label[0] > value[2]
    elif position == 'top':
        assert label[3] < value[1]
    else:
        assert label[1] > value[3]


def test_hidden_side_label_releases_space_to_aligned_content():
    widget = widget_for(value='42', w=240, h=80)
    widget['style'].update(align='center', valign='middle', label_position='left')
    widget['style']['elements']['label'] = {'visible': True}
    visible = drawn_boxes(widget)['widget-value'][0]
    widget['style']['elements']['label']['visible'] = False
    boxes = drawn_boxes(widget)
    assert 'widget-label' not in boxes
    hidden = boxes['widget-value'][0]
    assert hidden[0] < visible[0]
    assert (hidden[0] + hidden[2]) / 2 == pytest.approx(140)


def test_hidden_label_position_does_not_change_default_content_alignment():
    widget = widget_for(value='42', w=240, h=80)
    original = drawn_boxes(widget)['widget-value'][0]
    for position in ('left', 'right', 'top', 'bottom'):
        widget['style']['label_position'] = position
        assert drawn_boxes(widget)['widget-value'][0] == original


@pytest.mark.parametrize('align,valign', [('left', 'top'), ('center', 'middle'), ('right', 'bottom')])
def test_aligned_fixed_overflow_remains_clipped(align, valign):
    widget = widget_for(size=72, w=80, h=24, value='MMMMMMMM')
    widget['style'].update(align=align, valign=valign, label_position='right')
    image = frame_image(render_dashboard([widget]))
    background = image.getpixel((0, 0))
    assert all(image.getpixel((x, y)) == background for x in (16, 103) for y in range(320))
    assert all(image.getpixel((x, y)) == background for y in (16, 47) for x in range(480))


def test_alignment_and_label_position_survive_save_session_and_defaults(tmp_path):
    widget = widget_for()
    widget['style'].update(align='right', valign='bottom', label_position='left')
    clean = clean_widgets([widget])[0]
    assert clean['style'] == widget['style']
    library = CanvasLibrary(tmp_path)
    document = dict(format='ax206-canvas', version=1, name='Alignment', size=[480, 320], widgets=[widget])
    assert library.read(library.save(document))['widgets'][0] == clean
    store = SessionStore(tmp_path)
    store.save(dict(version=1, widgets=[widget], active={'Left': [widget]}, zoom=100))
    assert store.load()['active']['Left'][0] == clean
    defaults = WidgetDefaults(tmp_path)
    defaults.save('TEXT', dict(w=160, h=32, style=widget['style']))
    added = widget_for()
    defaults.apply(added)
    assert added['style'] == widget['style']
    assert added['style'] is not widget['style']


@pytest.mark.parametrize('key,bad', [('align', 'top'), ('valign', 'right'), ('label_position', 'center'),
                                    ('align', True), ('valign', None), ('label_position', 0)])
def test_invalid_saved_alignment_is_rejected(key, bad):
    widget = widget_for()
    widget['style'][key] = bad
    with pytest.raises(ValueError, match='alignment|position'):
        clean_widgets([widget])


def test_inspector_alignment_is_undoable_and_live_updates_preserve_entries(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    page._select('w8')
    controls = page.style_controls
    for key, value in (('align', 'RIGHT'), ('valign', 'MIDDLE'), ('label_position', 'LEFT')):
        controls.alignment_vars[key].set(value)
        controls._alignment(key)
    expected = deepcopy(page._selected_widget()['style'])
    assert expected['align'] == 'right' and expected['valign'] == 'middle' and expected['label_position'] == 'left'
    page.undo()
    assert controls.alignment_vars['label_position'].get() == 'DEFAULT'
    page.redo()
    assert page._selected_widget()['style'] == expected
    enter(page.label_entry, 'unfinished label')
    page.apply_sensor_values({'HOST NAME': 'fresh-host'})
    assert page.label_entry.get() == 'unfinished label'
    assert controls.alignment_vars['align'].get() == 'RIGHT'
    controls.alignment_vars['align'].set('DEFAULT')
    controls._alignment('align')
    assert 'align' not in page._selected_widget()['style']
