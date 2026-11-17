"""Zoom and pan are view state; edits and snap stay in design pixels."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from PIL import Image, ImageTk

from ax206_dashboard.render import render_dashboard, frame_image
from tests.test_compound_visual_editor import editor, event, drag
from tests.test_widget_styling import enter


@pytest.mark.parametrize('percent', [25, 100, 400, 800])
def test_percentage_zoom_and_fit_preserve_design_and_history(editor, percent):
    visual = editor.visual
    before = deepcopy(editor.draft)
    visual.set_zoom(f'{percent}%')
    assert visual.view[2:] == pytest.approx((320 * percent / 100, 160 * percent / 100))
    assert editor.draft == before
    assert not editor.history.undo
    visual.set_zoom('FIT')
    assert visual.view[0] >= 12 and visual.view[1] >= 12
    assert visual.view[2] <= 456 and visual.view[3] <= 296


def test_small_element_drag_resize_and_snap_are_precise_at_high_zoom(editor):
    child = editor.widgets[0]
    child.update(x=20, y=20, w=4, h=3)
    editor._redraw()
    visual = editor.visual
    visual.set_zoom('800%')
    drag(editor, (22, 21.5), (23, 22.5))
    assert (child['x'], child['y']) == (21, 21)
    drag(editor, (25, 24), (26, 25))
    assert (child['w'], child['h']) == (5, 4)
    visual.set_grid_size(1)
    visual.snap.set(True)
    visual.nudge(SimpleNamespace(state=0), 1, 0)
    assert child['x'] == 22
    assert editor.owner.widgets[0]['compound']['children'][0]['w'] == 80


def test_scrollbars_and_middle_pan_reach_all_edges_without_layout_edits(editor):
    visual = editor.visual
    visual.set_zoom('400%')
    before = deepcopy(editor.draft)
    visual.scroll('x', 'moveto', 1)
    visual.scroll('y', 'moveto', 1)
    assert visual.view[0] + visual.view[2] == pytest.approx(468)
    assert visual.view[1] + visual.view[3] == pytest.approx(308)
    drag(editor, (290, 135), (289, 134))
    assert (editor.widgets[-1]['x'], editor.widgets[-1]['y']) == (269, 119)
    editor.undo()
    visual.pan_start(SimpleNamespace(x=200, y=150))
    visual.pan_motion(SimpleNamespace(x=10000, y=10000))
    visual.pan_end()
    assert visual.view[0] == pytest.approx(12)
    assert visual.view[1] == pytest.approx(12)
    assert editor.draft == before


def test_grid_and_snap_are_independent_and_never_change_output(editor):
    visual = editor.visual
    visual.set_zoom('400%')
    before = render_dashboard([editor.draft])
    history = deepcopy(editor.history.current)
    assert not visual.grid.get() and not visual.snap.get()
    visual.toggle_grid()
    assert not visual.snap.get()
    visual.set_grid_size(2)
    lines = editor.canvas.find_withtag('compound-grid')
    assert lines
    vertical = [editor.canvas.coords(line)[0] for line in lines
                if editor.canvas.coords(line)[0] == editor.canvas.coords(line)[2]]
    assert vertical[1] - vertical[0] == pytest.approx(8)
    visual.toggle_snap()
    visual.toggle_grid()
    assert visual.snap.get() and not editor.canvas.find_withtag('compound-grid')
    assert '2 PX' in visual.snap_button.cget('text')
    assert render_dashboard([editor.draft]) == before
    assert editor.history.current == history and not editor.history.undo


def test_large_zoom_renders_only_viewport_and_grid_work_is_bounded(editor):
    visual = editor.visual
    requests = []
    editor.shell.frame_renderer = SimpleNamespace(request=lambda *args, **kwargs: requests.append(kwargs))
    editor.draft['compound']['size'] = [4096, 4096]
    visual.set_zoom('800%')
    old = requests[-1]['callback']
    visual.scroll('x', 'moveto', .75)
    spec = requests[-1]
    assert (spec['width'], spec['height']) == (480, 320)
    photo = visual.photo
    old(Image.new('RGB', (480, 320)))
    assert visual.photo is photo
    visual.grid.set(True)
    visual.set_grid_size(1)
    assert 0 < len(editor.canvas.find_withtag('compound-grid')) <= 202
    visual.set_zoom('10%')
    assert len(editor.canvas.find_withtag('compound-grid')) <= 202


def test_view_changes_cancel_gestures_preserve_entries_and_accept_live_updates(editor):
    visual = editor.visual
    enter(editor.entries['label'], 'UNFINISHED')
    visual.set_zoom('400%')
    visual.toggle_grid()
    visual.scroll('x', 'scroll', 1, 'units')
    editor._refresh_live()
    assert editor.entries['label'].get() == 'UNFINISHED'
    visual.press(event(editor, 60, 40))
    visual.motion(event(editor, 70, 50))
    visual.set_zoom('800%')
    assert visual.drag is None
    assert editor.widgets[0]['x'] == 20
    assert not editor.history.undo


def test_wheel_zoom_preserves_pointer_design_point_and_keyboard_stays_scoped(editor):
    visual = editor.visual
    visual.set_zoom('400%')
    visual.scroll('x', 'moveto', .3)
    visual.scroll('y', 'moveto', .3)
    point = visual.to_design(200, 150)
    visual.wheel(SimpleNamespace(x=200, y=150, delta=120, state=4))
    assert visual.zoom.get() == '800%'
    assert visual.to_design(200, 150) == pytest.approx(point)
    assert visual.canvas.bind('<Control-Key-0>')
    assert not editor.entries['label'].bind('<Control-Key-0>')


def test_zoomed_raster_matches_the_visible_crop_of_the_shared_renderer(editor):
    visual = editor.visual
    visual.set_zoom('400%')
    visual.scroll('x', 'moveto', 1)
    visual.scroll('y', 'moveto', 1)
    x, y, w, h = visual.view
    preview = deepcopy(editor.draft)
    preview.update(x=0, y=0, w=480, h=320, style={'version': 1,
        'padding': dict.fromkeys(('top', 'right', 'bottom', 'left'), 0), 'elements': {'label': {'visible': False}}})
    whole = frame_image(render_dashboard([preview], w, h), w, h)
    expected = frame_image(render_dashboard([], *visual.viewport_size), *visual.viewport_size)
    expected.paste(whole, (round(x), round(y)))
    actual = ImageTk.getimage(visual.photo).convert('RGB')
    # Exclude the outer filter footprint at viewport edges.
    box = (8, 8, actual.width - 8, actual.height - 8)
    assert actual.crop(box).tobytes() == expected.crop(box).tobytes()


def test_resized_viewport_rejects_old_frames_even_when_world_origin_is_unchanged(editor, monkeypatch):
    visual = editor.visual
    requests = []
    editor.shell.frame_renderer = SimpleNamespace(request=lambda *args, **kwargs: requests.append(kwargs))
    visual.set_zoom('800%')
    visual.scroll('x', 'moveto', 0)
    visual.scroll('y', 'moveto', 0)
    view = visual.view
    callback = requests[-1]['callback']
    photo = visual.photo
    monkeypatch.setattr(visual.canvas, 'winfo_width', lambda: 600)
    monkeypatch.setattr(visual.canvas, 'winfo_height', lambda: 400)
    visual.render()
    assert visual.view == view
    assert requests[-1]['width'] == 600
    callback(Image.new('RGB', (480, 320)))
    assert visual.photo is photo
