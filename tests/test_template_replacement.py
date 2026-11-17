"""Named template updates require a concrete confirmation and preserve old data."""

from copy import deepcopy
import os
from pathlib import Path

import pytest

from ax206_dashboard.canvas_library import CanvasLibrary, CanvasEntry
from tests.test_canvas_library import document
from tests.test_widget_styling import page_for


@pytest.fixture
def templates(tmp_path, monkeypatch):
    from ax206_dashboard import canvas_library
    folder = tmp_path / 'templates'
    monkeypatch.setattr(canvas_library, 'TEMPLATES', folder)
    return CanvasLibrary(tmp_path), folder


@pytest.mark.parametrize('name', ['My template', 'my TEMPLATE', '  My template  '])
def test_same_name_needs_explicit_replacement_even_with_new_uuid(templates, name):
    library, folder = templates
    original = library.save_template(document('My template'))
    before = original.path.read_bytes()
    with pytest.raises(FileExistsError):
        library.save_template(document(name))
    assert original.path.read_bytes() == before
    assert list(folder.glob('*.canvas.json')) == [original.path]


def test_confirmed_replacement_reuses_file_and_is_atomic(templates, monkeypatch):
    library, folder = templates
    original = library.save_template(document('My template'))
    changed = document('MY TEMPLATE')
    changed['widgets'][0]['label'] = 'NEW DESIGN'
    assert library.save_template(changed, original).path == original.path
    assert library.read(original)['widgets'][0]['label'] == 'NEW DESIGN'
    assert len(list(folder.glob('*.canvas.json'))) == 1
    before = original.path.read_bytes()
    def fail_replace(self, destination):
        raise OSError('replacement failed')
    monkeypatch.setattr(Path, 'replace', fail_replace)
    changed['widgets'][0]['label'] = 'FAILED DESIGN'
    with pytest.raises(OSError, match='replacement failed'):
        library.save_template(changed, library.entries(templates=True)[0])
    assert original.path.read_bytes() == before
    assert not list(folder.glob('*.tmp'))


def test_existing_duplicates_show_latest_once_without_deleting_older_versions(templates):
    library, folder = templates
    older = library.save_template(document('Essentials'))
    older_bytes = older.path.read_bytes()
    newer_path = folder / 'another-old-export.canvas.json'
    newer_doc = document('essentials')
    newer_doc['widgets'][0]['label'] = 'LATEST'
    import json
    newer_path.write_text(json.dumps(newer_doc), encoding='utf-8')
    os.utime(older.path, ns=(1_000_000_000, 1_000_000_000))
    os.utime(newer_path, ns=(2_000_000_000, 2_000_000_000))
    entries = library.entries(templates=True)
    assert len(entries) == 1 and entries[0].path == newer_path
    assert library.read(entries[0])['widgets'][0]['label'] == 'LATEST'
    changed = document('Essentials')
    changed['widgets'][0]['label'] = 'REPLACED'
    updated = library.save_template(changed, entries[0])
    assert updated.path == newer_path
    assert len(library.entries(templates=True)) == 1
    assert len(list(folder.glob('*.canvas.json'))) == 2
    assert older.path.read_bytes() == older_bytes
    assert library.read(updated)['widgets'][0]['label'] == 'REPLACED'


def test_overwrite_entry_cannot_target_other_template_or_user_file(templates, tmp_path):
    library, _folder = templates
    first = library.save_template(document('First'))
    second = library.save_template(document('Second'))
    user = library.save(document('First'))
    for target in (second, user, CanvasEntry(user.path, 'First', True)):
        before = target.path.read_bytes()
        with pytest.raises(ValueError):
            library.save_template(document('First'), target)
        assert target.path.read_bytes() == before
    with pytest.raises(ValueError, match='Templates cannot be overwritten'):
        library.save(document('First'), first)


@pytest.mark.parametrize('answer', [False, None, True])
def test_designer_confirms_same_name_and_preserves_canvas_state(tk_root, tmp_path, templates, monkeypatch, answer):
    from tkinter import simpledialog, messagebox
    library, folder = templates
    original = library.save_template(document('Essentials'))
    before_file = original.path.read_bytes()
    page = page_for(tk_root, tmp_path)
    page.widgets[0]['label'] = 'REPLACEMENT DESIGN'
    before = deepcopy(page.widgets)
    identity = (page.canvas_entry, page.canvas_name, page._saved_canvas_signature)
    monkeypatch.setattr(simpledialog, 'askstring', lambda *a, **k: ' essentials ')
    prompts, messages = [], []
    def confirm(*args, **kwargs):
        prompts.append((args, kwargs))
        return answer
    monkeypatch.setattr(messagebox, 'askyesno', confirm)
    monkeypatch.setattr(messagebox, 'showinfo', lambda *a, **k: messages.append(a))
    assert page.save_template() is bool(answer)
    assert len(prompts) == 1 and 'Essentials' in prompts[0][0][1]
    assert prompts[0][1]['default'] == 'no'
    assert len(list(folder.glob('*.canvas.json'))) == 1
    if answer:
        assert library.read(original)['widgets'][0]['label'] == 'REPLACEMENT DESIGN'
        assert messages[0][0] == 'Template replaced'
    else:
        assert original.path.read_bytes() == before_file and not messages
    assert page.widgets == before
    assert (page.canvas_entry, page.canvas_name, page._saved_canvas_signature) == identity


def test_new_name_does_not_prompt_for_overwrite(tk_root, tmp_path, templates, monkeypatch):
    from tkinter import simpledialog, messagebox
    library, _folder = templates
    page = page_for(tk_root, tmp_path)
    monkeypatch.setattr(simpledialog, 'askstring', lambda *a, **k: 'New starter')
    def unexpected(*args, **kwargs):
        pytest.fail('A new name must not ask to replace a template')
    monkeypatch.setattr(messagebox, 'askyesno', unexpected)
    monkeypatch.setattr(messagebox, 'showinfo', lambda *a, **k: None)
    assert page.save_template()
    assert library.entries(templates=True)[0].name == 'New starter'


def test_template_browser_lists_legacy_duplicate_name_once(tk_root, tmp_path, templates):
    import json
    from ax206_dashboard.canvas_browser import CanvasBrowser
    library, folder = templates
    older = library.save_template(document('Essentials'))
    latest_path = folder / 'legacy-copy.canvas.json'
    latest = document('Essentials')
    latest['widgets'][0]['label'] = 'MOST RECENT'
    latest_path.write_text(json.dumps(latest), encoding='utf-8')
    os.utime(older.path, ns=(1_000_000_000, 1_000_000_000))
    os.utime(latest_path, ns=(2_000_000_000, 2_000_000_000))
    page = page_for(tk_root, tmp_path)
    before = deepcopy(page.widgets)
    browser = CanvasBrowser(page, templates=True)
    try:
        assert browser.listbox.size() == 1
        assert browser.entry.path == latest_path
        assert browser.document['widgets'][0]['label'] == 'MOST RECENT'
        assert browser.caption.cget('text').endswith(' · TEMPLATE')
        assert page.widgets == before
        assert older.path.exists() and latest_path.exists()
    finally:
        browser.close()
