"""Edit and physical preview share one design workspace and device target."""

from copy import deepcopy
from types import SimpleNamespace

from ax206_dashboard.catalog import DisplayDesk, DisplayStore, SavedDisplay
from ax206_dashboard.desktop import DesktopRuntime
from ax206_dashboard.session import SessionStore
from ax206_dashboard.settings import AppSettings
from ax206_dashboard.shell import StudioWindow
from ax206_dashboard.studio import Studio


def make_window(root, tmp_path):
    for child in list(root.winfo_children()):
        child.destroy()
    store = DisplayStore(tmp_path / 'displays.json')
    store.displays = [SavedDisplay('Left', 'left'), SavedDisplay('Right', 'right')]
    settings = AppSettings(tmp_path / 'settings.json')
    settings.set_general(library_folder=str(tmp_path / 'library'))
    studio = Studio(DisplayDesk(store, lambda: []), settings)
    return StudioWindow(root, studio)


def test_workspace_switch_keeps_design_target_zoom_and_blocks_editing(tk_root, tmp_path):
    window = make_window(tk_root, tmp_path)
    try:
        assert 'preview' not in window._nav
        assert 'preview' not in window._pages
        assert 'mosaic' in window._pages
        assert window.mosaic_page is not None
        window._nav['mosaic'][2].invoke()
        assert window._page == 'mosaic'
        assert window._title.cget('text') == 'MOSAIC'
        window.show('designer')
        page = window.designer_page
        page.widgets[0]['label'] = 'MY CURRENT DESIGN'
        page.selected = 'w3'
        page.zoom = 150
        window.target_name.set('Right')
        before = deepcopy(page.widgets)
        widgets = page.widgets
        page.preview_button.invoke()
        assert window._page == 'designer'
        assert window.workspace_mode == 'preview'
        assert window._title.cget('text') == 'DESIGNER'
        assert window.preview_name is window.target_name
        assert window.preview_name.get() == 'Right'
        assert page.edit_tools.winfo_manager() == ''
        assert window.preview_page._size()[:2] == (720, 480)
        assert window.preview_page.canvas.find_withtag('art')
        assert page._on_delete() is None
        assert page.widgets == before
        page._step_zoom(1)
        assert window.preview_page._size()[:2] == (960, 640)
        window.preview_page._pick('Left')
        assert window.target_name.get() == 'Left'
        page.mode_buttons['edit'].invoke()
        assert window.workspace_mode == 'edit'
        assert page.edit_tools.winfo_manager() == 'pack'
        assert page.widgets is widgets
        assert page.widgets == before
        assert page.selected == 'w3'
        assert page.zoom == 200
        assert window.target_name.get() == 'Left'
    finally:
        window._close_engine()


def test_shared_push_and_update_status_work_in_both_modes(tk_root, tmp_path):
    window = make_window(tk_root, tmp_path)
    original = window.live_dashboards
    pushes = []
    targets = {}
    def start(name, widgets):
        pushes.append((name, deepcopy(widgets)))
        targets[name] = deepcopy(widgets)
    window.live_dashboards = SimpleNamespace(targets=targets, start=start, stop=targets.clear, tick=lambda fields: [])
    try:
        window.target_name.set('Left')
        for mode in ('edit', 'preview'):
            window.set_workspace_mode(mode)
            window.designer_page.push_button.invoke()
            window._poll_live()
            assert window.designer_page.live_status.cget('text') == 'LIVE · Left'
            assert pushes[-1] == ('Left', window.designer_page.widgets)
        window._stop_live()
        window._poll_live()
        assert window.designer_page.live_status.cget('text') == 'UPDATES STOPPED'
    finally:
        original.close()


def test_session_restores_workspace_mode_and_migrates_old_preview_page(tk_root, tmp_path):
    window = make_window(tk_root, tmp_path)
    runtime = DesktopRuntime(window)
    runtime.store = SessionStore(tmp_path / 'library')
    try:
        window.target_name.set('Right')
        window.show('preview')
        window.designer_page.zoom = 150
        window.designer_page.add_buttons['net-io'].invoke()
        runtime.save()
        window.set_workspace_mode('edit')
        window.target_name.set('Left')
        runtime.restore()
        assert window.workspace_mode == 'preview'
        assert window.target_name.get() == 'Right'
        assert window.designer_page.zoom == 150
        assert window.designer_page.widgets[-1]['secondary_source'] == 'NET UP'
        legacy = runtime.snapshot()
        legacy.pop('workspace_mode')
        legacy['page'] = 'preview'
        legacy['preview'] = 'Left'
        runtime.store.save(legacy)
        window.set_workspace_mode('edit')
        runtime.restore()
        assert window._page == 'designer'
        assert window.workspace_mode == 'preview'
        assert window.target_name.get() == 'Right'
    finally:
        window._close_engine()
