"""Saved canvases round-trip; bundled templates remain unchanged."""

import json
from pathlib import Path

import pytest

from ax206_dashboard.canvas_library import CanvasLibrary, CanvasEntry, TEMPLATES, canvas_document
from ax206_dashboard.dashboard_art import default_widgets


def document(name='My canvas'):
    return canvas_document({'format': 'ax206-canvas', 'version': 1, 'name': name, 'size': [480, 320],
                            'widgets': default_widgets(), 'selected': 'w3', 'zoom': 150, 'grid': False, 'snap': True})


def test_saved_canvas_round_trip_overwrite_and_save_as(tmp_path):
    library = CanvasLibrary(tmp_path)
    data = document()
    data['widgets'][0]['history'] = [1, 2, 3]
    entry = library.save(data)
    assert entry.path.parent == tmp_path / 'canvases'
    loaded = library.read(entry)
    assert loaded == document()
    assert loaded['selected'] == 'w3'
    assert loaded['zoom'] == 150 and loaded['grid'] is False
    loaded['widgets'][0]['label'] = 'CHANGED'
    assert library.read(entry)['widgets'][0]['label'] == 'CPU LOAD'
    assert library.save(loaded, entry).path == entry.path
    copy = library.save(loaded)
    assert copy.path != entry.path
    assert len(library.entries()) == 2
    assert library.read(entry)['widgets'][0]['label'] == 'CHANGED'


def test_templates_are_real_files_load_as_copies_and_cannot_be_saved_over(tmp_path):
    library = CanvasLibrary(tmp_path)
    entries = library.entries(templates=True)
    assert len(entries) >= 3
    assert {entry.name for entry in entries} >= {'Essentials', 'System overview', 'Load history'}
    for entry in entries:
        before = entry.path.read_bytes()
        data = library.read(entry)
        assert data['widgets']
        # Templates may combine sources; loading must preserve each binding.
        expected = json.loads(before)['widgets']
        assert [(widget['plugin'], widget['source']) for widget in data['widgets']] == [
            (widget.get('plugin', ''), widget.get('source', '')) for widget in expected]
        data['widgets'][0]['label'] = 'MY VERSION'
        with pytest.raises(ValueError, match='Templates cannot be overwritten'):
            library.save(data, entry)
        # The path check also protects a template with a forged mutable flag.
        with pytest.raises(ValueError, match='Templates cannot be overwritten'):
            library.save(data, CanvasEntry(entry.path, entry.name, False))
        saved = library.save(data)
        assert library.read(saved)['widgets'][0]['label'] == 'MY VERSION'
        assert entry.path.read_bytes() == before
        assert library.read(entry)['widgets'][0]['label'] != 'MY VERSION'


def test_invalid_files_are_skipped_and_failed_save_preserves_previous_file(tmp_path, monkeypatch):
    library = CanvasLibrary(tmp_path)
    entry = library.save(document())
    before = entry.path.read_bytes()
    (library.saved / 'broken.canvas.json').write_text('{broken', encoding='utf-8')
    assert library.entries() == [entry]
    assert len(library.errors) == 1
    def failure(self, other):
        raise OSError('replace failed')
    monkeypatch.setattr(Path, 'replace', failure)
    changed = document()
    changed['widgets'][0]['label'] = 'NEW'
    with pytest.raises(OSError):
        library.save(changed, entry)
    assert entry.path.read_bytes() == before


def test_overlay_canvas_dimensions_and_coordinates_round_trip(tmp_path):
    library = CanvasLibrary(tmp_path)
    data = document('Lift dashboard')
    data['size'] = [517, 1440]
    data['zoom'] = 50
    data['widgets'][0]['y'] = 1200
    loaded = library.read(library.save(data))
    assert loaded['size'] == [517, 1440]
    assert loaded['zoom'] == 50
    assert loaded['widgets'][0]['y'] == 1200


@pytest.mark.parametrize('field,value', [('version', 2), ('size', [0, 480]), ('widgets', [{}]), ('grid', 'yes')])
def test_invalid_canvas_is_rejected_without_writing(tmp_path, field, value):
    data = document()
    data[field] = value
    with pytest.raises(ValueError):
        CanvasLibrary(tmp_path).save(data)
    assert not (tmp_path / 'canvases').exists()


def test_development_template_export_rejects_unconfirmed_replacement(tmp_path, monkeypatch):
    from ax206_dashboard import canvas_library
    from types import SimpleNamespace
    folder = tmp_path / 'bundled'
    monkeypatch.setattr(canvas_library, 'TEMPLATES', folder)
    monkeypatch.setattr(canvas_library.uuid, 'uuid4', lambda: SimpleNamespace(hex='0123456789ab'))
    library = CanvasLibrary(tmp_path)
    entry = library.save_template(document('New template'))
    assert entry.template and entry.path.parent == folder
    before = entry.path.read_bytes()
    assert library.entries(templates=True) == [entry]
    changed = document('New template')
    changed['widgets'][0]['label'] = 'DO NOT OVERWRITE'
    with pytest.raises(FileExistsError):
        library.save_template(changed)
    assert entry.path.read_bytes() == before
    assert not list(folder.glob('*.tmp'))
    assert not library.saved.exists()


def test_network_secondary_source_survives_canvas_save_load(tmp_path):
    library = CanvasLibrary(tmp_path)
    data = document()
    data['widgets'][4].update(secondary_source='NET UP', secondary_history=[1, 2], secondary_value='2.0')
    loaded = library.read(library.save(data))['widgets'][4]
    assert loaded['secondary_source'] == 'NET UP'
    assert 'secondary_history' not in loaded and 'secondary_value' not in loaded
    data['widgets'][4]['secondary_source'] = 123
    with pytest.raises(ValueError, match='secondary widget source'):
        library.save(data)
