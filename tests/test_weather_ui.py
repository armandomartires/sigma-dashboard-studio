"""Country/location controls and matched weather snapshots without network access."""

from dataclasses import replace
from threading import Event
from types import SimpleNamespace
import tkinter as tk
import time

from ax206_dashboard.designer_page import DesignerPage
from ax206_dashboard.plugins import PluginLibrary
from ax206_dashboard.sources_page import SourcesPage
from ax206_dashboard.weather import configuration, initial_state, weather_reading
from tests.test_sources_page import _host, _Sampler
from tests.test_weather import A, B


def build(root, tmp_path):
    for child in list(root.winfo_children()):
        child.destroy()
    library = PluginLibrary(tmp_path / 'plugins.json', None)
    host = _host(root, library)
    designer = host.designer_page = DesignerPage(tk.Frame(root), host)
    page = host.sources_page = SourcesPage(tk.Frame(root), host, library, _Sampler())
    page.select('weather', 'outdoor')
    return page, designer


def poll(panel):
    panel.after_cancel(panel._after)
    panel._poll()


def test_country_filtered_search_selection_and_auto_override(tk_root, tmp_path):
    page, designer = build(tk_root, tmp_path)
    panel = page.weather_panel
    assert panel.country_menu.cget('bg') == page.p.void
    assert str(panel.country_menu['menu'].cget('bg')) == page.p.void
    captured = []
    entered, release = Event(), Event()
    def search(query, code):
        captured.append((query, code))
        entered.set()
        assert release.wait(2)
        return [A]
    panel.client = SimpleNamespace(search=search)
    panel.country.set(next(label for label, code in panel.country_codes.items() if code == 'FR'))
    panel.query.delete(0, 'end')
    panel.query.insert(0, 'Paris')
    panel.search()
    try:
        assert entered.wait(1) and panel.busy
        # Normal source/Designer work stays usable while the HTTP request waits.
        designer._add_field('weather', 'outdoor')
        assert designer.widgets[-1]['value'] == '—'
    finally:
        release.set()
    deadline = time.monotonic() + 2
    while panel.queue.empty() and time.monotonic() < deadline:
        Event().wait(.01)
    poll(panel)
    assert captured == [('Paris', 'FR')] and panel.results == [A]
    panel.use_selected()
    assert page.library.weather['location'] == A and not page.library.weather['automatic']
    assert designer.widgets[-1]['value'] == '—'
    assert 'EXAMPLE' not in panel.note.cget('text')
    panel.detect()
    assert page.library.weather['automatic'] and page.library.weather['revision'] == 1


def test_weather_snapshot_matches_location_and_live_widget_and_skips_old_results(tk_root, tmp_path):
    page, designer = build(tk_root, tmp_path)
    page.library.set_weather(automatic=False, location=A)
    page.weather_changed()
    designer._add_field('weather', 'outdoor')
    state = initial_state(configuration({'automatic': False, 'location': A}), 'READING')
    state.update(number=10.8, history=[10.8], updated='2026-11-15T12:00')
    sweep = replace(_Sampler().read(), readings={'outdoor': weather_reading(state)}, weather=state)
    page.apply_sweep(sweep)
    widget = designer.widgets[-1]
    assert widget['value'] == '10.8' and widget['weather_live_location'] == 'Paris'
    assert designer.weather_location_entry.get() == 'Paris' and designer.weather_country_entry.get() == 'France'
    assert page.value_label.cget('text') == '10.8'
    assert 'Paris' in page.weather_panel.current.cget('text')
    count = len(designer.history.undo)
    page.library.set_weather(location=B)
    page.weather_changed()
    assert widget['value'] == '—' and widget['weather_live_location'] == 'Porto'
    page.apply_sweep(sweep)
    assert widget['value'] == '—' and widget['weather_live_location'] == 'Porto'
    assert len(designer.history.undo) == count
    assert not {'weather_live_location', 'weather_status'} & designer.canvas_document()['widgets'][-1].keys()
    # Legacy manually entered names cannot relabel the source's temperature.
    widget.update(weather_location='Wrong', weather_country='Wrong')
    designer._redraw()
    assert widget['weather_live_location'] == 'Porto'


def test_auto_location_is_saved_and_disabling_weather_clears_widget(tk_root, tmp_path):
    page, designer = build(tk_root, tmp_path)
    designer._add_field('weather', 'outdoor')
    state = initial_state(configuration(), 'READING')
    state.update(location=A, number=10.8)
    page.apply_sweep(replace(_Sampler().read(), readings={'outdoor': weather_reading(state)}, weather=state))
    assert page.library.weather['location'] == A
    assert PluginLibrary(page.library.state_path, None).weather['location'] == A
    page.enabled_row._activate()
    assert designer.widgets[-1]['value'] == '—'
    assert page._weather_state['status'] == 'DISABLED'
