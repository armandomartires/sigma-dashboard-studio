"""Recursive compounds keep bounded trees, local drafts and independent bindings."""

from copy import deepcopy

import pytest

from ax206_dashboard.compound import make_compound, leaves, refresh_compounds
from ax206_dashboard.session import clean_widgets
from ax206_dashboard.render import render_dashboard
from tests.test_compound_widgets import sample
from tests.test_widget_styling import page_for, enter


def nested(levels=2):
    widget = sample()
    for level in range(1, levels):
        # Deliberately construct raw input: also exercises invalid-file validation.
        parent = sample()
        parent.update(id=f'level-{level}', label=f'Level {level}')
        widget.update(x=0, y=0)
        parent['compound']['children'] = [widget]
        widget = parent
    return widget


def test_recursive_validation_and_live_bindings():
    widget = clean_widgets([nested(4)])[0]
    assert len(list(leaves([widget]))) == 2
    refresh_compounds([widget], {'CPU TEMP °C': '48'}, {'CPU TEMP °C': [46, 48]})
    cpu, weather = list(leaves([widget]))
    assert cpu['value'] == '48' and cpu['history'] == [46, 48]
    assert weather['value'] == '—'


def test_wrapping_compounds_preserves_pixels_and_originals():
    widget = nested(2)
    before = deepcopy(widget)
    wrapper = make_compound([widget], 'outer')
    assert render_dashboard([wrapper]) == render_dashboard([widget])
    assert widget == before


def test_depth_cycles_and_recursive_total_are_bounded():
    with pytest.raises(ValueError):
        clean_widgets([nested(5)])
    cycle = sample()
    cycle['compound']['children'] = [cycle]
    with pytest.raises(ValueError):
        clean_widgets([cycle])
    with pytest.raises(ValueError):
        make_compound([cycle], 'cycle')
    branch = nested(2)
    branch['compound']['children'] = [dict(sample(), id=f'e{i}') for i in range(32)]
    with pytest.raises(ValueError, match='1024'):
        clean_widgets([dict(deepcopy(branch), id=f'root{i}') for i in range(16)])


def test_total_budget_includes_every_container_and_accepts_exact_limit():
    leaf = next(leaves([sample()]))
    branch = sample()
    branch['compound']['children'] = [dict(leaf, id=f'e{i}') for i in range(32)]
    widgets = [dict(deepcopy(branch), id=f'root{i}') for i in range(31)]
    widgets.append(dict(leaf, id='last'))
    assert len(clean_widgets(widgets)) == 32  # 31 * (1 + 32) + 1 = 1024
    with pytest.raises(ValueError, match='1024'):
        make_compound(widgets, 'extra-container')


@pytest.mark.parametrize('levels', [1, 2, 3, 4])
def test_supported_depth_roundtrips_and_strips_live_fields(levels, tmp_path):
    from ax206_dashboard.compound import WidgetLibrary
    from ax206_dashboard.canvas_library import CanvasLibrary
    from ax206_dashboard.session import SessionStore
    widget = nested(levels)
    cpu = next(leaves([widget]))
    cpu.update(history=[1, 2], network_name='live', weather_status='READING')
    cpu['style'] = dict(version=1, align='right', elements={'value': dict(autofit=False, font=dict(mode='px', size=22))})
    expected = clean_widgets([widget])
    presets = WidgetLibrary(tmp_path)
    assert presets.read(presets.save('Nested', widget))[1] == expected[0]
    canvases = CanvasLibrary(tmp_path)
    entry = canvases.save(dict(format='ax206-canvas', version=1, name='Nested', size=[480, 320], widgets=[widget]))
    assert canvases.read(entry)['widgets'] == expected
    session = SessionStore(tmp_path)
    session.save(dict(version=1, zoom=100, widgets=[widget], active={'Left': [widget]}))
    assert session.load()['active']['Left'] == expected
    saved = next(leaves(expected))
    assert not {'history', 'network_name', 'weather_status'} & saved.keys()
    assert saved['style'] == cpu['style']


def nested_editor(tk_root, tmp_path, levels=2):
    page = page_for(tk_root, tmp_path)
    page.widgets = [nested(levels)]
    page._choose({page.widgets[0]['id']}, page.widgets[0]['id'])
    page.history.reset()
    page._redraw()
    return page, page._edit_compound()


def test_child_apply_is_parent_draft_edit_and_outer_cancel_discards_it(tk_root, tmp_path):
    page, editor = nested_editor(tk_root, tmp_path)
    original = deepcopy(page.widgets)
    try:
        child = editor.edit_contents()
        assert child.parent_editor is editor and child.depth == 2
        assert child.window.grab_current() == child.window
        assert not editor._can_edit() and not editor.apply()
        enter(child.entries['label'], 'Changed CPU')
        child.commit('label')
        assert child.apply()
        assert editor.window.grab_current() == editor.window
        assert page.widgets == original
        assert next(leaves([editor.draft]))['label'] == 'Changed CPU'
        assert len(editor.history.undo) == 1
        editor.undo()
        assert next(leaves([editor.draft]))['label'] != 'Changed CPU'
        editor.redo()
        assert next(leaves([editor.draft]))['label'] == 'Changed CPU'
    finally:
        editor.close()
    assert page.widgets == original and not page.history.undo


def test_nested_drag_resize_alignment_apply_and_main_undo(tk_root, tmp_path):
    from tests.test_compound_visual_editor import drag
    page, editor = nested_editor(tk_root, tmp_path)
    original = deepcopy(page.widgets)
    try:
        child = editor.edit_contents()
        drag(child, (40, 40), (50, 40))
        assert child.widgets[0]['x'] == 10
        drag(child, (150, 72), (135, 65))
        assert child.widgets[0]['w'] == 125
        child.visual.align('right')
        assert child.widgets[0]['x'] == 288 - 125
        assert child.apply() and editor.apply()
        assert len(page.history.undo) == 1
        assert next(leaves(page.widgets))['w'] == 125
        page.undo()
        assert page.widgets == original
        page.redo()
        assert next(leaves(page.widgets))['w'] == 125
    finally:
        editor.close()


def test_new_child_cancel_apply_wrap_and_preserve_container_controls(tk_root, tmp_path):
    page, editor = nested_editor(tk_root, tmp_path)
    try:
        before = deepcopy(editor.widgets)
        child = editor.new_compound()
        child.add_text()
        child.close()
        assert editor.widgets == before
        child = editor.new_compound()
        child.add_text()
        assert child.apply()
        assert len(editor.widgets) == 2
        assert editor._selected_widget()['kind'] == 'COMPOUND'
        assert str(editor.kind_menu.cget('state')) == 'disabled'
        assert str(editor.entries['value'].cget('state')) == 'disabled'
        selected = deepcopy(editor._selected_widget())
        editor.bind_source()
        editor.unbind_source()
        editor.set_kind('TEXT')
        assert editor._selected_widget() == selected
        editor._choose({item['id'] for item in editor.widgets})
        group = editor.combine()
        assert group and len(group['compound']['children']) == 2
        assert editor.apply()
        assert len(list(leaves(page.widgets))) == 3
    finally:
        editor.close()


def test_nested_limits_reject_edits_atomically_and_close_all_dialogs(tk_root, tmp_path):
    page, editor = nested_editor(tk_root, tmp_path, 4)
    before = deepcopy(editor.widgets)
    try:
        assert editor.combine() is False
        assert editor.widgets == before
        child = editor.edit_contents().edit_contents().edit_contents()
        assert child.depth == 4
        assert str(child.nesting_buttons['NEW COMPOUND'].cget('state')) == 'disabled'
        assert child.new_compound() is None
        previous = deepcopy(child.widgets)
        assert child._insert_compound(sample()) is False
        assert child.widgets == previous
        windows = [child.window, child.parent_editor.window, child.parent_editor.parent_editor.window]
        editor.close()
        assert all(not window.winfo_exists() for window in windows)
    finally:
        editor.close()


def test_saved_nested_instances_have_fresh_navigation_identities(tk_root, tmp_path):
    page, editor = nested_editor(tk_root, tmp_path)
    try:
        saved = deepcopy(editor.draft)
        page.widget_library().save('Nested', saved)
        browser = editor.add_saved()
        browser.add()
        assert not browser.window.winfo_exists()
        assert editor.window.grab_current() == editor.window
        inserted = editor._selected_widget()
        assert inserted['editor_id'] != saved['editor_id']
        assert inserted['compound']['children'][0]['editor_id'] != saved['compound']['children'][0]['editor_id']
        next(leaves([inserted]))['label'] = 'Independent'
        assert next(leaves([saved]))['label'] != 'Independent'
        first = page._insert_compound(saved)
        second = page._insert_compound(saved)
        assert first['compound']['children'][0]['editor_id'] != second['compound']['children'][0]['editor_id']
    finally:
        editor.close()


def test_deep_live_history_signatures_and_plugin_isolation():
    from ax206_dashboard.desktop import DesktopRuntime
    from ax206_dashboard.editor_history import EditorHistory
    widget = nested(4)
    cpu, weather = list(leaves([widget]))
    cpu.update(plugin='one', source='LOAD')
    weather.update(plugin='two', source='LOAD')
    document = dict(widgets=[widget], active={'Left': [deepcopy(widget)]})
    signature = DesktopRuntime.signature(document)
    history = EditorHistory()
    history.remember([widget], set(), None)
    rows = {'one': {'LOAD': dict(value='0', history=[0], number=0)},
            'two': {'LOAD': dict(value='82', history=[82], number=82)}}
    refresh_compounds([widget], {}, qualified=rows)
    assert [leaf['value'] for leaf in leaves([widget])] == ['0', '82']
    history.remember([widget], set(), None)
    assert not history.undo and DesktopRuntime.signature(document) == signature
    del rows['two']
    refresh_compounds([widget], {}, qualified=rows)
    assert weather['value'] == '—' and weather['history'] == [] and cpu['value'] == '0'
    cpu['label'] = 'Changed'
    history.remember([widget], set(), None)
    assert history.undo and DesktopRuntime.signature(document) != signature


def test_child_pan_restores_independently_and_double_click_opens_contents(tk_root, tmp_path):
    from tests.test_compound_visual_editor import event
    page, editor = nested_editor(tk_root, tmp_path)
    try:
        editor.visual.set_zoom('400%')
        parent_key = editor.visual.pan_key
        editor.visual.open_contents(event(editor, 30, 30))
        child = editor.child_editor
        assert child.visual.pan_key != parent_key
        child.visual.set_zoom('400%')
        child.visual.scroll('x', 'moveto', 1)
        center = child.visual.center
        child.close()
        reopened = editor.edit_contents()
        assert reopened.visual.center == pytest.approx(center)
        assert not reopened.history.undo
    finally:
        editor.close()


def test_deep_weather_and_network_context_refresh_and_clear():
    widget = nested(4)
    graph, weather = list(leaves([widget]))
    prefix = '/NET/INTERFACE/adapter-guid'
    graph.update(kind='SPARKLINE', source=prefix + '/IN', secondary_source=prefix + '/OUT')
    rows = {'system-monitor': {
        prefix + '/IN': dict(value='2', history=[1, 2], number=2),
        prefix + '/OUT': dict(value='3', history=[2, 3], number=3),
        prefix + '/IP': dict(value='192.0.2.1', history=[], number=None)}}
    state = dict(status='READING', number=12.5, location=dict(name='Paris', country='France'), updated='now')
    refresh_compounds([widget], {}, qualified=rows, network={prefix: ('Ethernet', 'old')}, weather=state)
    assert graph['network_name'] == 'Ethernet' and graph['network_address'] == '192.0.2.1'
    assert graph['history'] == [1, 2] and graph['secondary_history'] == [2, 3]
    assert weather['value'] == '12.5' and weather['weather_live_location'] == 'Paris'
    refresh_compounds([widget], {}, qualified={}, network={}, weather=dict(status='ERROR'))
    assert not graph['history'] and not graph['secondary_history'] and weather['value'] == '—'


def test_main_designer_can_wrap_existing_compound_and_undo(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    page.widgets = [nested(2)]
    page._choose({page.widgets[0]['id']}, page.widgets[0]['id'])
    page.history.reset()
    page._redraw()
    original = deepcopy(page.widgets)
    assert str(page.compound_button.cget('state')) == 'normal'
    wrapper = page._make_compound()
    assert wrapper['compound']['children'][0]['kind'] == 'COMPOUND'
    assert render_dashboard([wrapper]) == render_dashboard(original)
    page.undo()
    assert page.widgets == original
