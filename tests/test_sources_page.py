"""The data sources page lists live sensors and manages plugins."""

import json
import tkinter as tk
import zipfile

from ax206_dashboard.plugins import PluginLibrary
from ax206_dashboard.sensors import Reading, Sweep
from ax206_dashboard.theme import palette_for


def _texts(widget) -> list[str]:
    found = []
    for kind in ("Label", "Button", "Radiobutton", "Checkbutton"):
        if widget.winfo_class() == kind:
            found.append(str(widget.cget("text")))
    for child in widget.winfo_children():
        found.extend(_texts(child))
    return found


class _Sampler:
    def __init__(self) -> None:
        self.hardware = False

    def read(self, hardware: bool = False) -> Sweep:
        self.hardware = hardware
        from ax206_dashboard.plugins import system_monitor

        readings = {}
        for field in system_monitor().fields:
            if field.id == "cpu-load":
                readings[field.id] = Reading(
                    "42", 42.0, 0, "READING", "AMD RYZEN 7 7700X", "/cpu/0/load", "WINDOWS COUNTERS", (31, 40, 42), "31", "68"
                )
            elif field.id == "clock":
                readings[field.id] = Reading("14:32:07", None, 0, "READING", "HOST", "/host/clock", "HOST CLOCK", (), "—", "—")
            else:
                readings[field.id] = Reading("—", None, 0, "UNAVAILABLE", "—", field.path, "LIBREHARDWAREMONITOR", (), "—", "—")
        return Sweep(readings, "3", "Windows counters are reading CPU, memory, disk, and network.", 1)


def _host(root, library):
    from ax206_dashboard.shell import StudioWindow

    class Host:
        def __init__(self) -> None:
            self.root = root
            self.p = palette_for("dark")
            self.plugins = library
            self.shown = None
            self.status = tk.Label(root, text="")

        def show(self, page: str) -> None:
            self.shown = page

        def _push_target(self) -> None:
            return None

        def _button(self, parent, text, command, small: bool = False, danger: bool = False):
            return StudioWindow._button(self, parent, text, command, small, danger)

    return Host()


def test_sources_page_shows_the_monitor_and_manages_plugins(tk_root, tmp_path) -> None:
    from ax206_dashboard.designer_page import DesignerPage
    from ax206_dashboard.sources_page import SourcesPage

    for child in list(tk_root.winfo_children()):
        child.destroy()
    library = PluginLibrary(tmp_path / "plugins.json", tmp_path / "plugins")
    host = _host(tk_root, library)
    designer = DesignerPage(tk.Frame(tk_root), host)
    host.designer_page = designer
    sampler = _Sampler()
    page = SourcesPage(tk.Frame(tk_root), host, library, sampler)
    blob = "\n".join(_texts(page.parent))
    assert "DATA SOURCES" in blob
    assert "RESCAN SENSORS" in blob
    assert "BROWSE PLUGINS" in blob
    assert "+ ADD API SOURCE" in blob
    assert "SYSTEM MONITOR" in blob
    assert "API PLUGINS" in blob
    assert "USED BY" in blob
    assert "AGENT HEALTH" in blob
    assert "SHOW IN WIDGET PICKER" in blob
    assert "UNINSTALL" in blob
    assert "LOCAL SAMPLER ON" in page.subtitle.cget("text")
    assert page.value_label.cget("text") == "42"
    assert "READING" in page.status_label.cget("text")
    assert page.path_label.cget("text") == "/cpu/0/load"
    assert "CANVAS · CPU LOAD" in blob
    cpu = next(widget for widget in designer.widgets if widget["label"] == "CPU LOAD")
    assert cpu["value"] == "42"
    assert designer.example_chip.cget("text") == "SENSOR DATA"

    page.rescan_button.invoke()
    assert sampler.hardware is True
    page.select("system-monitor", "gpu-load")
    assert page.detail_title.cget("text") == "GPU LOAD"
    assert "UNAVAILABLE" in page.status_label.cget("text")

    designer.add_buttons['net-io'].invoke()
    combined = designer.widgets[-1]
    for field_id in ('net', 'net-up'):
        page.select('system-monitor', field_id)
        assert combined in page._used_widgets()

    page.enabled_row._activate()
    assert library.view("system-monitor").enabled is False
    assert "cpu-load" not in designer.add_buttons
    page.enabled_row._activate()
    assert "cpu-load" in designer.add_buttons

    page.uninstall_button.invoke()
    assert "ships with the app" in page.notice.cget("text")
    assert page.report_official() == library.official_note()

    archive = tmp_path / "room.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(
            "plugin.json",
            json.dumps(
                {
                    "id": "room-temp",
                    "name": "Room temp",
                    "version": "1.0",
                    "origin": "API",
                    "kind": "api",
                    "fields": [{"id": "lounge", "label": "Lounge", "kind": "READOUT", "unit": "°C", "source": "LOUNGE", "value": "21"}],
                }
            ),
        )
    assert page.install_zip(archive) is None
    assert page.detail_title.cget("text") == "LOUNGE"
    page.uninstall_button.invoke()
    assert "room-temp" not in {row.plugin.id for row in library.views()}

    page.show_tab("api")
    assert "WEATHER API" in "\n".join(_texts(page.list_body))
    page.filter_box.delete(0, "end")
    page.filter_box.insert(0, "weather")
    page._draw_list()
    assert "WEATHER API" in "\n".join(_texts(page.list_body))
    assert "SMART HOME HUB" not in "\n".join(_texts(page.list_body))


def test_discovered_sensor_reaches_source_inspector_and_designer_graph(tk_root, tmp_path):
    from ax206_dashboard.designer_page import DesignerPage
    from ax206_dashboard.plugins import Field
    from ax206_dashboard.sources_page import SourcesPage

    for child in list(tk_root.winfo_children()):
        child.destroy()
    library = PluginLibrary(None, None)
    host = _host(tk_root, library)
    host.designer_page = DesignerPage(tk.Frame(tk_root), host)
    page = SourcesPage(tk.Frame(tk_root), host, sampler=_Sampler())
    field = Field('fan-case-0', 'CASE FAN', 'READOUT', 'RPM', 'CASE FAN RPM', '0', group='COOLING', path='/board/fan/0')
    sweep = _Sampler().read()
    sweep.readings[field.id] = Reading('900', 900, 0, 'READING', 'BOARD', field.path, 'LHM', (800, 900), '800', '900')
    page.apply_sweep(Sweep(sweep.readings, '0', 'LHM', 1, (field,)))
    assert field.id in page._value_labels
    host.designer_page.add_buttons[field.id].invoke()
    page._push_designer()
    host.designer_page._set_kind('SPARKLINE')
    assert host.designer_page.widgets[-1]['history'] == [800, 900]
    assert host.designer_page.widgets[-1]['value'] == '900'
    page.select('system-monitor', field.id)
    assert page.value_label.cget('text') == '900'
    assert page.spark.find_all()


def test_mounted_drives_list_in_sources_and_offer_c_drive_widget_styles(tk_root):
    from types import SimpleNamespace
    from ax206_dashboard.designer_page import DesignerPage
    from ax206_dashboard.hardware import mounted_volume_rows
    from ax206_dashboard.sensors import SystemSampler
    from ax206_dashboard.sources_page import SourcesPage
    for child in list(tk_root.winfo_children()):
        child.destroy()
    rows = mounted_volume_rows({'Volumes': [
        {'DeviceID': 'D:', 'VolumeName': 'DATA', 'Size': 200, 'FreeSpace': 50},
        {'DeviceID': 'L:', 'VolumeName': 'NETWORK', 'Size': 200, 'FreeSpace': 200},
    ]})
    sampler = SystemSampler(SimpleNamespace(read=lambda **kwargs: rows, agent_cpu=lambda: None))
    library = PluginLibrary(None, None)
    host = _host(tk_root, library)
    designer = host.designer_page = DesignerPage(tk.Frame(tk_root), host)
    page = SourcesPage(tk.Frame(tk_root), host, library, sampler)
    page.apply_sweep(sampler.read())
    assert {'disk', 'disk-d', 'disk-l'} <= set(page._value_labels)
    assert 'DATA' in '\n'.join(_texts(page.list_body))
    page.select('system-monitor', 'disk-d')
    assert page.value_label.cget('text') == '75'
    assert page.path_label.cget('text') == '/disk/d/used'
    designer.add_buttons['disk-d'].invoke()
    page._push_designer()
    widget = designer.widgets[-1]
    assert widget['kind'] == 'METER'
    assert widget['unit'] == '%' and widget['value'] == '75'
    for kind in ('GAUGE', 'READOUT', 'SPARKLINE', 'METER'):
        designer._set_kind(kind)
        assert widget['kind'] == kind
        assert widget['source'] == 'DISK D:'
        assert widget['history'] == [75, 75]


def test_network_interface_list_and_single_ip_widgets_update_live(tk_root):
    from types import SimpleNamespace
    from ax206_dashboard.designer_page import DesignerPage
    from ax206_dashboard.hardware import network_interface_rows
    from ax206_dashboard.sensors import SystemSampler
    from ax206_dashboard.sources_page import SourcesPage
    for child in list(tk_root.winfo_children()):
        child.destroy()
    interfaces = [{'Id': 'nic-a', 'Name': 'LAN', 'Status': 'Up', 'Addresses': ['192.0.2.10', '2001:db8::1']}]
    sampler = SystemSampler(SimpleNamespace(read=lambda **kwargs: network_interface_rows(interfaces), agent_cpu=lambda: None))
    library = PluginLibrary(None, None)
    host = _host(tk_root, library)
    designer = host.designer_page = DesignerPage(tk.Frame(tk_root), host)
    page = SourcesPage(tk.Frame(tk_root), host, library, sampler)
    page.apply_sweep(sampler.read())
    interface = next(item.field for item in library.view('system-monitor').fields if item.field.id.startswith('interface-'))
    page.select('system-monitor', 'network-interfaces')
    assert page.ipv6_var.get() is False
    assert page.text_value.get('1.0', 'end-1c') == 'LAN [UP]: 192.0.2.10'
    page.ipv6_row._activate()
    assert page.ipv6_var.get() is True
    assert 'LAN [UP]: 192.0.2.10, 2001:db8::1' in page.text_value.get('1.0', 'end-1c')
    assert page.text_value.cget('state') == 'disabled'
    assert not page.value_label.winfo_manager()
    designer.add_buttons['network-interfaces'].invoke()
    listed = designer.widgets[-1]
    assert (listed['kind'], listed['w'], listed['h']) == ('TEXT', 480, 240)
    designer.add_buttons[interface.id].invoke()
    selected = designer.widgets[-1]
    assert selected['kind'] == 'TEXT' and selected['source'] == interface.source
    page._push_designer()
    assert selected['value'] == '192.0.2.10\n2001:db8::1'
    page.ipv6_row._activate()
    assert selected['value'] == '192.0.2.10'
    assert listed['value'] == 'LAN [UP]: 192.0.2.10'
    # A new sample must honor the option without discarding raw addresses.
    page.apply_sweep(sampler.read())
    assert selected['value'] == '192.0.2.10'
    page.ipv6_row._activate()
    assert selected['value'] == '192.0.2.10\n2001:db8::1'
    interfaces[0].update(Name='Renamed LAN', Addresses=['192.0.2.20'])
    page.apply_sweep(sampler.read())
    assert selected['value'] == '192.0.2.20'
    assert selected['source'] == interface.source
    assert 'Renamed LAN [UP]: 192.0.2.20' in listed['value']
    saved = designer.canvas_document()['widgets'][-1]
    assert saved['source'] == interface.source
    page.select('system-monitor', interface.id)
    assert page.text_value.get('1.0', 'end-1c') == '192.0.2.20'
    # A replacement engine no longer knows a removed adapter's old fields.
    interfaces.clear()
    replacement = SystemSampler(SimpleNamespace(read=lambda **kwargs: network_interface_rows(interfaces), agent_cpu=lambda: None))
    page.apply_sweep(replacement.read())
    assert selected['value'] == '—'
    assert page.text_value.get('1.0', 'end-1c') == '—'
    assert 'UNAVAILABLE' in page.status_label.cget('text')
    designer.apply_sensor_values({}, {})
    assert selected['value'] == '—'


def test_each_interface_combined_graph_uses_its_own_in_and_out_sources(tk_root):
    from types import SimpleNamespace
    from ax206_dashboard.designer_page import DesignerPage
    from ax206_dashboard.hardware import network_interface_rows, token
    from ax206_dashboard.sensors import HostProbe, SystemSampler
    from ax206_dashboard.interface_traffic import InterfaceTraffic
    from ax206_dashboard.sources_page import SourcesPage
    for child in list(tk_root.winfo_children()):
        child.destroy()
    now = [0]
    metadata = network_interface_rows([
        {'Id': 'nic-a', 'Name': 'LAN', 'Status': 'Up', 'Addresses': ['192.0.2.10']},
        {'Id': 'nic-b', 'Name': 'VPN', 'Status': 'Up', 'Addresses': ['192.0.2.20']},
    ])
    counters = {token(name): {'received': 0, 'sent': 0, 'up': True, 'luid': index}
                for index, name in enumerate(('nic-a', 'nic-b'))}
    probe = HostProbe()
    probe._interface_traffic = InterfaceTraffic(reader=lambda: counters, clock=lambda: now[0])
    def read(**kwargs):
        return dict(metadata, **probe._interface_net(metadata))
    sampler = SystemSampler(SimpleNamespace(read=read, agent_cpu=lambda: None))
    library = PluginLibrary(None, None)
    host = _host(tk_root, library)
    designer = host.designer_page = DesignerPage(tk.Frame(tk_root), host)
    page = SourcesPage(tk.Frame(tk_root), host, library, sampler)
    for step in (1, 2):
        now[0] = step
        for index, name in enumerate(('nic-a', 'nic-b')):
            counters[token(name)]['received'] += (index + 1) * 1_000_000
            counters[token(name)]['sent'] += (index + 3) * 1_000_000
        page.apply_sweep(sampler.read())
    for name, label, incoming, outgoing in (('nic-a', 'LAN', '1.000', '3.000'), ('nic-b', 'VPN', '2.000', '4.000')):
        prefix = f'interface-{token(name)}'
        designer.add_buttons[prefix + '-io'].invoke()
        page._push_designer()
        widget = designer.widgets[-1]
        assert widget['kind'] == 'SPARKLINE' and widget['label'] == label + ' IN / OUT'
        assert widget['source'] == f'/NET/INTERFACE/{token(name).upper()}/IN'
        assert widget['secondary_source'] == f'/NET/INTERFACE/{token(name).upper()}/OUT'
        assert widget['value'] == incoming and widget['secondary_value'] == outgoing
        assert widget['network_name'] == label
        assert widget['network_address'] == ('192.0.2.10' if name == 'nic-a' else '192.0.2.20')
        assert widget['history'] == [float(incoming), float(incoming)]
        assert widget['secondary_history'] == [float(outgoing), float(outgoing)]
        for suffix in ('in', 'out'):
            page.select('system-monitor', prefix + '-' + suffix)
            assert widget in page._used_widgets()
            designer.add_buttons[prefix + '-' + suffix].invoke()
            assert designer.widgets[-1]['network_name'] == label
            assert designer.widgets[-1]['network_address'] == widget['network_address']
        saved = next(item for item in designer.canvas_document()['widgets'] if item['id'] == widget['id'])
        assert saved['secondary_source'] == widget['secondary_source']
    lan_source = f'/NET/INTERFACE/{token("nic-a").upper()}/IN'
    designer._select(widget['id'])
    designer.source.set(lan_source)
    widget = designer._selected_widget()
    assert widget['secondary_source'] == lan_source.removesuffix('/IN') + '/OUT'
    assert widget['network_name'] == 'LAN' and widget['network_address'] == '192.0.2.10'
    assert widget['value'] == '—' and widget['history'] == []
    page._push_designer()
    assert widget['value'] == '1.000' and widget['secondary_value'] == '3.000'
