"""View preferences survive reopening/restarts without becoming layout edits."""

from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from ax206_dashboard.render import render_dashboard
from ax206_dashboard.settings import AppSettings
from tests.test_compound_visual_editor import editor


def test_cancel_restart_and_other_compound_restore_view_without_design_changes(editor, tmp_path):
    path = tmp_path / 'settings.json'
    editor.shell.studio = SimpleNamespace(settings=AppSettings(path))
    original = deepcopy(editor.owner.widgets)
    before = render_dashboard(original)
    visual = editor.visual
    visual.set_zoom('400%')
    visual.toggle_grid()
    visual.set_grid_size(2)
    visual.toggle_snap()
    assert not editor.history.undo
    owner = editor.owner
    editor.close()  # Cancel retains preferences, while discarding the draft.
    assert owner.widgets == original
    owner.shell.studio.settings = AppSettings(path)  # Fresh settings object = restart.
    owner.widgets[0]['id'] = 'another-compound'
    owner._choose({'another-compound'}, 'another-compound')
    owner._redraw()
    reopened = owner._edit_compound()
    try:
        restored = reopened.visual
        assert restored.zoom.get() == '400%'
        assert restored.grid.get() and restored.snap.get()
        assert restored.grid_size.get() == 2
        assert restored.grid_button.cget('text') == 'GRID · ON'
        assert restored.snap_button.cget('text') == 'SNAP 2 PX · ON'
        assert render_dashboard(owner.widgets) == before
        assert not reopened.history.undo
        child = reopened._selected_widget()
        x, y = restored.to_screen(child['x'] + child['w'] / 2, child['y'] + child['h'] / 2)
        assert 0 <= x <= restored.viewport_size[0] and 0 <= y <= restored.viewport_size[1]
    finally:
        reopened.close()


def test_apply_reopen_keeps_preferences_in_a_host_without_disk_settings(editor):
    before = render_dashboard(editor.owner.widgets)
    count = len(editor.owner.history.undo)
    editor.visual.set_zoom('800%')
    editor.visual.toggle_grid()
    editor.visual.set_grid_size(1)
    editor.visual.toggle_snap()
    assert editor.apply()
    assert len(editor.owner.history.undo) == count
    assert render_dashboard(editor.owner.widgets) == before
    reopened = editor.owner._edit_compound()
    try:
        assert reopened.visual.zoom.get() == '800%'
        assert reopened.visual.grid.get() and reopened.visual.snap.get()
        assert reopened.visual.grid_size.get() == 1
    finally:
        reopened.close()


def test_view_settings_roundtrip_import_export_and_unrelated_changes(tmp_path):
    path = tmp_path / 'settings.json'
    settings = AppSettings(path)
    expected = dict(zoom='200%', grid=True, snap=False, grid_size=4)
    assert settings.set_compound_editor_view(**expected) is None
    settings.set_appearance(units='imperial')
    settings.set_general(restore_dashboards=False)
    restored = AppSettings(path)
    assert restored.compound_editor_view == expected
    assert restored.units == 'imperial' and not restored.restore_dashboards
    exported = tmp_path / 'export.json'
    assert settings.export_to(exported) is None
    target = AppSettings(None)
    assert target.import_from(exported) is None
    assert target.compound_editor_view == expected
    document = target.diagnostic_document()
    document['compound_editor_view']['grid'] = False
    assert target.compound_editor_view['grid']
    assert AppSettings(None).compound_editor_view == dict(zoom='FIT', grid=False, snap=False, grid_size=8)


@pytest.mark.parametrize('fields', [dict(zoom='900%'), dict(zoom=800), dict(grid='true'),
                                  dict(snap=1), dict(grid_size=True), dict(grid_size=3), dict(extra=True)])
def test_invalid_view_updates_leave_saved_preferences_unchanged(tmp_path, fields):
    path = tmp_path / 'settings.json'
    settings = AppSettings(path)
    settings.set_compound_editor_view(zoom='400%')
    before = path.read_bytes()
    assert settings.set_compound_editor_view(**fields)
    assert settings.compound_editor_view['zoom'] == '400%'
    assert path.read_bytes() == before


@pytest.mark.parametrize('stored', [None, [], {'zoom': 'invalid', 'grid': 'yes', 'snap': True, 'grid_size': 0}])
def test_malformed_preferences_fall_back_without_discarding_other_settings(tmp_path, stored):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps(dict(units='imperial', compound_editor_view=stored)), encoding='utf-8')
    settings = AppSettings(path)
    assert not settings.load_error and settings.units == 'imperial'
    assert settings.compound_editor_view == dict(zoom='FIT', grid=False, snap=isinstance(stored, dict), grid_size=8)


def test_failed_save_keeps_preferences_for_current_launch_and_reports_error(editor, tmp_path, monkeypatch):
    settings = AppSettings(tmp_path / 'settings.json')
    editor.shell.studio = SimpleNamespace(settings=settings)
    original_write = settings._write
    def fail():
        raise OSError('disk full')
    monkeypatch.setattr(settings, '_write', fail)
    editor.visual.toggle_grid()
    assert 'Could not save settings' in editor.status.cget('text')
    assert settings.compound_editor_view['grid']
    owner = editor.owner
    editor.close()
    reopened = owner._edit_compound()
    try:
        assert reopened.visual.grid.get()
        monkeypatch.setattr(settings, '_write', original_write)
        reopened.visual.set_grid_size(8)  # Unchanged controls can retry a failed save.
        assert not reopened.status.cget('text')
        assert AppSettings(settings.path).compound_editor_view['grid']
    finally:
        reopened.close()
