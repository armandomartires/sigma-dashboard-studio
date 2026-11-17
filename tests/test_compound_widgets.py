"""Compound presentation, independent bindings and real persistence boundaries."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from ax206_dashboard.compound import make_compound, refresh_compounds, WidgetLibrary
from ax206_dashboard.dashboard_art import default_widgets, paint_single
from ax206_dashboard.render import render_dashboard
from ax206_dashboard.session import clean_widgets, SessionStore
from ax206_dashboard.canvas_library import CanvasLibrary
from ax206_dashboard.editor_history import EditorHistory
from tests.test_widget_autofit import RecordingCanvas, widget_for
from tests.test_widget_styling import page_for, enter


def sample():
    cpu = dict(default_widgets()[2], x=0, y=0, w=140, h=72, plugin='system-monitor', source='CPU TEMP °C')
    weather = dict(cpu, id='weather', x=148, source='OUTDOOR °C', plugin='weather', label='OUTDOOR')
    return make_compound([cpu, weather], 'compound-1', 'CPU + Weather')


def test_combining_widgets_keeps_original_pixels_and_bindings():
    widgets = [default_widgets()[2], default_widgets()[7]]
    before = deepcopy(widgets)
    compound = make_compound(widgets, 'c1')
    assert render_dashboard(widgets) == render_dashboard([compound])
    assert widgets == before
    assert [child['source'] for child in compound['compound']['children']] == [item['source'] for item in widgets]
    assert all(child['plugin'] == 'system-monitor' for child in compound['compound']['children'])


def test_resize_scales_child_geometry_and_explicit_fonts_together():
    child = widget_for('READOUT', value='42', size=20, w=120, h=60, x=0, y=0)
    compound = make_compound([child], 'c1')
    def font_size():
        canvas = RecordingCanvas()
        paint_single(canvas, 0, 0, 480, 320, [compound])
        return next(options['font'][1] for coords, options in canvas.text if 'widget-value' in options.get('tags', ()))
    assert font_size() == 20
    compound.update(w=240, h=120)
    assert font_size() == 40


def test_same_and_different_plugins_are_independent_even_when_source_names_match():
    children = [dict(default_widgets()[2], id=str(i), plugin=plugin, source=source, x=i*80, y=0, w=72, h=64)
                for i, (plugin, source) in enumerate((('one', 'LOAD'), ('one', 'TEMP'), ('two', 'LOAD')))]
    compound = make_compound(children, 'c1')
    rows = {'one': {'LOAD': dict(value='0', history=[0], number=0), 'TEMP': dict(value='45', history=[45], number=45)},
            'two': {'LOAD': dict(value='81', history=[81], number=81)}}
    refresh_compounds([compound], {}, qualified=rows)
    parts = compound['compound']['children']
    assert [part['value'] for part in parts] == ['0', '45', '81']
    del rows['two']
    refresh_compounds([compound], {}, qualified=rows)
    assert [part['value'] for part in parts] == ['0', '45', '—']
    assert parts[2]['history'] == []


def test_weather_context_and_missing_readings_affect_only_bound_element():
    compound = sample()
    state = dict(status='READING', number=12.5, location=dict(name='Paris', country='France'), updated='now')
    refresh_compounds([compound], {'CPU TEMP °C': '48'}, {'CPU TEMP °C': [45, 48]}, weather=state)
    cpu, weather = compound['compound']['children']
    assert cpu['value'] == '48' and cpu['history'] == [45, 48]
    assert weather['value'] == '12.5' and weather['weather_live_location'] == 'Paris'
    refresh_compounds([compound], {'CPU TEMP °C': '49'}, weather=dict(status='ERROR'))
    assert cpu['value'] == '49' and weather['value'] == '—'


@pytest.mark.parametrize('bad', ['version', 'bounds', 'size', 'duplicate_ids', 'depth', 'too_many', 'root_binding'])
def test_malformed_compounds_are_rejected(bad):
    widget = sample()
    spec = widget['compound']
    if bad == 'version': spec['version'] = 2
    elif bad == 'bounds': spec['children'][0]['x'] = -1
    elif bad == 'size': spec['size'][0] = True
    elif bad == 'duplicate_ids': spec['children'][1]['id'] = spec['children'][0]['id']
    elif bad == 'depth':
        from tests.test_nested_compounds import nested
        spec['children'] = [nested(4)]
    elif bad == 'too_many': spec['children'] = [dict(spec['children'][0], id=f'e{i}') for i in range(33)]
    elif bad == 'root_binding': widget['source'] = 'CPU LOAD %'
    with pytest.raises(ValueError):
        clean_widgets([widget])


def test_canvas_session_and_widget_library_keep_children_and_strip_live_metadata(tmp_path):
    widget = sample()
    child = widget['compound']['children'][0]
    child.update(history=[1, 2], weather_live_location='discard', value='48')
    child['style'] = dict(version=1, align='right', elements={'value': dict(autofit=False, font=dict(mode='px', size=24))})
    expected = clean_widgets([widget])[0]
    child_saved = expected['compound']['children'][0]
    assert 'history' not in child_saved and 'weather_live_location' not in child_saved
    assert child_saved['style'] == child['style']
    library = CanvasLibrary(tmp_path)
    document = dict(format='ax206-canvas', version=1, name='Compound', size=[480, 320], widgets=[widget])
    assert library.read(library.save(document))['widgets'][0] == expected
    store = SessionStore(tmp_path)
    store.save(dict(version=1, widgets=[widget], active={'Left': [widget]}, zoom=100))
    assert store.load()['active']['Left'][0] == expected
    presets = WidgetLibrary(tmp_path)
    entry = presets.save('My widget', widget)
    _, saved = presets.read(entry)
    assert saved == expected
    with pytest.raises(FileExistsError):
        presets.save('my WIDGET', widget)
    widget['compound']['children'][0]['label'] = 'UPDATED'
    presets.save('My widget', widget, entry)
    assert len(presets.entries()) == 1 and presets.read(entry)[1]['compound']['children'][0]['label'] == 'UPDATED'
    assert WidgetLibrary(tmp_path / 'different-library').entries() == []


def test_history_ignores_nested_samples_but_keeps_static_text_and_style_edits():
    widget = sample()
    history = EditorHistory()
    history.remember([widget], {'compound-1'}, 'compound-1')
    child = widget['compound']['children'][0]
    child.update(value='72', history=[1, 72], history_max=100, network_name='new name')
    history.remember([widget], {'compound-1'}, 'compound-1')
    assert not history.undo
    child['label'] = 'Changed'
    history.remember([widget], {'compound-1'}, 'compound-1')
    assert len(history.undo) == 1
    restored, _, _ = history.step()
    assert restored[0]['compound']['children'][0]['label'] != 'Changed'


def test_session_autosave_signature_ignores_nested_live_values():
    from ax206_dashboard.desktop import DesktopRuntime
    document = dict(widgets=[sample()], active={'Left': [sample()]})
    baseline = DesktopRuntime.signature(document)
    for widgets in (document['widgets'], document['active']['Left']):
        widgets[0]['compound']['children'][0].update(value='72', history=[1, 72])
    assert DesktopRuntime.signature(document) == baseline
    document['widgets'][0]['compound']['children'][0]['label'] = 'Layout edit'
    assert DesktopRuntime.signature(document) != baseline


def test_designer_combine_history_and_editor_apply_cancel(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    page._choose({'w1', 'w3'}, 'w1')
    page._redraw()
    compound = page._make_compound()
    assert len(page.widgets) == 7 and compound['kind'] == 'COMPOUND'
    assert page.source_menu.cget('state') == 'disabled'
    assert page.compound_actions.winfo_manager() == 'pack'
    page.apply_sensor_values({'CPU LOAD %': '31', 'CPU TEMP °C': '48'})
    assert [child['value'] for child in compound['compound']['children']] == ['31', '48']
    page.undo()
    assert len(page.widgets) == 8 and page.widgets[0]['value'] == '31'
    page.redo()
    assert page._selected_widget()['kind'] == 'COMPOUND'
    editor = page._edit_compound()
    try:
        original = deepcopy(page._selected_widget())
        editor.add_text()
        assert len(editor.widgets) == 3
        assert len(page._selected_widget()['compound']['children']) == 2
        editor.close()
        assert page._selected_widget() == original
    finally:
        if editor.window.winfo_exists(): editor.close()
    editor = page._edit_compound()
    try:
        editor.add_text()
        enter(editor.entries['value'], 'Static caption')
        editor.commit('value')
        enter(editor.entries['x'], 9999)
        editor.commit('x')
        assert editor._selected_widget()['x'] != 9999
        enter(editor.entries['label'], 'UNFINISHED')
        editor._refresh_live()
        assert editor.entries['label'].get() == 'UNFINISHED'
        assert editor.apply()
        assert page._selected_widget()['compound']['children'][-1]['value'] == 'Static caption'
        page.undo()
        assert len(page._selected_widget()['compound']['children']) == 2
    finally:
        if editor.window.winfo_exists(): editor.close()


def test_saved_widget_instances_are_independent(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    first = page._insert_compound(sample())
    second = page._insert_compound(sample())
    first['compound']['children'][0]['label'] = 'ONLY FIRST'
    assert second['compound']['children'][0]['label'] != 'ONLY FIRST'
    assert first['id'] != second['id']


def test_nested_weather_does_not_show_saved_temperature_before_first_feed(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    widget = sample()
    widget['compound']['children'][1]['value'] = '99.9'
    inserted = page._insert_compound(widget)
    assert inserted['compound']['children'][1]['value'] == '—'


def test_live_output_refreshes_nested_bindings_and_freezes_pushed_design():
    from ax206_dashboard.live import LiveDashboards
    reading = SimpleNamespace(value='61', number=61, history=(50, 61))
    sampler = SimpleNamespace(read=lambda **kwargs: SimpleNamespace(readings={'cpu': reading}, weather=None))
    fields = [SimpleNamespace(field=SimpleNamespace(id='cpu', source='CPU TEMP °C'), plugin_id='system-monitor', smoothing='OFF')]
    sent = []
    live = LiveDashboards(lambda name, widgets: sent.append(deepcopy(widgets)), sampler_factory=lambda: sampler)
    widget = sample()
    live.start('Left', [widget])
    widget['compound']['children'][0]['source'] = 'OTHER'
    live.tick(fields)
    result = live.results.get(timeout=4)
    assert result[2] is None
    assert sent[0][0]['compound']['children'][0]['value'] == '61'
    assert sent[0][0]['compound']['children'][1]['value'] == '—'
    live.close()


@pytest.mark.parametrize('levels', [1, 4])
def test_data_sources_used_by_finds_nested_bindings_and_disabled_plugin_clears_value(tk_root, tmp_path, levels):
    import tkinter as tk
    from ax206_dashboard.plugins import PluginLibrary
    from ax206_dashboard.designer_page import DesignerPage
    from ax206_dashboard.sources_page import SourcesPage
    from tests.test_sources_page import _host, _Sampler
    for child in list(tk_root.winfo_children()): child.destroy()
    library = PluginLibrary(None, None)
    host = _host(tk_root, library)
    designer = host.designer_page = DesignerPage(tk.Frame(tk_root), host)
    from tests.test_nested_compounds import nested
    from ax206_dashboard.compound import leaves
    widget = nested(levels)
    cpu = next(leaves([widget]))
    cpu.update(source='CPU LOAD %', label='Processor')
    prefix = ''.join(f'Level {level} / ' for level in reversed(range(1, levels)))
    designer.widgets = [widget]
    designer._choose({widget['id']}, widget['id'])
    page = SourcesPage(tk.Frame(tk_root), host, library, _Sampler())
    page.select('system-monitor', 'cpu-load')
    assert page._used_widgets()[0]['label'] == prefix + 'CPU + Weather / Processor'
    assert cpu['value'] == '42'
    page.select('weather', 'outdoor')
    assert page._used_widgets()[0]['label'] == prefix + 'CPU + Weather / OUTDOOR'
    library.set_enabled('system-monitor', False)
    page._push_designer()
    assert cpu['value'] == '—'
    cpu.update(source='GPU LOAD %', label='CPU LOAD')
    page.select('system-monitor', 'cpu-load')
    assert not page._used_widgets()  # A custom label is not a source binding.


@pytest.mark.parametrize('levels', [1, 4])
def test_compound_survives_real_engine_restart_without_usb(levels):
    from ax206_dashboard.catalog import SavedDisplay
    from ax206_dashboard.engine_client import EngineClient
    from ax206_dashboard.plugins import PluginLibrary
    import time
    client = EngineClient(lambda: [SavedDisplay('Left', 'fake')], fake=True, watch=False)
    fields = PluginLibrary(None, None).view('system-monitor').fields
    from tests.test_nested_compounds import nested
    from ax206_dashboard.compound import leaves
    widget = nested(levels)
    def frame():
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            updates = client.tick(fields)
            if updates:
                assert updates[0][1] is None
                return
            time.sleep(.05)
        pytest.fail('No compound engine frame received')
    try:
        client.start('Left', [widget])
        frame()
        original = deepcopy(client.targets['Left'])
        client.restart()
        frame()
        assert client.targets['Left'] == original
        assert list(leaves(original))[1]['plugin'] == 'weather'
    finally:
        client.close()


def test_new_compound_can_be_cancelled_and_editor_binds_across_plugins(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    before = deepcopy(page.widgets)
    editor = page._new_compound()
    editor.add_text()
    editor.close()
    assert page.widgets == before
    editor = page._new_compound()
    try:
        weather = next(key for key, (plugin, field) in editor.bindings.items() if plugin == 'weather')
        cpu = next(key for key, (plugin, field) in editor.bindings.items() if plugin == 'system-monitor' and field.id == 'cpu-temp')
        editor.binding.set(weather)
        editor.add_source()
        assert editor._selected_widget()['plugin'] == 'weather'
        editor.binding.set(cpu)
        editor.add_source()
        assert editor._selected_widget()['plugin'] == 'system-monitor'
        assert editor.widgets[0]['x'] != editor.widgets[1]['x'] or editor.widgets[0]['y'] != editor.widgets[1]['y']
        editor.bind_source()
        editor.unbind_source()
        assert not editor._selected_widget()['source']
        enter(editor.entries['value'], 'Static')
        editor.commit('value')
        assert editor.apply()
        compound = page._selected_widget()
        assert compound['kind'] == 'COMPOUND' and len(compound['compound']['children']) == 2
        assert compound['compound']['children'][0]['plugin'] == 'weather'
        page.undo()
        assert page.widgets == before
    finally:
        if editor.window.winfo_exists(): editor.close()
