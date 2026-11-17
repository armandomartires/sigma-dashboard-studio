"""CPU/GPU load and RAM/VRAM used have live sparkline shortcuts."""

import tkinter as tk

from ax206_dashboard.canvas_library import CanvasLibrary
from ax206_dashboard.live import LiveDashboards
from ax206_dashboard.plugins import PluginLibrary, system_monitor
from ax206_dashboard.sensors import Reading, SystemSampler

METRICS = ('cpu-load', 'gpu-load', 'ram-used', 'vram-used')


def test_graph_shortcuts_keep_source_history_and_respect_picker_settings(tk_root, tmp_path):
    from ax206_dashboard.designer_page import DesignerPage
    from tests.test_designer_page import _host
    for child in list(tk_root.winfo_children()):
        child.destroy()
    host = _host(tk_root)
    host.plugins = PluginLibrary(tmp_path / 'plugins.json', tmp_path / 'plugins')
    for ident in METRICS:
        host.plugins.remember('system-monitor', ident,
            Reading('30', 30, 0, 'READING', 'TEST', '/test', 'TEST', (10, 20, 30), '10', '30'))
    page = DesignerPage(tk.Frame(tk_root), host)
    fields = {field.id: field for field in system_monitor().fields}
    assert {ident + '-sparkline' for ident in METRICS} <= set(page.add_buttons)
    for ident in METRICS:
        page.add_buttons[ident + '-sparkline'].invoke()
        widget = page.widgets[-1]
        assert widget['kind'] == 'SPARKLINE'
        assert widget['source'] == fields[ident].source
        assert widget['unit'] == fields[ident].unit
        assert widget['history'] == [10, 20, 30]
        assert widget['value'] == '30'
        assert widget['w'] == 240 and widget['h'] == 96
    assert page.widgets[0]['kind'] == 'GAUGE'
    from tests.test_designer_page import _texts
    assert not any('QUICK SPARKLINES' in text for text in _texts(page.plugin_body))
    assert all(str(page.add_buttons[ident + '-sparkline'].cget('text')) == '+' for ident in METRICS)
    page.search.delete(0, 'end')
    page.search.insert(0, 'SPARKLINE')
    page._draw_plugins()
    assert {ident + '-sparkline' for ident in METRICS} <= set(page.add_buttons)
    assert host.plugins.set_field('system-monitor', 'vram-used', picker=False) is None
    page.refresh_catalog()
    assert 'vram-used-sparkline' not in page.add_buttons
    assert host.plugins.set_enabled('system-monitor', False) is None
    page.refresh_catalog()
    assert not {ident + '-sparkline' for ident in METRICS} & set(page.add_buttons)


def test_performance_template_draws_each_metric_from_real_live_history(tmp_path):
    library = CanvasLibrary(tmp_path)
    entry = next(entry for entry in library.entries(templates=True) if entry.name == 'Performance graphs')
    widgets = library.read(entry)['widgets']
    fields = {field.id: field for field in system_monitor().fields}
    assert [widget['source'] for widget in widgets] == [fields[ident].source for ident in METRICS]
    assert all(widget['kind'] == 'SPARKLINE' for widget in widgets)
    assert all('history' not in widget for widget in widgets)
    class Probe:
        counter = 0
        def read(self, hardware=False):
            self.counter += 1
            return {ident: {'number': self.counter + index, 'status': 'READING'} for index, ident in enumerate(METRICS)}
        def agent_cpu(self):
            return None
    sampler = SystemSampler(Probe())
    clock = [0]
    sent = []
    live = LiveDashboards(lambda name, output: sent.append(output), lambda: sampler, lambda: clock[0])
    views = PluginLibrary(None, None).view('system-monitor').fields
    try:
        live.start('Left', widgets)
        for tick in range(2):
            clock[0] = tick
            live.tick(views)
            result = live.results.get(timeout=3)
            assert result[2] is None
            live.results.put(result)
        assert len(sent) == 2
        for index, widget in enumerate(sent[-1]):
            assert widget['history'] == [1 + index, 2 + index]
            assert float(widget['value']) == 2 + index
        assert all(widget['value'] == '—' for widget in widgets)
    finally:
        live.close()
