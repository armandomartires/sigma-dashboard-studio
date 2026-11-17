"""Previewing does not replace the current design; Load is explicit."""

from copy import deepcopy
import json

from ax206_dashboard.canvas_browser import CanvasBrowser
from tests.test_workspace import make_window
from tests.test_canvas_library import document


def test_browser_previews_before_loading_and_keeps_target_and_streams(tk_root, tmp_path, monkeypatch):
    window = make_window(tk_root, tmp_path)
    browser = None
    try:
        page = window.designer_page
        library = page.canvas_library()
        entry = library.save(document('Saved layout'))
        saved = library.read(entry)
        saved['widgets'][0]['label'] = 'SAVED VERSION'
        library.save(saved, entry)
        window.target_name.set('Right')
        window.set_workspace_mode('preview')
        before = deepcopy(page.widgets)
        targets = deepcopy(window.live_dashboards.targets)
        browser = CanvasBrowser(page)
        assert browser.entry == entry
        assert browser.document['widgets'][0]['label'] == 'SAVED VERSION'
        assert browser.photo.width() == 480 and browser.photo.height() == 320
        assert page.widgets == before
        assert window.workspace_mode == 'preview'
        assert browser.load_button.cget('state') == 'normal'
        browser.load()
        assert not browser.window.winfo_exists()
        assert page.widgets[0]['label'] == 'SAVED VERSION'
        assert page.zoom == 150 and page.grid.get() is False
        assert window.workspace_mode == 'edit'
        assert window.target_name.get() == 'Right'
        assert window.live_dashboards.targets == targets
        assert page.canvas_entry == entry
    finally:
        if browser is not None and browser.window.winfo_exists():
            browser.close()
        window._close_engine()


def test_unsaved_prompt_cancel_discard_save_and_template_copy(tk_root, tmp_path, monkeypatch):
    from tkinter import messagebox, simpledialog
    window = make_window(tk_root, tmp_path)
    try:
        page = window.designer_page
        library = page.canvas_library()
        template = library.entries(templates=True)[0]
        original = template.path.read_bytes()
        page.widgets[0]['label'] = 'UNSAVED WORK'
        before = deepcopy(page.widgets)
        monkeypatch.setattr(messagebox, 'askyesnocancel', lambda *a, **k: None)
        assert page.load_canvas(template, library.read(template)) is False
        assert page.widgets == before
        monkeypatch.setattr(messagebox, 'askyesnocancel', lambda *a, **k: True)
        monkeypatch.setattr(simpledialog, 'askstring', lambda *a, **k: None)
        assert page.load_canvas(template, library.read(template)) is False
        assert page.widgets == before
        monkeypatch.setattr(simpledialog, 'askstring', lambda *a, **k: 'My previous work')
        assert page.load_canvas(template, library.read(template)) is True
        assert not page.history.undo and not page.history.redo
        previous = next(item for item in library.entries() if item.name == 'My previous work')
        assert library.read(previous)['widgets'][0]['label'] == 'UNSAVED WORK'
        assert page.canvas_entry is None
        page.widgets[0]['label'] = 'EDITED TEMPLATE'
        monkeypatch.setattr(simpledialog, 'askstring', lambda *a, **k: 'My template copy')
        assert page.save_canvas()
        assert template.path.read_bytes() == original
        assert page.canvas_entry.path.parent == library.saved
        copy_path = page.canvas_entry.path
        page.widgets[0]['label'] = 'SECOND EDIT'
        assert page.save_canvas()
        assert page.canvas_entry.path == copy_path
        assert library.read(page.canvas_entry)['widgets'][0]['label'] == 'SECOND EDIT'
        page.widgets[0]['label'] = 'DISCARD THIS'
        monkeypatch.setattr(messagebox, 'askyesnocancel', lambda *a, **k: False)
        assert page.load_canvas(template, library.read(template))
        assert page.widgets[0]['label'] != 'DISCARD THIS'
    finally:
        window._close_engine()


def test_sensor_changes_do_not_make_canvas_dirty_and_failed_save_keeps_editor(tk_root, tmp_path, monkeypatch):
    from tkinter import messagebox, simpledialog
    window = make_window(tk_root, tmp_path)
    try:
        page = window.designer_page
        signature = page._canvas_signature()
        page.apply_sensor_values({'CPU LOAD %': '83'}, {'CPU LOAD %': [1, 83]})
        assert page._canvas_signature() == signature
        page.widgets[0]['label'] = 'KEEP ME'
        before = deepcopy(page.widgets)
        monkeypatch.setattr(simpledialog, 'askstring', lambda *a, **k: 'Save failure')
        errors = []
        monkeypatch.setattr(messagebox, 'showerror', lambda *a, **k: errors.append(a))
        from ax206_dashboard.canvas_library import CanvasLibrary
        def failure(*args):
            raise OSError('read-only library')
        monkeypatch.setattr(CanvasLibrary, 'save', failure)
        assert not page.save_canvas()
        assert errors
        assert page.widgets == before
        assert page.canvas_entry is None
    finally:
        window._close_engine()


def test_session_retains_saved_file_and_unsaved_edits(tk_root, tmp_path, monkeypatch):
    from tkinter import simpledialog
    from ax206_dashboard.desktop import DesktopRuntime
    from ax206_dashboard.session import SessionStore
    window = make_window(tk_root, tmp_path)
    try:
        page = window.designer_page
        monkeypatch.setattr(simpledialog, 'askstring', lambda *a, **k: 'My persistent canvas')
        page.grid.set(False)
        assert page.save_canvas()
        entry = page.canvas_entry
        page.widgets[0]['label'] = 'UNSAVED AFTER SAVE'
        runtime = DesktopRuntime(window)
        runtime.store = SessionStore(tmp_path / 'library')
        runtime.save()
        page.canvas_name = 'Other'
        page.canvas_entry = None
        page.grid.set(True)
        runtime.restore()
        assert page.canvas_name == 'My persistent canvas'
        assert page.canvas_entry == entry
        assert page.grid.get() is False
        assert page.widgets[0]['label'] == 'UNSAVED AFTER SAVE'
        assert page._canvas_signature() != page._saved_canvas_signature
        assert page.save_canvas()
        assert page.canvas_entry == entry
        assert page.canvas_library().read(entry)['widgets'][0]['label'] == 'UNSAVED AFTER SAVE'
    finally:
        window._close_engine()


def test_temporary_template_button_keeps_canvas_and_separates_toolbar_actions(tk_root, tmp_path, monkeypatch):
    from tkinter import simpledialog, messagebox
    from ax206_dashboard import canvas_library
    monkeypatch.setattr(canvas_library, 'TEMPLATES', tmp_path / 'templates')
    window = make_window(tk_root, tmp_path)
    try:
        page = window.designer_page
        assert page.save_button.master is page.templates_button.master
        assert page.push_button.master is not page.save_button.master
        assert page.mode_buttons['edit'].master is page.preview_button.master
        assert page.zoom_label.master.master.master is window.designer_lcd.master
        before = deepcopy(page.widgets)
        name, baseline = page.canvas_name, page._saved_canvas_signature
        monkeypatch.setattr(simpledialog, 'askstring', lambda *a, **k: 'My starter')
        messages = []
        monkeypatch.setattr(messagebox, 'showinfo', lambda *a, **k: messages.append(a))
        page.save_template_button.invoke()
        entries = page.canvas_library().entries(templates=True)
        assert len(entries) == 1 and entries[0].name == 'My starter'
        assert page.canvas_library().read(entries[0])['widgets'] == canvas_library.canvas_document(page.canvas_document())['widgets']
        assert page.widgets == before
        assert page.canvas_name == name and page._saved_canvas_signature == baseline
        assert messages
        monkeypatch.setattr(simpledialog, 'askstring', lambda *a, **k: None)
        assert page.save_template() is False
        assert len(page.canvas_library().entries(templates=True)) == 1
    finally:
        window._close_engine()
