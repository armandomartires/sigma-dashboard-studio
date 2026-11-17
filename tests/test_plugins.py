"""The bundled catalog starts with the system monitor."""

from ax206_dashboard.plugins import bundled_plugins, field_sources, find_field


def test_system_monitor_is_the_default_plugin() -> None:
    plugins = bundled_plugins()
    monitor = plugins[0]
    assert monitor.id == "system-monitor"
    assert monitor.bundled is True
    assert monitor.default is True
    assert [field.label for field in monitor.fields[:10]] == [
        "CPU LOAD",
        "CPU TEMP",
        "GPU LOAD",
        "GPU TEMP",
        "RAM USED",
        "DISK C:",
        "NET DOWN",
        "NET UP",
        "FAN 1",
        "LOCAL TIME",
    ]
    assert {'cpu-cores', 'cpu-threads', 'gpu-cores', 'ram-total', 'ram-used', 'vram-total', 'vram-used'} <= {field.id for field in monitor.fields}
    assert [field.group for field in monitor.fields[:2]] == ["PROCESSOR", "PROCESSOR"]
    plugin, field = find_field("system-monitor", "cpu-load")
    assert plugin is monitor
    assert field.kind == "GAUGE"
    assert "CPU LOAD %" in field_sources()
    assert "HOST NAME" in field_sources()


def test_bundled_catalog_removes_smart_home_and_keeps_system_info_bindings():
    plugins = {plugin.id: plugin for plugin in bundled_plugins()}
    assert 'smart-home' not in plugins
    assert plugins['basic'].name == 'SYSTEM INFO'
    plugin, field = find_field('basic', 'host')
    assert plugin.name == 'SYSTEM INFO' and field.source == 'HOST NAME'
    assert 'ROOM' not in field_sources()
