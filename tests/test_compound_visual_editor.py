"""Direct manipulation operates in design coordinates and remains a draft."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from PIL import Image

from ax206_dashboard.compound import make_compound
from ax206_dashboard.session import clean_widgets
from tests.test_widget_styling import page_for, enter


@pytest.fixture
def editor(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    children = [dict(page.widgets[-1], id=f'part{i}', kind='TEXT', source='', plugin='', value=f'Text {i}',
                     x=x, y=y, w=w, h=h) for i, (x, y, w, h) in enumerate(
                         [(20, 20, 80, 40), (150, 70, 60, 50), (270, 120, 40, 30)])]
    compound = make_compound(children, 'compound')
    compound['compound'].update(size=[320, 160], children=deepcopy(children))
    compound.update(w=180, h=100, style={'version': 1, 'padding': dict.fromkeys(('top', 'right', 'bottom', 'left'), 12)})
    page.widgets = [compound]
    page._choose({'compound'}, 'compound')
    page._redraw()
    dialog = page._edit_compound()
    yield dialog
    if dialog.window.winfo_exists(): dialog.close()


def event(editor, x, y, shift=False):
    sx, sy = editor.visual.to_screen(x, y)
    return SimpleNamespace(x=sx, y=sy, state=int(shift))


def drag(editor, start, end):
    editor.visual.press(event(editor, *start))
    editor.visual.motion(event(editor, *end))
    editor.visual.release(event(editor, *end))


def test_drag_is_bounded_in_design_pixels_and_apply_is_one_main_edit(editor):
    original = deepcopy(editor.owner.widgets)
    drag(editor, (40, 35), (70, 50))
    assert (editor.widgets[0]['x'], editor.widgets[0]['y']) == (50, 35)
    assert editor.owner.widgets == original
    assert len(editor.history.undo) == 1
    editor.undo()
    assert editor.widgets[0]['x'] == 20
    editor.redo()
    drag(editor, (70, 50), (900, -200))
    assert (editor.widgets[0]['x'], editor.widgets[0]['y']) == (240, 0)
    assert editor.apply()
    assert editor.owner.widgets != original
    editor.owner.undo()
    assert editor.owner.widgets == original


@pytest.mark.parametrize('handle,end,expected', [
    ((100, 60), (130, 85), (20, 20, 110, 65)),
    ((20, 20), (-60, -80), (0, 0, 100, 60)),
    ((100, 40), (500, 40), (20, 20, 300, 40)),
    ((60, 20), (60, 100), (20, 59, 80, 1)),
])
def test_resize_handles_keep_opposite_edge_and_bound_geometry(editor, handle, end, expected):
    drag(editor, handle, end)
    assert tuple(editor.widgets[0][key] for key in ('x', 'y', 'w', 'h')) == expected
    clean_widgets([editor.draft])
    assert len(editor.history.undo) == 1


def test_shift_marquee_topmost_and_multi_drag_preserve_offsets(editor):
    visual = editor.visual
    visual.press(event(editor, 175, 95, shift=True))
    assert editor.selection == {'part0', 'part1'}
    visual.release(event(editor, 175, 95))
    drag(editor, (40, 35), (-500, 500))
    assert [(item['x'], item['y']) for item in editor.widgets[:2]] == [(0, 60), (130, 110)]
    editor.undo()
    drag(editor, (5, 5), (215, 125))
    assert editor.selection == {'part0', 'part1'}
    assert set(editor.listbox.curselection()) == {0, 1}
    editor.widgets[1].update(x=20, y=20)
    editor._choose(set())
    editor._redraw()
    visual.press(event(editor, 40, 35))
    assert editor.selected == 'part1'


def test_alignment_distribution_nudges_and_snap_use_local_area(editor):
    editor._choose({'part0', 'part1'})
    editor.visual.align('right')
    assert [item['x'] + item['w'] for item in editor.widgets[:2]] == [320, 320]
    editor.undo()
    editor.visual.reference.set('selection')
    editor.visual.align('bottom')
    assert [item['y'] + item['h'] for item in editor.widgets[:2]] == [120, 120]
    editor._choose({item['id'] for item in editor.widgets})
    editor.visual.distribute('horizontal')
    a, b, c = editor.widgets
    assert abs((b['x'] - a['x'] - a['w']) - (c['x'] - b['x'] - b['w'])) <= 1
    editor._choose({'part0'})
    editor.visual.nudge(SimpleNamespace(state=1), 1, -1)
    assert (a['x'], a['y']) == (30, 70)
    editor.visual.snap.set(True)
    drag(editor, (50, 85), (61, 94))
    assert (a['x'], a['y']) == (40, 80)


def test_escape_cancels_gesture_and_cancel_discards_all_edits(editor):
    original = deepcopy(editor.owner.widgets)
    visual = editor.visual
    visual.press(event(editor, 40, 35))
    visual.motion(event(editor, 70, 60))
    visual.cancel()
    assert (editor.widgets[0]['x'], editor.widgets[0]['y']) == (20, 20)
    assert not editor.history.undo
    drag(editor, (40, 35), (70, 60))
    editor.close()
    assert editor.owner.widgets == original


def test_distribution_rejects_out_of_bounds_result_from_overlapping_elements(editor):
    for item, (x, w) in zip(editor.widgets, [(0, 20), (10, 300), (200, 20)]):
        item.update(x=x, w=w)
    editor._choose({item['id'] for item in editor.widgets})
    editor._redraw()
    before = deepcopy(editor.widgets)
    count = len(editor.history.undo)
    editor.visual.distribute('horizontal')
    assert editor.widgets == before
    assert len(editor.history.undo) == count
    assert 'Not enough room' in editor.status.cget('text')
    clean_widgets([editor.draft])


def test_live_refresh_preserves_draft_entries_overlays_and_gesture_history(editor):
    child = editor.widgets[0]
    child.update(source='CPU LOAD %', plugin='system-monitor')
    editor.history.reset()
    editor._redraw()
    enter(editor.entries['label'], 'UNFINISHED')
    editor.owner._sensor_feed = ({'CPU LOAD %': '72'}, {}, {})
    editor._refresh_live()
    assert child['value'] == '72'
    assert editor.entries['label'].get() == 'UNFINISHED'
    assert editor.canvas.find_withtag('element-selection')
    editor.visual.press(event(editor, 40, 35))
    editor.visual.motion(event(editor, 60, 40))
    editor.owner._sensor_feed = ({'CPU LOAD %': '84'}, {}, {})
    editor._refresh_live()
    editor.visual.motion(event(editor, 70, 45))
    editor.visual.release(event(editor, 70, 45))
    assert len(editor.history.undo) == 1
    editor.undo()
    assert editor.widgets[0]['value'] == '84'
    assert editor.widgets[0]['x'] == 20


def test_fitted_preview_ignores_parent_frame_and_stale_or_closed_callbacks(editor):
    requests = []
    editor.shell.frame_renderer = SimpleNamespace(request=lambda *args, **kwargs: requests.append(kwargs))
    visual = editor.visual
    visual.render()
    previous = requests[-1]['callback']
    editor.widgets[0]['x'] += 10
    visual.render()
    current = requests[-1]
    old_photo = visual.photo
    previous(Image.new('RGB', (20, 20), 'red'))
    assert visual.photo is old_photo
    current['callback'](Image.new('RGB', (current['width'], current['height']), 'blue'))
    assert visual.photo is not old_photo
    accepted = visual.photo
    editor.widgets[0].update(source='CPU LOAD %', plugin='system-monitor')
    visual.render()
    sample_callback = requests[-1]['callback']
    editor.widgets[0]['value'] = '82'
    visual.render()
    sample_callback(Image.new('RGB', (current['width'], current['height']), 'green'))
    assert visual.photo is not accepted  # Slow sample-only frames can still complete.
    x, y, w, h = visual.view
    assert w / h == pytest.approx(2, abs=.02)
    assert visual.to_design(*visual.to_screen(320, 160)) == pytest.approx((320, 160))
    assert editor.canvas.find_withtag('resize-handle')
    editor.close()
    current['callback'](Image.new('RGB', (20, 20)))


def test_local_history_and_canvas_keys_do_not_affect_entry_typing(editor):
    before = len(editor.widgets)
    editor._choose(set())
    editor.visual.delete()
    assert editor.selection == set()
    assert len(editor.widgets) == before
    editor._choose({'part0', 'part1'})
    editor.visual.delete()
    assert len(editor.widgets) == before - 2
    editor.undo()
    assert len(editor.widgets) == before
    assert editor.selection == {'part0', 'part1'}
    assert editor.visual.canvas.bind('<Left>')
    assert not editor.entries['label'].bind('<Left>')
    assert editor.window.bind('<Control-z>')


def test_resize_preview_cancels_drag_and_keeps_handle_cursors_usable(editor):
    visual = editor.visual
    for x, y in visual.handles().values():
        visual.hover(SimpleNamespace(x=x, y=y))
        assert visual.canvas.cget('cursor')
    visual.press(event(editor, 40, 35))
    visual.select_all()
    assert editor.selection == {'part0'}
    visual.motion(event(editor, 55, 50))
    visual.configure()
    assert visual.drag is None
    assert editor.widgets[0]['x'] == 20
    assert not editor.history.undo
    editor.window.transient('')  # The shared test root is withdrawn.
    editor.window.geometry('1100x720')
    editor.window.deiconify()
    editor.window.update()
    assert visual.canvas.winfo_width() >= 300
    assert visual.canvas.winfo_height() >= 240
    assert len(visual.canvas.find_withtag('resize-handle')) == 8
