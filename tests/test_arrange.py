"""Arrangement respects canvas bounds, selection reference and group geometry."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from ax206_dashboard.arrange import align, bounds, distribute, expand_selection, units
from ax206_dashboard.session import clean_widgets


def item(ident, x, y, w=40, h=20, **extra):
    return dict(id=ident, x=x, y=y, w=w, h=h, kind='TEXT', label=ident, value='text', **extra)


@pytest.mark.parametrize('edge,axis,value', [('left', 'x', 0), ('center', 'x', 220), ('right', 'x', 440),
                                          ('top', 'y', 0), ('middle', 'y', 150), ('bottom', 'y', 300)])
def test_each_canvas_alignment(edge, axis, value):
    widgets = [item('a', 17, 29), item('other', 101, 123)]
    untouched = dict(widgets[1])
    align(widgets, {'a'}, edge)
    assert widgets[0][axis] == value
    assert widgets[1] == untouched


def test_group_aligns_as_one_unit_and_position_combines_both_axes():
    widgets = [item('a', 10, 10, group='g'), item('b', 70, 40, group='g')]
    ids = expand_selection(widgets, {'a'})
    assert ids == {'a', 'b'}
    assert len(units(widgets, ids)) == 1
    align(widgets, ids, 'right')
    align(widgets, ids, 'bottom')
    assert bounds(widgets) == (380, 270, 100, 50)
    assert widgets[1]['x'] - widgets[0]['x'] == 60
    assert widgets[1]['y'] - widgets[0]['y'] == 30


def test_alignment_to_selection_uses_only_selected_bounds():
    widgets = [item('a', 10, 20), item('b', 120, 80, 80, 40), item('c', 450, 300)]
    align(widgets, {'a', 'b'}, 'right', 'selection')
    assert widgets[0]['x'] == 160
    assert widgets[1]['x'] == 120
    assert widgets[2]['x'] == 450


@pytest.mark.parametrize('axis', ['horizontal', 'vertical'])
def test_distribution_has_equal_gaps_with_unequal_sizes_and_fixed_extremes(axis):
    widgets = [item('a', 10, 10, 20, 20), item('b', 50, 50, 60, 60), item('c', 210, 210, 30, 30)]
    distribute(widgets, {'a', 'b', 'c'}, axis)
    key = 'x' if axis == 'horizontal' else 'y'
    assert widgets[0][key] == 10
    assert widgets[2][key] == 210
    assert widgets[1][key] == 90
    assert widgets[1][key] - (widgets[0][key] + 20) == widgets[2][key] - (widgets[1][key] + 60)


def test_distribution_treats_group_as_one_unit_and_requires_three_units():
    widgets = [item('a', 0, 0, 20, 20, group='g'), item('b', 25, 10, 25, 20, group='g'),
               item('c', 60, 0, 30, 20), item('d', 200, 0, 40, 20)]
    before = deepcopy(widgets)
    distribute(widgets, {'a', 'b', 'c'}, 'horizontal')
    assert widgets == before
    distribute(widgets, {'a', 'b', 'c', 'd'}, 'horizontal')
    assert widgets[0] == before[0] and widgets[1] == before[1]
    assert widgets[2]['x'] == 110
    assert widgets[3]['x'] == 200


def test_group_metadata_survives_canvas_and_session_validation():
    from ax206_dashboard.canvas_library import canvas_document
    widgets = [item('a', 0, 0, group='g'), item('b', 40, 0, group='g')]
    assert [w['group'] for w in clean_widgets(widgets)] == ['g', 'g']
    document = canvas_document(dict(format='ax206-canvas', version=1, name='Grouped', size=[480, 320], widgets=widgets))
    assert [w['group'] for w in document['widgets']] == ['g', 'g']
    widgets[0]['group'] = {'invalid': 'group'}
    with pytest.raises(ValueError, match='group'):
        clean_widgets(widgets)


def test_designer_selection_group_drag_nudge_and_preview_guard(tk_root):
    import tkinter as tk
    from ax206_dashboard.designer_page import DesignerPage
    from tests.test_designer_page import _host
    for child in list(tk_root.winfo_children()):
        child.destroy()
    host = _host(tk_root)
    page = DesignerPage(tk.Frame(tk_root), host)
    pane = host.designer_lcd.master
    assert page.arrange_tools.master is pane
    assert pane.pack_slaves().index(page.arrange_tools) < pane.pack_slaves().index(host.designer_lcd)
    page.widgets = [item('a', 20, 20), item('b', 100, 40), item('c', 250, 100)]
    page._select('a')
    page._select('b', toggle=True)
    assert page.selection == {'a', 'b'}
    page.group_button.invoke()
    assert page.widgets[0]['group'] == page.widgets[1]['group']
    page._select('c')
    page._select('a')
    assert page.selection == {'a', 'b'}
    page._position('right', 'bottom')
    assert bounds(page.widgets[:2]) == (360, 280, 120, 40)
    before = deepcopy(page.widgets)
    page.snap.set(True)
    page._nudge(SimpleNamespace(state=0), -1, 0)
    page._nudge(SimpleNamespace(state=1), 0, -1)
    assert page.widgets[0]['x'] == before[0]['x'] - 1
    assert page.widgets[1]['y'] == before[1]['y'] - 10
    assert page.widgets[2] == before[2]
    # Dragging a member preserves the entire group's offsets.
    page.zoom = 100
    page._redraw()
    x, y = page.widgets[0]['x'] + 10, page.widgets[0]['y'] + 10
    page.snap.set(False)
    page._press(SimpleNamespace(x=x, y=y, state=0))
    page._motion(SimpleNamespace(x=x - 20, y=y - 15, state=0))
    page._release(SimpleNamespace(x=x - 20, y=y - 15, state=0))
    assert page.widgets[1]['x'] - page.widgets[0]['x'] == 80
    assert page.widgets[1]['y'] - page.widgets[0]['y'] == 20
    page.ungroup_button.invoke()
    assert all('group' not in widget for widget in page.widgets)
    host.workspace_mode = 'preview'
    before = deepcopy(page.widgets)
    page._nudge(SimpleNamespace(state=0), 1, 0)
    page._align('left')
    page._group()
    assert page.widgets == before


def test_marquee_selection_and_layer_shift_toggle(tk_root):
    import tkinter as tk
    from ax206_dashboard.designer_page import DesignerPage
    from tests.test_designer_page import _host
    for child in list(tk_root.winfo_children()):
        child.destroy()
    page = DesignerPage(tk.Frame(tk_root), _host(tk_root))
    page.widgets = [item('a', 20, 20), item('b', 100, 40), item('c', 250, 100)]
    page.zoom = 100
    page._choose(set())
    page._redraw()
    page._press(SimpleNamespace(x=0, y=0, state=0))
    page._motion(SimpleNamespace(x=160, y=80, state=0))
    page._release(SimpleNamespace(x=160, y=80, state=0))
    assert page.selection == {'a', 'b'}
    page._select('a', toggle=True)
    assert page.selection == {'b'}
    page._select_all()
    assert page.selection == {'a', 'b', 'c'}
    assert page.canvas.bind('<Left>')
    assert page.canvas.bind('<Control-g>')
    page._remove()
    assert not page.widgets
