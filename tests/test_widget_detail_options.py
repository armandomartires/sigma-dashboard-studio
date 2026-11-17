"""Per-widget identity choices and weather provenance survive real layout saves."""

import tkinter as tk
import pytest

from ax206_dashboard.dashboard_art import default_widgets, paint_single
from ax206_dashboard.designer_page import DesignerPage
from ax206_dashboard.session import clean_widgets, SessionStore
from tests.test_designer_page import _host


def page_for(root):
    for child in list(root.winfo_children()):
        child.destroy()
    return DesignerPage(tk.Frame(root), _host(root))


@pytest.mark.parametrize('aggregate', [False, True])
@pytest.mark.parametrize('show_name,show_ip', [(True, True), (False, True), (True, False), (False, False)])
def test_network_name_and_ip_can_be_hidden_independently(tk_root, aggregate, show_name, show_ip):
    canvas = tk.Canvas(tk_root)
    widget = dict(default_widgets()[4], x=0, y=0, w=320, h=128, label='TRAFFIC',
                  source='NET DOWN' if aggregate else '/NET/INTERFACE/fixture/IN',
                  network_name='ALL INTERFACES' if aggregate else 'LAN',
                  network_address='LAN: 192.0.2.10\nVPN: 192.0.2.20' if aggregate else '192.0.2.10',
                  show_interface_name=show_name, show_ip_address=show_ip, history=[0, 1])
    paint_single(canvas, 0, 0, 480, 320, [widget])
    text = '\n'.join(canvas.itemcget(item, 'text') for item in canvas.find_withtag('network-context'))
    assert ('LAN' in text) is show_name
    assert ('192.0.2.10' in text) is show_ip
    if aggregate:
        assert ('VPN' in text) is show_name
        assert ('192.0.2.20' in text) is show_ip
    bottom = max(canvas.coords(item)[1] for item in canvas.find_withtag('spark-reference'))
    assert bottom > 100 if not show_name and not show_ip else bottom < 90
    canvas.destroy()


def test_hidden_name_removes_automatic_caption_but_keeps_custom_title(tk_root):
    canvas = tk.Canvas(tk_root)
    widget = dict(default_widgets()[4], x=0, y=0, w=320, h=128, label='LAN IN',
                  source='/NET/INTERFACE/fixture/IN', network_name='LAN', network_address='192.0.2.10',
                  show_interface_name=False, show_ip_address=False)
    paint_single(canvas, 0, 0, 480, 320, [widget])
    labels = [canvas.itemcget(item, 'text') for item in canvas.find_all() if canvas.type(item) == 'text']
    assert 'NET IN' in labels and not any('LAN' in label for label in labels)
    widget['label'] = 'MY TRAFFIC'
    paint_single(canvas, 0, 0, 480, 320, [widget])
    assert 'MY TRAFFIC' in [canvas.itemcget(item, 'text') for item in canvas.find_all() if canvas.type(item) == 'text']
    canvas.destroy()


def test_network_switches_are_widget_local_undoable_and_persisted(tk_root, tmp_path):
    from ax206_dashboard.canvas_library import CanvasLibrary
    page = page_for(tk_root)
    page.add_buttons['net-io'].invoke()
    first = page.selected
    page.add_buttons['net-up'].invoke()
    second = page.selected
    page._select(first)
    assert page.network_options.winfo_manager() == 'pack'
    page.network_option_rows['show_interface_name']._activate()
    page.network_option_rows['show_ip_address']._activate()
    assert page._selected_widget()['show_interface_name'] is False
    assert page._selected_widget()['show_ip_address'] is False
    page.undo()
    assert page._selected_widget().get('show_ip_address', True) is True
    assert not page.network_option_vars['show_interface_name'].get()
    page.redo()
    page._select(second)
    assert all(variable.get() for variable in page.network_option_vars.values())
    page._select(first)
    assert not any(variable.get() for variable in page.network_option_vars.values())
    library = CanvasLibrary(tmp_path)
    saved = library.save(page.canvas_document('Switches'))
    restored = library.read(saved)
    selected = next(item for item in restored['widgets'] if item['id'] == first)
    assert not selected['show_interface_name'] and not selected['show_ip_address']
    store = SessionStore(tmp_path)
    store.save(dict(version=1, widgets=restored['widgets'], zoom=100))
    assert next(item for item in store.load()['widgets'] if item['id'] == first) == selected
    page._select(page.widgets[0]['id'])
    assert not page.network_options.winfo_manager()


@pytest.mark.parametrize('bad', ['false', 0, None])
def test_saved_visibility_flags_require_booleans(bad):
    with pytest.raises(ValueError, match='display option'):
        clean_widgets([dict(default_widgets()[4], show_ip_address=bad)])


def test_weather_widget_settings_render_and_save_location_country(tk_root, tmp_path):
    from ax206_dashboard.canvas_library import CanvasLibrary
    page = page_for(tk_root)
    page._add_field('weather', 'outdoor')
    assert page.weather_options.winfo_manager() == 'pack'
    assert page.weather_location_entry.cget('state') == 'disabled'
    assert page.weather_country_entry.cget('state') == 'disabled'
    from ax206_dashboard.weather import initial_state, configuration
    state = initial_state(configuration(), 'READING')
    state.update(number=10.8, location={'name': 'Paris', 'country': 'France'})
    page.apply_sensor_values({}, weather=state)
    page._redraw()
    widget = page._selected_widget()
    assert widget['value'] == '10.8'
    assert page.weather_location_entry.get() == 'Paris'
    canvas = tk.Canvas(tk_root)
    paint_single(canvas, 0, 0, 480, 320, [dict(widget, x=0, y=0)])
    assert canvas.find_withtag('weather-location'), 'Outdoor temperature is missing its location/country caption'
    caption = canvas.itemcget(canvas.find_withtag('weather-location')[0], 'text')
    assert 'Paris, France' in caption and 'EXAMPLE' not in caption
    library = CanvasLibrary(tmp_path)
    restored = library.read(library.save(page.canvas_document('Weather')))['widgets'][-1]
    assert not {'weather_live_location', 'weather_live_country'} & restored.keys()
    page._select(page.widgets[0]['id'])
    assert not page.weather_options.winfo_manager()
    canvas.destroy()


def test_weather_unset_and_long_captions_stay_in_widget(tk_root):
    canvas = tk.Canvas(tk_root)
    widget = dict(default_widgets()[2], x=0, y=0, w=240, h=88, source='OUTDOOR °C')
    paint_single(canvas, 0, 0, 480, 320, [widget])
    item = canvas.find_withtag('weather-location')[0]
    assert 'Location not set' in canvas.itemcget(item, 'text')
    widget.update(weather_live_location='A very long\ncity name ' * 20, weather_live_country='United Kingdom')
    paint_single(canvas, 0, 0, 480, 320, [widget])
    item = canvas.find_withtag('weather-location')[0]
    assert '\n' not in canvas.itemcget(item, 'text')
    left, top, right, bottom = canvas.bbox(item)
    assert 0 <= left < right <= 240 and 0 <= top < bottom <= 88
    canvas.destroy()
