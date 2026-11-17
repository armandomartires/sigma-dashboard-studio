"""Individual text/run alignment extends ordinary and compound widgets alike."""

from copy import deepcopy

import pytest

from ax206_dashboard.dashboard_art import default_widgets
from ax206_dashboard.canvas_library import CanvasLibrary
from ax206_dashboard.session import clean_widgets, SessionStore
from ax206_dashboard.widget_style import WidgetDefaults
from ax206_dashboard.compound import make_compound, WidgetLibrary
from tests.test_widget_alignment import drawn_boxes
from tests.test_widget_styling import page_for


def paired(width=320):
    return dict(default_widgets()[4], x=12, y=20, w=width, h=128, value='1.2',
                secondary_value='3.4', secondary_source='NET UP', history=[0, 1], secondary_history=[1, 0],
                style={'version': 1, 'padding': dict(top=4, right=8, bottom=4, left=8)})


@pytest.mark.parametrize('width', [160, 320, 460])
def test_styled_pair_defaults_to_opposing_edges_with_units_attached(width):
    widget = paired(width)
    boxes = drawn_boxes(widget)
    incoming, in_unit = boxes['widget-value'][0], boxes['widget-unit'][0]
    outgoing, out_unit = boxes['widget-secondary_value'][0], boxes['widget-secondary_unit'][0]
    assert incoming[0] == pytest.approx(20)
    assert out_unit[2] == pytest.approx(12 + width - 8)
    assert 0 < in_unit[0] - incoming[2] <= 3
    assert 0 < out_unit[0] - outgoing[2] <= 3


def test_element_override_wins_over_widget_alignment():
    widget = paired()
    widget['style'].update(align='center', elements={'value': {'align': 'left'}, 'secondary_value': {'align': 'right'}})
    boxes = drawn_boxes(widget)
    assert boxes['widget-value'][0][0] == pytest.approx(20)
    assert boxes['widget-secondary_unit'][0][2] == pytest.approx(324)


def test_ordinary_label_and_value_align_independently_with_vertical_run_alignment():
    widget = dict(default_widgets()[2], x=12, y=20, w=280, h=120, value='42', unit='°C',
                  style={'version': 1, 'align': 'center', 'valign': 'top',
                         'padding': dict.fromkeys(('top', 'right', 'bottom', 'left'), 8),
                         'elements': {'label': {'align': 'left'}, 'value': {'align': 'right', 'valign': 'bottom'}}})
    boxes = drawn_boxes(widget)
    assert boxes['widget-label'][0][0] == pytest.approx(20)
    value, unit = boxes['widget-value'][0], boxes['widget-unit'][0]
    assert unit[2] == pytest.approx(284)
    assert value[3] == unit[3] == pytest.approx(132)
    widget['style']['elements']['unit'] = {'valign': 'top'}
    independent = drawn_boxes(widget)
    assert independent['widget-unit'][0][1] < independent['widget-value'][0][1]


def test_element_alignment_survives_all_persistence_paths(tmp_path):
    widget = paired()
    widget['style']['elements'] = {'value': {'align': 'left', 'valign': 'middle'}, 'secondary_value': {'align': 'right'}}
    expected = clean_widgets([widget])[0]
    library = CanvasLibrary(tmp_path)
    doc = dict(format='ax206-canvas', version=1, name='Legends', size=[480, 320], widgets=[widget])
    assert library.read(library.save(doc))['widgets'][0] == expected
    store = SessionStore(tmp_path)
    store.save(dict(version=1, widgets=[widget], active={'Left': [widget]}, zoom=100))
    assert store.load()['active']['Left'][0] == expected
    defaults = WidgetDefaults(tmp_path)
    defaults.save('SPARKLINE', dict(w=320, h=128, style=widget['style']))
    copy = paired()
    defaults.apply(copy)
    assert copy['style'] == widget['style']
    compound = make_compound([widget], 'c1')
    entry = WidgetLibrary(tmp_path).save('Custom pair', compound)
    restored = WidgetLibrary(tmp_path).read(entry)[1]
    assert restored['compound']['children'][0]['style'] == widget['style']


@pytest.mark.parametrize('key,bad', [('align', 'top'), ('valign', 'left'), ('align', True), ('valign', None)])
def test_saved_element_alignment_rejects_invalid_values(key, bad):
    widget = paired()
    widget['style']['elements'] = {'value': {key: bad}}
    with pytest.raises(ValueError, match='alignment'):
        clean_widgets([widget])


def test_element_controls_undo_inherit_and_work_in_compound_editor(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    page.widgets = [paired()]
    page._choose({'w5'}, 'w5')
    page._redraw()
    controls = page.style_controls
    controls.element_alignment_vars['secondary_value']['align'].set('RIGHT')
    controls._element_alignment('secondary_value', 'align')
    assert page._selected_widget()['style']['elements']['secondary_value']['align'] == 'right'
    page.undo()
    assert controls.element_alignment_vars['secondary_value']['align'].get() == 'INHERIT'
    page.redo()
    controls.element_alignment_vars['secondary_value']['align'].set('INHERIT')
    controls._element_alignment('secondary_value', 'align')
    assert 'align' not in page._selected_widget()['style']['elements']['secondary_value']
    page._make_compound()
    original = deepcopy(page._selected_widget())
    editor = page._edit_compound()
    try:
        part_controls = editor.style_controls
        part_controls.element_alignment_vars['secondary_value']['align'].set('RIGHT')
        part_controls._element_alignment('secondary_value', 'align')
        assert page._selected_widget() == original
        assert editor.apply()
        child = page._selected_widget()['compound']['children'][0]
        assert child['style']['elements']['secondary_value']['align'] == 'right'
    finally:
        if editor.window.winfo_exists(): editor.close()
