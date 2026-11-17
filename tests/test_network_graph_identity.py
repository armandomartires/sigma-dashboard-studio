"""Network graph identity follows the source, not custom captions or IP matches."""

from dataclasses import replace
from types import SimpleNamespace
import tkinter as tk

import pytest

from ax206_dashboard.dashboard_art import default_widgets, paint_single
from ax206_dashboard.hardware import network_interface_rows, token
from ax206_dashboard.network_display import interface_contexts, graph_identity
from ax206_dashboard.plugins import PluginLibrary
from ax206_dashboard.sensors import Reading, SystemSampler, source_value
from ax206_dashboard.live import LiveDashboards
from tests.test_live import _complete


def inventory():
    return network_interface_rows([
        {'Id': 'nic-a', 'Name': 'LAN', 'Status': 'Up', 'Addresses': ['192.0.2.10', '2001:db8::1']},
        {'Id': 'nic-b', 'Name': 'VPN', 'Status': 'Up', 'Addresses': ['192.0.2.10']},
    ])


def test_graph_identity_uses_stable_source_for_rename_readdress_and_removal():
    sampler = SystemSampler(SimpleNamespace(read=lambda **kwargs: inventory(), agent_cpu=lambda: None))
    sweep = sampler.read()
    values = {field.source: sweep.readings[field.id].value for field in sweep.fields}
    context = interface_contexts(sweep.fields, values)
    prefix = '/NET/INTERFACE/' + token('nic-a').upper()
    widget = dict(kind='SPARKLINE', source=prefix + '/IN', label='CUSTOM CAPTION')
    assert graph_identity(widget, values, context) == {
        'network_name': 'LAN', 'network_address': '192.0.2.10\n2001:db8::1'}
    ip = next(field for field in sweep.fields if field.source == prefix + '/IP')
    fields = [replace(field, label='Renamed LAN IP') if field == ip else field for field in sweep.fields]
    values[prefix + '/IP'] = '192.0.2.20'
    assert graph_identity(widget, values, interface_contexts(fields, values)) == {
        'network_name': 'Renamed LAN', 'network_address': '192.0.2.20'}
    del values[prefix + '/IP']
    assert graph_identity(widget, values, interface_contexts(fields, values))['network_address'] == '—'
    widget.update(graph_identity(widget, values, context))
    widget['source'] = 'CPU LOAD %'
    assert graph_identity(widget, values, context) == {'network_name': '', 'network_address': ''}


def test_single_combined_and_aggregate_live_graphs_include_filtered_identity():
    sampler = SystemSampler(SimpleNamespace(read=lambda **kwargs: inventory(), agent_cpu=lambda: None))
    sweep = sampler.read()
    library = PluginLibrary(None, None)
    library.discover(sweep.fields)
    prefix = '/NET/INTERFACE/' + token('nic-a').upper()
    from ax206_dashboard.plugins import Field
    directions = [Field('traffic-' + direction.lower(), 'LAN ' + direction, 'SPARKLINE', 'MB/S',
                        prefix + '/' + direction, '1.0') for direction in ('IN', 'OUT')]
    library.discover(directions)
    readings = dict(sweep.readings)
    for field in directions:
        readings[field.id] = Reading('1.0', 1, 1, 'READING', 'LAN', '', 'OS', (0, 1), '0', '1')
    widgets = [dict(id=direction, kind='SPARKLINE', label='MY CAPTION', source=prefix + '/' + direction)
               for direction in ('IN', 'OUT')]
    widgets += [dict(widgets[0], id='both', secondary_source=prefix + '/OUT'),
                dict(id='total', kind='SPARKLINE', label='TOTAL', source='NET DOWN')]
    sent, now = [], [0]
    live = LiveDashboards(lambda name, frame: sent.append(frame),
                          lambda: SimpleNamespace(read=lambda **kwargs: SimpleNamespace(readings=readings)), lambda: now[0])
    try:
        live.start('Left', widgets)
        for include in (False, True):
            library.set_include_ipv6(include)
            fields = library.view('system-monitor').fields
            live.tick(fields)
            _complete(live)
            for widget in sent[-1][:3]:
                assert widget['network_name'] == 'LAN'
                assert widget['network_address'] == ('192.0.2.10\n2001:db8::1' if include else '192.0.2.10')
            assert sent[-1][3]['network_name'] == 'ALL INTERFACES'
            assert 'LAN: 192.0.2.10' in sent[-1][3]['network_address']
            assert 'VPN: 192.0.2.10' in sent[-1][3]['network_address']
            assert ('2001:db8::1' in sent[-1][3]['network_address']) is include
            # Device and UI derive the same identity from the same filtered feed.
            values = {item.field.source: source_value(readings[item.field.id], item)
                      for item in fields if item.field.id in readings}
            assert graph_identity(widgets[0], values, interface_contexts(fields, values))['network_address'] == sent[-1][0]['network_address']
            now[0] += 1
        assert all('network_address' not in widget for widget in widgets)
    finally:
        live.close()


@pytest.mark.parametrize('paired', [False, True])
@pytest.mark.parametrize('width,height', [(480, 320), (320, 480)])
def test_identity_footer_fits_below_plot_and_renders_name_and_ip(tk_root, paired, width, height):
    canvas = tk.Canvas(tk_root)
    widget = dict(default_widgets()[4], x=0, y=0, w=320, h=128,
                  label='LAN IN / OUT' if paired else 'LAN IN', value='1.0', history=[0, 1],
                  network_name='LAN', network_address='192.0.2.10\n2001:db8::1')
    if paired:
        widget.update(secondary_source='NET UP', secondary_value='0.5', secondary_history=[.5, 0])
    box = paint_single(canvas, 0, 0, width, height, [widget])[0]
    items = canvas.find_withtag('network-context')
    text = '\n'.join(canvas.itemcget(item, 'text') for item in items)
    assert 'LAN' in text and '192.0.2.10' in text and '2001:db8::1' in text
    footer_top = min(canvas.bbox(item)[1] for item in items)
    plot_bottom = max(canvas.coords(line)[1] for line in canvas.find_withtag('spark-reference'))
    assert footer_top > plot_bottom
    for item in items:
        left, top, right, bottom = canvas.bbox(item)
        assert box['x'] <= left < right <= box['x'] + box['w']
        assert box['y'] <= top < bottom <= box['y'] + box['h']
    canvas.destroy()


def test_graph_identity_updates_are_transient_for_history_and_saving(tk_root):
    from ax206_dashboard.designer_page import DesignerPage
    from tests.test_designer_page import _host
    for child in list(tk_root.winfo_children()):
        child.destroy()
    page = DesignerPage(tk.Frame(tk_root), _host(tk_root))
    page.add_buttons['net-io'].invoke()
    count = len(page.history.undo)
    values = {'NET DOWN': '1.0', 'NET UP': '0.5', 'NETWORK INTERFACES': 'LAN [UP]: 192.0.2.10'}
    page.apply_sensor_values(values)
    assert page.widgets[-1]['network_name'] == 'ALL INTERFACES'
    assert '192.0.2.10' in page.widgets[-1]['network_address']
    page._redraw()
    assert len(page.history.undo) == count
    saved = page.canvas_document()['widgets'][-1]
    assert not {'network_name', 'network_address'} & saved.keys()
    page.undo()
    page.redo()
    assert '192.0.2.10' in page.widgets[-1]['network_address']


def test_long_names_and_address_lists_stay_inside_small_existing_graph(tk_root):
    canvas = tk.Canvas(tk_root)
    widget = dict(default_widgets()[4], x=0, y=0, w=240, h=96, label='EXTREMELY LONG NETWORK ADAPTER NAME ' * 8,
                  network_name='EXTREMELY LONG NETWORK ADAPTER NAME ' * 8,
                  network_address='\n'.join(f'192.0.2.{index}' for index in range(1, 10)), history=[0, 1])
    paint_single(canvas, 0, 0, 480, 320, [widget])
    context = canvas.find_withtag('network-context')
    labels = [canvas.itemcget(item, 'text') for item in context]
    assert '192.0.2.1' in '\n'.join(labels) and labels[0].endswith('…')
    assert labels[-1].endswith('MORE')
    for item in context:
        left, top, right, bottom = canvas.bbox(item)
        assert 0 <= left < right <= 240 and 0 <= top < bottom <= 96
    canvas.destroy()
