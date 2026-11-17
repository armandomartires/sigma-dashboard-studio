"""Independent pan preferences survive reopening without editing the design."""

from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from ax206_dashboard.canvas_library import CanvasLibrary, CanvasEntry
from ax206_dashboard.compound import make_compound
from ax206_dashboard.editor_history import EditorHistory
from ax206_dashboard.render import render_dashboard
from ax206_dashboard.session import clean_widgets, SessionStore
from ax206_dashboard.settings import AppSettings
from tests.test_compound_visual_editor import editor


def test_reopening_restores_pan_after_cancel_and_fresh_settings_load(editor, tmp_path):
    path = tmp_path / 'settings.json'
    editor.shell.studio = SimpleNamespace(settings=AppSettings(path))
    original = deepcopy(editor.owner.widgets)
    before = render_dashboard(original)
    visual = editor.visual
    visual.set_zoom('400%')
    visual.scroll('x', 'moveto', 1)
    visual.scroll('y', 'moveto', 1)
    center = visual.center
    owner = editor.owner
    editor.close()
    assert owner.widgets == original
    owner.shell.studio.settings = AppSettings(path)
    reopened = owner._edit_compound()
    try:
        assert reopened.visual.center == pytest.approx(center)
        assert not reopened.history.undo
        assert render_dashboard(owner.widgets) == before
    finally:
        reopened.close()


def test_copied_instances_keep_independent_pan_and_resize_restores_relative_area(editor):
    owner = editor.owner
    first = owner._selected_widget()
    editor.visual.set_zoom('400%')
    editor.visual.scroll('x', 'moveto', 1)
    editor.visual.scroll('y', 'moveto', 1)
    first_center = editor.visual.center
    editor.close()
    second = owner._insert_compound(first)
    assert second['editor_id'] != first['editor_id']
    other = owner._edit_compound()
    try:
        assert other.visual.center != pytest.approx(first_center)
        other.visual.scroll('x', 'moveto', 0)
        other.visual.scroll('y', 'moveto', 0)
    finally:
        other.close()
    owner._choose({first['id']}, first['id'])
    owner._redraw()
    first['compound']['size'] = [640, 320]
    reopened = owner._edit_compound()
    try:
        assert reopened.visual.center == pytest.approx([value * 2 for value in first_center])
        reopened.visual.set_zoom('FIT')
        assert reopened.visual.view[0] >= 12 and reopened.visual.view[1] >= 12
    finally:
        reopened.close()


def test_identity_survives_persistence_and_does_not_change_signature(editor, tmp_path):
    widget = editor.owner._selected_widget()
    ident = widget['editor_id']
    clean = clean_widgets([widget])[0]
    assert clean['editor_id'] == ident
    library = CanvasLibrary(tmp_path)
    doc = dict(format='ax206-canvas', version=1, name='Pan', size=[480, 320], widgets=[widget])
    assert library.read(library.save(doc))['widgets'][0]['editor_id'] == ident
    store = SessionStore(tmp_path)
    store.save(dict(version=1, widgets=[widget], zoom=100))
    assert store.load()['widgets'][0]['editor_id'] == ident
    signature = EditorHistory.snapshot([widget], set(), None)[0]
    copy = deepcopy(widget)
    copy['editor_id'] = 'a' * 32
    assert EditorHistory.snapshot([copy], set(), None)[0] == signature
    assert make_compound([widget['compound']['children'][0]], 'new')['editor_id'] != ident


def test_legacy_identity_is_scoped_to_canvas_without_mutating_widget(editor):
    owner = editor.owner
    editor.close()
    widget = owner._selected_widget()
    widget.pop('editor_id', None)
    original = deepcopy(widget)
    legacy = owner._edit_compound()
    legacy.visual.set_zoom('400%')
    legacy.visual.scroll('x', 'moveto', 1)
    center = legacy.visual.center
    legacy.close()
    reopened = owner._edit_compound()
    try:
        assert reopened.visual.center == pytest.approx(center)
        assert widget == original
    finally:
        reopened.close()
    owner.canvas_name = 'Another canvas'
    other = owner._edit_compound()
    try:
        assert other.visual.center != pytest.approx(center)
    finally:
        other.close()


def test_new_draft_apply_preserves_identity_and_pan(editor):
    owner = editor.owner
    editor.close()
    draft = owner._new_compound()
    draft.visual.set_zoom('800%')
    draft.visual.scroll('x', 'moveto', 1)
    draft.visual.scroll('y', 'moveto', 1)
    ident, center = draft.draft['editor_id'], draft.visual.center
    assert draft.apply()
    assert owner._selected_widget()['editor_id'] == ident
    reopened = owner._edit_compound()
    try:
        assert reopened.visual.center == pytest.approx(center)
    finally:
        reopened.close()


def test_pan_updates_coalesce_and_close_flushes_with_error_recovery(editor, tmp_path, monkeypatch):
    path = tmp_path / 'settings.json'
    settings = AppSettings(path)
    editor.shell.studio = SimpleNamespace(settings=settings)
    visual = editor.visual
    visual.set_zoom('400%')
    original_write = settings._write
    writes = []
    def counted():
        writes.append(True)
        original_write()
    monkeypatch.setattr(settings, '_write', counted)
    visual.pan_start(SimpleNamespace(x=200, y=150))
    for value in (180, 160, 140):
        visual.pan_motion(SimpleNamespace(x=value, y=value))
    assert not writes
    visual.pan_end()
    assert len(writes) == 1
    visual.scroll('x', 'moveto', 1)
    center = visual.center
    def fail():
        raise OSError('disk full')
    monkeypatch.setattr(settings, '_write', fail)
    visual.flush_pan()
    assert 'Could not save settings' in editor.status.cget('text')
    editor.close()
    reopened = editor.owner._edit_compound()
    try:
        assert reopened.visual.center == pytest.approx(center)
        monkeypatch.setattr(settings, '_write', original_write)
    finally:
        reopened.close()
    assert AppSettings(path).compound_editor_pans


@pytest.mark.parametrize('center', [[True, .5], [-.1, .5], [.5, 1.1], [float('nan'), .5], [.5], 'center'])
def test_bad_pan_updates_preserve_valid_settings(tmp_path, center):
    settings = AppSettings(tmp_path / 'settings.json')
    settings.set_compound_editor_pan('a' * 32, [.7, .8])
    before = settings.path.read_bytes()
    assert settings.set_compound_editor_pan('a' * 32, center)
    assert settings.path.read_bytes() == before


def test_loaded_pan_map_is_bounded_and_ignores_invalid_entries(tmp_path):
    path = tmp_path / 'settings.json'
    pans = {f'{i:032x}': [.7, .8] for i in range(520)}
    pans['invalid'] = [.5, .5]
    pans['f' * 32] = [float('inf'), .2]
    pans['e' * 32] = [10 ** 1000, .2]
    path.write_text(json.dumps(dict(units='imperial', compound_editor_pans=pans)), encoding='utf-8')
    settings = AppSettings(path)
    assert settings.units == 'imperial' and not settings.load_error
    assert len(settings.compound_editor_pans) == 512
    assert not {'invalid', 'f' * 32, 'e' * 32} & settings.compound_editor_pans.keys()
    assert f'{519:032x}' in settings.compound_editor_pans


def test_restoration_waits_for_actual_viewport_before_clamping(editor, monkeypatch):
    visual = editor.visual
    monkeypatch.setattr(visual.canvas, 'winfo_width', lambda: 300)
    monkeypatch.setattr(visual.canvas, 'winfo_height', lambda: 200)
    visual.set_zoom('400%')
    visual.scroll('x', 'moveto', 1)
    visual.scroll('y', 'moveto', 1)
    center = visual.center
    owner = editor.owner
    editor.close()
    reopened = owner._edit_compound()
    try:
        monkeypatch.setattr(reopened.visual.canvas, 'winfo_width', lambda: 300)
        monkeypatch.setattr(reopened.visual.canvas, 'winfo_height', lambda: 200)
        reopened.visual.configure()
        assert reopened.visual.center == pytest.approx(center)
    finally:
        reopened.close()


@pytest.mark.parametrize('bad', [True, 'short', 'A' * 32])
def test_invalid_saved_editor_identity_is_rejected(editor, bad):
    widget = deepcopy(editor.draft)
    widget['editor_id'] = bad
    with pytest.raises(ValueError, match='identity'):
        clean_widgets([widget])


def test_template_copies_get_fresh_identities_but_saved_canvases_keep_them(editor, tmp_path):
    owner = editor.owner
    source = owner.canvas_document('Compound template')
    source_id = source['widgets'][0]['editor_id']
    editor.close()
    owner._mark_canvas_saved()
    template = CanvasEntry(tmp_path / 'template.canvas.json', 'Compound template', True)
    assert owner.load_canvas(template, source)
    first = owner.widgets[0]['editor_id']
    assert first != source_id
    saved = owner.canvas_document('Saved canvas')
    assert owner.load_canvas(CanvasEntry(tmp_path / 'saved.canvas.json', 'Saved canvas'), saved)
    assert owner.widgets[0]['editor_id'] == first
    assert owner.load_canvas(template, source)
    assert owner.widgets[0]['editor_id'] not in (first, source_id)
