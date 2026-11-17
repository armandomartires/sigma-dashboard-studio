"""Plugins can be enabled, disabled, installed from a zip, and removed."""

import json
import zipfile

from ax206_dashboard.plugins import OFFICIAL_NOTE, PluginLibrary


def _library(tmp_path) -> PluginLibrary:
    return PluginLibrary(tmp_path / "plugins.json", tmp_path / "plugins")


def _zip(path, body: dict) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("plugin.json", json.dumps(body))


def _manifest() -> dict:
    return {
        "id": "room-temp",
        "name": "Room temp",
        "version": "1.2",
        "origin": "API",
        "kind": "api",
        "fields": [
            {"id": "lounge", "label": "Lounge", "kind": "READOUT", "unit": "°C", "source": "LOUNGE °C", "value": "21"}
        ],
    }


def test_enable_and_picker_are_saved(tmp_path) -> None:
    library = _library(tmp_path)
    assert library.set_enabled("weather", False) is None
    assert library.set_field("system-monitor", "fan", display="CASE FAN", smoothing="AVERAGE OF 3", sample_ms=1500, picker=False) is None
    again = _library(tmp_path)
    assert again.view("weather").enabled is False
    fan = next(item for item in again.view("system-monitor").fields if item.field.id == "fan")
    assert fan.display == "CASE FAN"
    assert fan.smoothing == "AVERAGE OF 3"
    assert fan.sample_ms == 1500
    assert fan.picker is False
    shown = {field.id for plugin in again.picker_plugins() for field in plugin.fields}
    assert "fan" not in shown
    assert "cpu-load" in shown
    assert "weather" not in {plugin.id for plugin in again.picker_plugins()}


def test_zip_install_and_remove(tmp_path) -> None:
    library = _library(tmp_path)
    archive = tmp_path / "room-temp.zip"
    _zip(archive, _manifest())
    assert library.install_zip(archive) is None
    assert library.view("room-temp").plugin.name == "ROOM TEMP"
    assert library.view("room-temp").plugin.version == "V1.2"
    assert (tmp_path / "plugins" / "room-temp" / "plugin.json").is_file()
    assert library.remove("room-temp") is None
    assert "room-temp" not in {row.plugin.id for row in library.views()}
    assert not (tmp_path / "plugins" / "room-temp").exists()


def test_bundled_plugin_cannot_be_removed_and_github_is_closed(tmp_path) -> None:
    library = _library(tmp_path)
    message = library.remove("system-monitor")
    assert message is not None
    assert "ships with the app" in message
    assert library.view("system-monitor").plugin.bundled is True
    assert library.official_note() == OFFICIAL_NOTE
    assert "GitHub" in library.official_note()
    archive = tmp_path / "bad.zip"
    archive.write_bytes(b"not a zip")
    assert "not a zip" in (library.install_zip(archive) or "")
    _zip(archive, {"id": "system-monitor", "name": "Other", "version": "1", "fields": [{"id": "x", "label": "X"}]})
    assert "ships with the app" in (library.install_zip(archive) or "")
