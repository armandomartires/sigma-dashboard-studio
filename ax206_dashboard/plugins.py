"""Data-source plugins that supply designer widgets.

System Monitor and Weather API have live readers. Other plugins are catalogs.
A zip whose top file is plugin.json can be
installed into the library folder. Official plugins from GitHub are not
loaded yet. Enablement and per-sensor names live in plugins.json.
"""

from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path

_SLUG = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
LEAF_KINDS = ("GAUGE", "READOUT", "METER", "SPARKLINE", "CLOCK", "TEXT")
KINDS = LEAF_KINDS + ('COMPOUND',)
SMOOTHING = ("OFF", "AVERAGE OF 3", "AVERAGE OF 5")
OFFICIAL_NOTE = "Official plugins from GitHub are not available yet."


@dataclass(frozen=True)
class Field:
    id: str
    label: str
    kind: str
    unit: str
    source: str
    value: str
    accent: str = "#e8ecef"
    refresh: str = "1000MS"
    caution: str = ""
    critical: str = ""
    group: str = ""
    path: str = ""


@dataclass(frozen=True)
class Plugin:
    id: str
    name: str
    version: str
    origin: str
    fields: tuple[Field, ...]
    bundled: bool = False
    default: bool = False
    kind: str = "local"


@dataclass(frozen=True)
class FieldView:
    field: Field
    display: str
    smoothing: str
    sample_ms: int
    picker: bool
    include_ipv6: bool = False
    plugin_id: str = ''


@dataclass(frozen=True)
class PluginView:
    plugin: Plugin
    enabled: bool
    fields: tuple[FieldView, ...]


def bundled_plugins() -> tuple[Plugin, ...]:
    """Plugins installed with the application. System monitor is first."""

    return (_SYSTEM, _WEATHER, _BASIC)


def system_monitor() -> Plugin:
    return _SYSTEM


def field_sources() -> tuple[str, ...]:
    seen: list[str] = []
    for plugin in bundled_plugins():
        for field in plugin.fields:
            if field.source not in seen:
                seen.append(field.source)
    return tuple(seen)


def find_field(plugin_id: str, field_id: str) -> tuple[Plugin, Field]:
    for plugin in bundled_plugins():
        if plugin.id != plugin_id:
            continue
        for field in plugin.fields:
            if field.id == field_id:
                return plugin, field
    raise KeyError(f"{plugin_id}:{field_id}")


class PluginLibrary:
    """Bundled plugins plus zip plugins, with enable and sensor settings."""

    def __init__(self, state_path: Path | None, folder: Path | None) -> None:
        self.state_path = None if state_path is None else Path(state_path)
        self.folder = None if folder is None else Path(folder)
        self.load_error = ""
        self._enabled: dict[str, bool] = {}
        self._fields: dict[str, dict] = {}
        self._installed: dict[str, Plugin] = {}
        self._readings: dict[str, object] = {}
        self._discovered: dict[str, Field] = {}
        self.include_ipv6 = False
        from ax206_dashboard.weather import configuration
        self.weather = configuration()
        self._load_state()
        self._load_installed()

    def views(self) -> tuple[PluginView, ...]:
        rows = []
        for plugin in self._catalog():
            fields = tuple(self._field_view(plugin, field) for field in plugin.fields)
            rows.append(PluginView(plugin, self._enabled.get(plugin.id, True), fields))
        return tuple(rows)

    def view(self, plugin_id: str) -> PluginView:
        for row in self.views():
            if row.plugin.id == plugin_id:
                return row
        raise KeyError(plugin_id)

    def picker_plugins(self) -> tuple[Plugin, ...]:
        """Enabled plugins, limited to sensors that stay in the widget picker."""

        chosen = []
        for row in self.views():
            if not row.enabled:
                continue
            fields = []
            for item in row.fields:
                if not item.picker:
                    continue
                value = item.field.value
                reading = self.reading(row.plugin.id, item.field.id)
                if reading is not None and getattr(reading, "value", ""):
                    value = reading.value
                fields.append(replace(item.field, label=item.display, value=value, refresh=f"{item.sample_ms}MS"))
            if fields:
                chosen.append(replace(row.plugin, fields=tuple(fields)))
        return tuple(chosen)

    def sources(self) -> tuple[str, ...]:
        seen: list[str] = []
        for plugin in self.picker_plugins():
            for field in plugin.fields:
                if field.source not in seen:
                    seen.append(field.source)
        return tuple(seen) or field_sources()

    def find(self, plugin_id: str, field_id: str) -> tuple[Plugin, Field]:
        for plugin in self.picker_plugins():
            if plugin.id != plugin_id:
                continue
            for field in plugin.fields:
                if field.id == field_id:
                    return plugin, field
        raise KeyError(f"{plugin_id}:{field_id}")

    def remember(self, plugin_id: str, field_id: str, reading: object) -> None:
        self._readings[f"{plugin_id}/{field_id}"] = reading

    def discover(self, fields) -> bool:
        changed = False
        base = {field.id for field in system_monitor().fields}
        for field in fields:
            if field.id not in base and self._discovered.get(field.id) != field:
                self._discovered[field.id] = field
                changed = True
        return changed

    def reading(self, plugin_id: str, field_id: str, *, raw=False):
        reading = self._readings.get(f"{plugin_id}/{field_id}")
        if not raw and plugin_id == 'system-monitor' and reading is not None and (field_id == 'network-interfaces' or
                field_id.startswith('interface-') and field_id.endswith('-ip')):
            from ax206_dashboard.network_display import address_text
            source = 'NETWORK INTERFACES' if field_id == 'network-interfaces' else (
                '/NET/INTERFACE/IP' if field_id.startswith('interface-') and field_id.endswith('-ip') else '')
            value = address_text(reading.value, source, self.include_ipv6)
            if value != reading.value:
                return replace(reading, value=value)
        return reading

    def set_include_ipv6(self, on: bool) -> str | None:
        self.include_ipv6 = bool(on)
        return self._persist()

    def set_weather(self, **changes):
        from ax206_dashboard.weather import configuration
        try:
            config = configuration(dict(self.weather, **changes))
        except ValueError as exc:
            return str(exc)
        previous = self.weather
        self.weather = config
        error = self._persist()
        if error:
            self.weather = previous
        return error

    def set_enabled(self, plugin_id: str, on: bool) -> str | None:
        if plugin_id not in {plugin.id for plugin in self._catalog()}:
            return "Unknown plugin."
        self._enabled[plugin_id] = bool(on)
        return self._persist()

    def set_field(
        self,
        plugin_id: str,
        field_id: str,
        *,
        display: str | None = None,
        smoothing: str | None = None,
        sample_ms: int | None = None,
        picker: bool | None = None,
    ) -> str | None:
        try:
            row = self.view(plugin_id)
        except KeyError:
            return "Unknown plugin."
        current = next((item for item in row.fields if item.field.id == field_id), None)
        if current is None:
            return "Unknown sensor."
        name = current.display if display is None else display.strip()
        if not name or len(name) > 32:
            return "Display name must be 1 to 32 characters."
        chosen = current.smoothing if smoothing is None else smoothing
        if chosen not in SMOOTHING:
            return "Unknown smoothing."
        interval = current.sample_ms if sample_ms is None else int(sample_ms)
        if plugin_id == 'weather':
            interval = 600000
            chosen = 'OFF'
        elif interval < 100 or interval > 60000:
            return "Sample interval must be from 100 to 60000 ms."
        if plugin_id == 'system-monitor' and interval < 1000:
            return 'System monitor samples at most once per second (1000 ms).'
        shown = current.picker if picker is None else bool(picker)
        self._fields[f"{plugin_id}/{field_id}"] = {
            "display": name,
            "smoothing": chosen,
            "sample_ms": interval,
            "picker": shown,
        }
        return self._persist()

    def install_zip(self, path: Path) -> str | None:
        """Copy plugin.json out of a zip. Nothing in the archive is executed."""

        if self.folder is None:
            return "Choose a library folder before installing a plugin."
        try:
            plugin = _read_zip(Path(path))
        except ValueError as exc:
            return str(exc)
        if any(item.id == plugin.id for item in bundled_plugins()):
            return "That id belongs to a plugin that ships with the app."
        target = self.folder / plugin.id
        try:
            target.mkdir(parents=True, exist_ok=True)
            (target / "plugin.json").write_text(_dump_plugin(plugin), encoding="utf-8")
        except OSError as exc:
            return f"Could not install the plugin: {exc}"
        self._installed[plugin.id] = plugin
        self._enabled.setdefault(plugin.id, True)
        error = self._persist()
        if error:
            return error
        return None

    def remove(self, plugin_id: str) -> str | None:
        bundled = {plugin.id for plugin in bundled_plugins()}
        if plugin_id in bundled:
            return "This plugin ships with the app. Turn Enabled off to hide its widgets."
        if plugin_id not in self._installed:
            return "Unknown plugin."
        folder = None if self.folder is None else self.folder / plugin_id
        try:
            if folder is not None and folder.exists():
                for child in folder.iterdir():
                    child.unlink()
                folder.rmdir()
        except OSError as exc:
            return f"Could not remove the plugin: {exc}"
        self._installed.pop(plugin_id, None)
        self._enabled.pop(plugin_id, None)
        for key in [key for key in self._fields if key.startswith(f"{plugin_id}/")]:
            self._fields.pop(key, None)
        for key in [key for key in self._readings if key.startswith(f"{plugin_id}/")]:
            self._readings.pop(key, None)
        return self._persist()

    def official_note(self) -> str:
        return OFFICIAL_NOTE

    def _catalog(self) -> tuple[Plugin, ...]:
        bundled = tuple(replace(plugin, fields=plugin.fields + tuple(self._discovered.values()))
                        if plugin.id == 'system-monitor' else plugin for plugin in bundled_plugins())
        return bundled + tuple(self._installed[key] for key in sorted(self._installed))

    def _field_view(self, plugin: Plugin, field: Field) -> FieldView:
        saved = self._fields.get(f"{plugin.id}/{field.id}", {})
        display = saved.get("display") or field.label
        smoothing = saved.get("smoothing") or "OFF"
        if smoothing not in SMOOTHING:
            smoothing = "OFF"
        sample_ms = saved.get("sample_ms")
        if not isinstance(sample_ms, int):
            sample_ms = _refresh_ms(field.refresh)
        if plugin.id == 'system-monitor':
            sample_ms = max(1000, sample_ms)
        if plugin.id == 'weather':
            sample_ms = 600000
            smoothing = 'OFF'
        picker = saved.get("picker")
        if not isinstance(picker, bool):
            picker = True
        return FieldView(field, str(display), smoothing, int(sample_ms), picker, self.include_ipv6, plugin.id)

    def _load_state(self) -> None:
        if self.state_path is None or not self.state_path.exists():
            return
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeError) as exc:
            self.load_error = f"Could not read {self.state_path.name}: {exc}"
            return
        if not isinstance(raw, dict):
            self.load_error = f"Could not read {self.state_path.name}: plugins must be an object"
            return
        enabled = raw.get("enabled", {})
        fields = raw.get("fields", {})
        self.include_ipv6 = raw.get('include_ipv6') is True
        from ax206_dashboard.weather import configuration
        try:
            self.weather = configuration(raw.get('weather'))
        except ValueError:
            saved_weather = raw.get('weather')
            self.weather = configuration({key: saved_weather.get(key, True) for key in ('automatic', 'enabled')}
                                         if isinstance(saved_weather, dict) else None)
        if isinstance(enabled, dict):
            self._enabled = {str(key): bool(value) for key, value in enabled.items()}
        if isinstance(fields, dict):
            self._fields = {str(key): value for key, value in fields.items() if isinstance(value, dict)}

    def _load_installed(self) -> None:
        if self.folder is None or not self.folder.is_dir():
            return
        bundled = {plugin.id for plugin in bundled_plugins()}
        try:
            folders = sorted(path for path in self.folder.iterdir() if path.is_dir())
        except OSError as exc:
            self.load_error = f"Could not read plugins: {exc}"
            return
        for folder in folders:
            manifest = folder / "plugin.json"
            if not manifest.is_file():
                continue
            try:
                plugin = _plugin_from_json(json.loads(manifest.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError, UnicodeError, ValueError):
                continue
            if plugin.id in bundled or plugin.id != folder.name:
                continue
            self._installed[plugin.id] = plugin

    def _persist(self) -> str | None:
        if self.state_path is None:
            return None
        body = {"enabled": self._enabled, "fields": self._fields, 'include_ipv6': self.include_ipv6, 'weather': self.weather}
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.state_path.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
            temporary.replace(self.state_path)
        except OSError as exc:
            return f"Could not save plugins: {exc}"
        return None


def _refresh_ms(text: str) -> int:
    digits = "".join(character for character in text if character.isdigit())
    value = int(digits) if digits else 1000
    return min(60000, max(100, value))


def _read_zip(path: Path) -> Plugin:
    try:
        with zipfile.ZipFile(path) as archive:
            name = _manifest_name(archive.namelist())
            if name is None:
                raise ValueError("The zip needs a plugin.json at the top.")
            payload = archive.read(name)
    except zipfile.BadZipFile as exc:
        raise ValueError("That file is not a zip archive.") from exc
    except OSError as exc:
        raise ValueError(f"Could not read the zip: {exc}") from exc
    try:
        raw = json.loads(payload.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("plugin.json is not valid JSON.") from exc
    return _plugin_from_json(raw)


def _manifest_name(names: list[str]) -> str | None:
    cleaned = [name.replace("\\", "/").lstrip("/") for name in names]
    if "plugin.json" in cleaned:
        return names[cleaned.index("plugin.json")]
    nested = [
        names[index]
        for index, name in enumerate(cleaned)
        if name.count("/") == 1 and name.endswith("/plugin.json") and ".." not in name.split("/")
    ]
    if len(nested) == 1:
        return nested[0]
    return None


def _plugin_from_json(raw: object) -> Plugin:
    if not isinstance(raw, dict):
        raise ValueError("plugin.json must be an object.")
    ident = raw.get("id")
    name = raw.get("name")
    version = raw.get("version")
    origin = raw.get("origin", "API")
    kind = raw.get("kind", "api")
    fields = raw.get("fields")
    if not isinstance(ident, str) or not _SLUG.match(ident):
        raise ValueError("Plugin id must be a lowercase slug.")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 40:
        raise ValueError("Plugin name must be 1 to 40 characters.")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("Plugin version is missing.")
    if not isinstance(origin, str) or not origin.strip():
        raise ValueError("Plugin origin is missing.")
    if kind not in ("local", "api"):
        raise ValueError("Plugin kind must be local or api.")
    if not isinstance(fields, list) or not fields:
        raise ValueError("Plugin needs at least one sensor.")
    parsed = tuple(_field_from_json(item) for item in fields)
    seen: set[str] = set()
    for field in parsed:
        if field.id in seen:
            raise ValueError(f"Repeated sensor id {field.id}.")
        seen.add(field.id)
    return Plugin(ident, name.strip().upper(), _version(version), origin.strip().upper(), parsed, kind=kind)


def _field_from_json(raw: object) -> Field:
    if not isinstance(raw, dict):
        raise ValueError("A sensor must be an object.")
    ident = raw.get("id")
    label = raw.get("label")
    kind = raw.get("kind", "READOUT")
    unit = raw.get("unit", "")
    source = raw.get("source")
    value = raw.get("value", "")
    if not isinstance(ident, str) or not _SLUG.match(ident):
        raise ValueError("Sensor id must be a lowercase slug.")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("Sensor label is missing.")
    if kind not in LEAF_KINDS:
        raise ValueError(f"Unknown sensor kind {kind}.")
    if not isinstance(unit, str) or not isinstance(value, str):
        raise ValueError("Sensor unit and value must be text.")
    if not isinstance(source, str) or not source.strip():
        source = label.strip().upper()
    group = raw.get("group", "")
    path = raw.get("path", "")
    refresh = raw.get("refresh", "1000MS")
    if not isinstance(group, str) or not isinstance(path, str) or not isinstance(refresh, str):
        raise ValueError("Sensor group, path, and refresh must be text.")
    return Field(
        ident,
        label.strip().upper(),
        kind,
        unit,
        source.strip().upper(),
        value,
        refresh=refresh or "1000MS",
        group=group.strip().upper(),
        path=path.strip(),
    )


def _version(text: str) -> str:
    cleaned = text.strip().upper()
    if cleaned.startswith("V"):
        return cleaned
    return f"V{cleaned}"


def _dump_plugin(plugin: Plugin) -> str:
    fields = []
    for field in plugin.fields:
        fields.append(
            {
                "id": field.id,
                "label": field.label,
                "kind": field.kind,
                "unit": field.unit,
                "source": field.source,
                "value": field.value,
                "group": field.group,
                "path": field.path,
                "refresh": field.refresh,
            }
        )
    body = {
        "id": plugin.id,
        "name": plugin.name,
        "version": plugin.version,
        "origin": plugin.origin,
        "kind": plugin.kind,
        "fields": fields,
    }
    return json.dumps(body, indent=2) + "\n"


_WHITE = "#e8ecef"
_CYAN = "#7fe7ff"
_AMBER = "#ffc857"

_SYSTEM = Plugin(
    "system-monitor",
    "SYSTEM MONITOR",
    "V1.1",
    "LOCAL SENSORS",
    (
        Field("cpu-load", "CPU LOAD", "GAUGE", "%", "CPU LOAD %", "17", _WHITE, "1000MS", "70", "90", "PROCESSOR", "/cpu/0/load"),
        Field("cpu-temp", "CPU TEMP", "READOUT", "°C", "CPU TEMP °C", "58.2", _WHITE, "2000MS", "70", "90", "PROCESSOR", "/cpu/0/temp"),
        Field("gpu-load", "GPU LOAD", "GAUGE", "%", "GPU LOAD %", "62", _WHITE, "1000MS", "70", "90", "GRAPHICS", "/gpu/0/load"),
        Field("gpu-temp", "GPU TEMP", "READOUT", "°C", "GPU TEMP °C", "54", _WHITE, "2000MS", "70", "90", "GRAPHICS", "/gpu/0/temp"),
        Field("ram", "RAM USED", "METER", "%", "RAM USED", "37", _WHITE, "5000MS", "80", "95", "MEMORY & STORAGE", "/mem/0/used"),
        Field("disk", "DISK C:", "METER", "%", "DISK C:", "71", _AMBER, "5000MS", "80", "95", "MEMORY & STORAGE", "/disk/c/used"),
        Field("net", "NET DOWN", "SPARKLINE", "MB/S", "NET DOWN", "114.6", _CYAN, "1000MS", group="NETWORK", path="/net/0/down"),
        Field("net-up", "NET UP", "SPARKLINE", "MB/S", "NET UP", "6.1", _CYAN, "1000MS", group="NETWORK", path="/net/0/up"),
        Field("fan", "FAN 1", "READOUT", "RPM", "FAN 1", "980", _WHITE, "1000MS", group="COOLING", path="/fan/0"),
        Field("clock", "LOCAL TIME", "CLOCK", "", "LOCAL TIME", "14:41:23", _WHITE, "1000MS", group="SYSTEM", path="/host/clock"),
        Field("host", "HOST NAME", "TEXT", "", "HOST NAME", "—", _WHITE, "10000MS", group="SYSTEM", path="/host/name"),
        Field('uptime', 'SYSTEM UPTIME', 'READOUT', '', 'SYSTEM UPTIME', '—', _WHITE, '1000MS', group='SYSTEM', path='/host/uptime'),
        Field("cpu-cores", "CPU PHYSICAL CORES", "READOUT", "cores", "CPU PHYSICAL CORES", "0", group="PROCESSOR", path="/cpu/cores"),
        Field("cpu-threads", "CPU LOGICAL THREADS", "READOUT", "threads", "CPU LOGICAL THREADS", "0", group="PROCESSOR", path="/cpu/threads"),
        Field("gpu-cores", "GPU CUDA CORES", "READOUT", "cores", "GPU CUDA CORES", "0", group="GRAPHICS", path="/gpu/0/cores"),
        Field("ram-total", "RAM TOTAL", "READOUT", "GiB", "RAM TOTAL GiB", "0", group="MEMORY", path="/mem/total"),
        Field("ram-used", "RAM USED (GiB)", "READOUT", "GiB", "RAM USED GiB", "0.00", group="MEMORY", path="/mem/used"),
        Field("vram-total", "VRAM TOTAL", "READOUT", "GiB", "VRAM TOTAL GiB", "0", group="GRAPHICS", path="/gpu/0/memory/total"),
        Field("vram-used", "VRAM USED", "READOUT", "GiB", "VRAM USED GiB", "0.00", group="GRAPHICS", path="/gpu/0/memory/used"),
        Field("network-interfaces", "NETWORK INTERFACES", "TEXT", "", "NETWORK INTERFACES", "—", group="NETWORK INTERFACES", path="/net/interfaces"),
    ),
    bundled=True,
    default=True,
)

_WEATHER = Plugin(
    "weather",
    "WEATHER API",
    "V1.0",
    "API",
    (Field("outdoor", "OUTDOOR", "READOUT", "°C", "OUTDOOR °C", "—", _CYAN, "600000MS"),),
    kind="api",
)

_BASIC = Plugin(
    "basic",
    "SYSTEM INFO",
    "V1.0",
    "LOCAL",
    (Field("host", "HOST", "TEXT", "", "HOST NAME", "—", _WHITE, "10000MS"),),
    kind="api",
)
