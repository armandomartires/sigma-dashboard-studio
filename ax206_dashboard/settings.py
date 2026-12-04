"""Local preferences. `settings.json` in the working directory."""

from __future__ import annotations

import json
from pathlib import Path

from ax206_dashboard.log import apply_level, normalize_level
from ax206_dashboard.compound_preferences import clean_view_preferences, clean_pan_positions, clean_pan_center, valid_editor_id, PAN_LIMIT
from ax206_dashboard.theme import _choice

# Night ops is the factory theme. Auto, Daylight, and High contrast are choices.
APPEARANCE_DEFAULTS = {
    "theme": "dark",
    "density": "comfortable",
    "language": "en",
    "units": "metric",
    "time_format": "24",
    "reduce_motion": False,
    "show_canvas_grid": True,
    "mark_example_data": True,
}
DENSITIES = ("comfortable", "compact")
LANGUAGES = ("en",)
UNITS = ("metric", "imperial")
TIME_FORMATS = ("24", "12")
UPDATE_CHANNELS = ("stable", "beta")
GENERAL_TOGGLES = (
    "start_with_os",
    "start_minimized",
    "keep_in_tray",
    "restore_dashboards",
    "download_updates",
)


def default_library_folder() -> str:
    return str(Path.home() / "Documents" / "AX206 Studio")


# Pictured values from the Developer mockup. Stored only: no overlays, virtual
# panels, automation server, or firmware write.
DEVELOPER_DEFAULTS = {
    "show_fps": True,
    "highlight_redraw": False,
    "widget_bounds": False,
    "code_widgets": True,
    "experimental": False,
    "virtual_displays": 2,
    "automation_api": True,
    "access_token": "",
}
DEVELOPER_TOGGLES = (
    "show_fps",
    "highlight_redraw",
    "widget_bounds",
    "code_widgets",
    "experimental",
    "automation_api",
)
AUTOMATION_ENDPOINT = "http://127.0.0.1:47207/v1"

# Startup/tray/session preferences are applied by DesktopRuntime. Update
# preferences are retained for compatibility; no release feed is configured.
GENERAL_DEFAULTS = {
    "start_with_os": True,
    "start_minimized": True,
    "keep_in_tray": True,
    "restore_dashboards": True,
    "update_channel": "stable",
    "download_updates": True,
    "library_folder": default_library_folder(),
}

# Pictured logging choices. The level still applies only while developer mode is on.
# Folder, size, and retention are used the next time logging starts.
LOGGING_DEFAULTS = {
    "log_folder": "logs",
    "max_file_mb": 10,
    "keep_days": 14,
    "log_usb_traffic": False,
}
DISPLAY_TOGGLES = (
    "reconnect_displays",
    "night_schedule",
    "changed_frames_only",
)
SLEEP_BEHAVIORS = ("clock", "off", "keep")
# Stored only. Nothing here writes backlight, frame rate, or sleep behavior to a panel.
PER_DISPLAY_BACKLIGHT = -1
NIGHT_SCHEDULE_DEFAULTS = {"night_start": "23:00", "night_end": "07:00", "night_brightness_cap": 10}
DISPLAY_DEFAULTS = {
    "default_backlight": 80,
    "frame_rate_cap": 10,
    "dim_after_minutes": 15,
    "sleep_behavior": "clock",
    "reconnect_displays": True,
    "night_schedule": False,
    "changed_frames_only": True,
}
PRIVACY_TOGGLES = (
    "allow_remote_sources",
    "send_usage_statistics",
    "send_crash_reports",
)
PROXY_MODES = ("system", "none", "manual")
# Stored only. Nothing listens on the port, and nothing is sent.
PRIVACY_DEFAULTS = {
    "allow_remote_sources": True,
    "send_usage_statistics": False,
    "send_crash_reports": False,
    "proxy_mode": "system",
    "host_agent_port": 47206,
}


class AppSettings:
    def __init__(self, path: Path | None) -> None:
        self.path = None if path is None else Path(path)
        self.logging_level = "INFO"
        self.developer_mode = False
        self.mosaics: list[dict] = []
        self.compound_editor_view = clean_view_preferences({})
        self.compound_editor_pans = {}
        for key, value in APPEARANCE_DEFAULTS.items():
            setattr(self, key, value)
        for key, value in GENERAL_DEFAULTS.items():
            setattr(self, key, value)
        for key, value in DEVELOPER_DEFAULTS.items():
            setattr(self, key, value)
        for key, value in LOGGING_DEFAULTS.items():
            setattr(self, key, value)
        for key, value in DISPLAY_DEFAULTS.items():
            setattr(self, key, value)
        for key, value in PRIVACY_DEFAULTS.items():
            setattr(self, key, value)
        self.load_error = ""
        if self.path is not None and self.path.exists():
            try:
                self._read()
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                self.load_error = f"Could not read {self.path.name}: {exc}"

    def set_logging_level(self, level: str) -> str | None:
        try:
            name = normalize_level(level)
        except ValueError as exc:
            return str(exc)
        self.logging_level = name
        apply_level(self.effective_level())
        return self._persist()

    def set_developer_mode(self, on: bool) -> str | None:
        """On traces interface actions. The chosen level applies only then."""

        self.developer_mode = bool(on)
        if self.developer_mode:
            self.logging_level = "DEBUG"
        apply_level(self.effective_level())
        return self._persist()

    def set_theme(self, theme: str) -> str | None:
        return self.set_appearance(theme=theme)

    def set_compound_editor_view(self, **fields) -> str | None:
        try:
            checked = clean_view_preferences({**self.compound_editor_view, **fields}, strict=True)
        except ValueError as exc:
            return str(exc)
        # Keep usable preferences in memory even if disk persistence fails.
        self.compound_editor_view = checked
        return self._persist()

    def set_compound_editor_pan(self, ident, center, *, persist=True) -> str | None:
        if not valid_editor_id(ident):
            return 'Invalid compound editor identity.'
        try:
            checked = clean_pan_center(center)
        except ValueError as exc:
            return str(exc)
        pans = dict(self.compound_editor_pans)
        pans.pop(ident, None)
        pans[ident] = checked
        self.compound_editor_pans = dict(list(pans.items())[-PAN_LIMIT:])
        return self._persist() if persist else None

    def set_appearance(self, **fields) -> str | None:
        unknown = set(fields) - set(APPEARANCE_DEFAULTS)
        if unknown:
            return "unknown appearance setting"
        try:
            checked = {key: _appearance_value(key, value) for key, value in fields.items()}
        except ValueError as exc:
            return str(exc)
        for key, value in checked.items():
            setattr(self, key, value)
        return self._persist()

    def reset_appearance(self) -> str | None:
        """Restore the Appearance section. Logging, developer mode, and mosaics stay."""

        for key, value in APPEARANCE_DEFAULTS.items():
            setattr(self, key, value)
        return self._persist()

    def set_general(self, **fields) -> str | None:
        unknown = set(fields) - set(GENERAL_DEFAULTS)
        if unknown:
            return "unknown general setting"
        try:
            checked = {key: _general_value(key, value) for key, value in fields.items()}
        except ValueError as exc:
            return str(exc)
        previous = {key: getattr(self, key) for key in checked}
        for key, value in checked.items():
            setattr(self, key, value)
        error = self._persist()
        if error:
            for key, value in previous.items():
                setattr(self, key, value)
        return error

    def reset_general(self) -> str | None:
        """Restore the General section. Appearance, logging, developer mode, and mosaics stay."""

        return self.set_general(**GENERAL_DEFAULTS)

    def set_logging(self, **fields) -> str | None:
        unknown = set(fields) - set(LOGGING_DEFAULTS)
        if unknown:
            return "unknown logging setting"
        try:
            checked = {key: _logging_value(key, value) for key, value in fields.items()}
        except ValueError as exc:
            return str(exc)
        for key, value in checked.items():
            setattr(self, key, value)
        return self._persist()

    def reset_logging(self) -> str | None:
        """Restore the Logging section, including INFO. Developer mode stays."""

        self.logging_level = "INFO"
        for key, value in LOGGING_DEFAULTS.items():
            setattr(self, key, value)
        apply_level(self.effective_level())
        return self._persist()

    def set_displays(self, **fields) -> str | None:
        unknown = set(fields) - set(DISPLAY_DEFAULTS)
        if unknown:
            return "unknown display setting"
        try:
            checked = {key: _display_value(key, value) for key, value in fields.items()}
        except ValueError as exc:
            return str(exc)
        for key, value in checked.items():
            setattr(self, key, value)
        return self._persist()

    def reset_displays(self) -> str | None:
        """Restore Displays & USB. Other sections stay. No panel is written."""

        for key, value in DISPLAY_DEFAULTS.items():
            setattr(self, key, value)
        return self._persist()

    def set_privacy(self, **fields) -> str | None:
        unknown = set(fields) - set(PRIVACY_DEFAULTS)
        if unknown:
            return "unknown privacy setting"
        try:
            checked = {key: _privacy_value(key, value) for key, value in fields.items()}
        except ValueError as exc:
            return str(exc)
        for key, value in checked.items():
            setattr(self, key, value)
        return self._persist()

    def reset_privacy(self) -> str | None:
        """Restore Data & Privacy. The access token and other sections stay."""

        for key, value in PRIVACY_DEFAULTS.items():
            setattr(self, key, value)
        return self._persist()

    def set_developer(self, **fields) -> str | None:
        unknown = set(fields) - set(DEVELOPER_DEFAULTS)
        if unknown:
            return "unknown developer setting"
        try:
            checked = {key: _developer_value(key, value) for key, value in fields.items()}
        except ValueError as exc:
            return str(exc)
        for key, value in checked.items():
            setattr(self, key, value)
        return self._persist()

    def reset_developer(self) -> str | None:
        """Restore the Developer section and turn mode off. The saved logging level stays."""

        for key, value in DEVELOPER_DEFAULTS.items():
            setattr(self, key, value)
        self.developer_mode = False
        apply_level(self.effective_level())
        return self._persist()

    def diagnostic_document(self) -> dict:
        body = self._document()
        body["access_token"] = ""
        return body

    def effective_level(self) -> str:
        if self.developer_mode:
            return self.logging_level
        return "WARNING"

    def import_from(self, path: Path) -> str | None:
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return f"Could not import settings: {exc}"
        return self.apply_document(raw)

    def export_to(self, path: Path) -> str | None:
        destination = Path(path)
        if self.path is not None and destination.resolve() == self.path.resolve():
            return self._persist()
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(self._document_text(), encoding="utf-8")
        except OSError as exc:
            return f"Could not export settings: {exc}"
        return None

    def apply_document(self, raw: object) -> str | None:
        try:
            fields = _parsed(raw)
        except ValueError as exc:
            return str(exc)
        previous = self._document()
        self._apply_fields(fields)
        error = self._persist()
        if error:
            self._apply_fields(_parsed(previous))
        return error

    def _read(self) -> None:
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self._apply_fields(_parsed(raw))

    def _apply_fields(self, fields: dict) -> None:
        self.logging_level = fields["logging_level"]
        self.developer_mode = fields["developer_mode"]
        self.mosaics = fields["mosaics"]
        self.compound_editor_view = dict(fields['compound_editor_view'])
        self.compound_editor_pans = clean_pan_positions(fields['compound_editor_pans'])
        for key in APPEARANCE_DEFAULTS:
            setattr(self, key, fields[key])
        for key in GENERAL_DEFAULTS:
            setattr(self, key, fields[key])
        for key in DEVELOPER_DEFAULTS:
            setattr(self, key, fields[key])
        for key in LOGGING_DEFAULTS:
            setattr(self, key, fields[key])
        for key in DISPLAY_DEFAULTS:
            setattr(self, key, fields[key])
        for key in PRIVACY_DEFAULTS:
            setattr(self, key, fields[key])

    def save_mosaics(self, mosaics: list[dict]) -> str | None:
        previous = self.mosaics
        self.mosaics = list(mosaics)
        error = self._persist()
        if error is not None:
            self.mosaics = previous
        return error

    def _persist(self) -> str | None:
        if self.path is None:
            return None
        try:
            self._write()
        except OSError as exc:
            return f"Could not save settings: {exc}"
        return None

    def _document(self) -> dict:
        body = {
            "logging_level": self.logging_level,
            "developer_mode": self.developer_mode,
        }
        for key in APPEARANCE_DEFAULTS:
            body[key] = getattr(self, key)
        for key in GENERAL_DEFAULTS:
            body[key] = getattr(self, key)
        for key in DEVELOPER_DEFAULTS:
            body[key] = getattr(self, key)
        for key in LOGGING_DEFAULTS:
            body[key] = getattr(self, key)
        for key in DISPLAY_DEFAULTS:
            body[key] = getattr(self, key)
        for key in PRIVACY_DEFAULTS:
            body[key] = getattr(self, key)
        body["mosaics"] = self.mosaics
        body['compound_editor_view'] = dict(self.compound_editor_view)
        body['compound_editor_pans'] = {key: list(center) for key, center in self.compound_editor_pans.items()}
        return body

    def _document_text(self) -> str:
        return json.dumps(self._document(), indent=2) + "\n"

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(self._document_text(), encoding="utf-8")
        temporary.replace(self.path)


def _parsed(raw: object) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("settings must be an object")
    level = raw.get("logging_level", "INFO")
    if not isinstance(level, str):
        raise ValueError("logging_level must be text")
    mode = raw.get("developer_mode", False)
    if not isinstance(mode, bool):
        raise ValueError("developer_mode must be true or false")
    mosaics = raw.get("mosaics", [])
    if not isinstance(mosaics, list) or any(not isinstance(item, dict) for item in mosaics):
        raise ValueError("mosaics must be a list of objects")
    fields = {
        "logging_level": normalize_level(level),
        "developer_mode": mode,
        "mosaics": mosaics,
        "compound_editor_view": clean_view_preferences(raw.get('compound_editor_view', {})),
        "compound_editor_pans": clean_pan_positions(raw.get('compound_editor_pans', {})),
    }
    groups = (
        *APPEARANCE_DEFAULTS.items(),
        *GENERAL_DEFAULTS.items(),
        *DEVELOPER_DEFAULTS.items(),
        *LOGGING_DEFAULTS.items(),
        *DISPLAY_DEFAULTS.items(),
        *PRIVACY_DEFAULTS.items(),
    )
    checkers = (
        (APPEARANCE_DEFAULTS, _appearance_value),
        (GENERAL_DEFAULTS, _general_value),
        (DEVELOPER_DEFAULTS, _developer_value),
        (LOGGING_DEFAULTS, _logging_value),
        (DISPLAY_DEFAULTS, _display_value),
        (PRIVACY_DEFAULTS, _privacy_value),
    )
    for key, default in groups:
        if key not in raw:
            fields[key] = default
            continue
        checker = next(fn for group, fn in checkers if key in group)
        fields[key] = checker(key, raw[key])
    return fields


def _appearance_value(key: str, value: object):
    if key == "theme":
        if not isinstance(value, str):
            raise ValueError("theme must be text")
        return _choice(value)
    if key == "density":
        return _member(value, DENSITIES, "density must be comfortable or compact")
    if key == "language":
        return _member(value, LANGUAGES, "language must be en")
    if key == "units":
        return _member(value, UNITS, "units must be metric or imperial")
    if key == "time_format":
        return _member(value, TIME_FORMATS, "time format must be 24 or 12")
    if key in ("reduce_motion", "show_canvas_grid", "mark_example_data"):
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
        return value
    raise ValueError("unknown appearance setting")


def _developer_value(key: str, value: object):
    if key in DEVELOPER_TOGGLES:
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
        return value
    if key == "virtual_displays":
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 8:
            raise ValueError("virtual displays must be from 0 to 8")
        return value
    if key == "access_token":
        if not isinstance(value, str) or "\x00" in value or len(value) > 128:
            raise ValueError("access token must be text")
        return value
    raise ValueError("unknown developer setting")


def _general_value(key: str, value: object):
    if key in GENERAL_TOGGLES:
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
        return value
    if key == "update_channel":
        return _member(value, UPDATE_CHANNELS, "update channel must be stable or beta")
    if key == "library_folder":
        if not isinstance(value, str) or "\x00" in value or not value.strip():
            raise ValueError("library folder must be a path")
        return str(Path(value.strip()))
    raise ValueError("unknown general setting")


def _logging_value(key: str, value: object):
    if key == "log_usb_traffic":
        if not isinstance(value, bool):
            raise ValueError("log_usb_traffic must be true or false")
        return value
    if key == "log_folder":
        if not isinstance(value, str) or "\x00" in value or not value.strip():
            raise ValueError("log folder must be a path")
        return str(Path(value.strip()))
    if key == "max_file_mb":
        return _bounded_int(value, 1, 50, "max file size must be from 1 to 50 MB")
    if key == "keep_days":
        return _bounded_int(value, 1, 90, "keep logs must be from 1 to 90 days")
    raise ValueError("unknown logging setting")


def _display_value(key: str, value: object):
    if key in DISPLAY_TOGGLES:
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
        return value
    if key == "default_backlight":
        return _bounded_int(value, 0, 100, "default backlight must be from 0 to 100")
    if key == "frame_rate_cap":
        return _bounded_int(value, 1, 30, "frame rate cap must be from 1 to 30")
    if key == "dim_after_minutes":
        return _bounded_int(value, 0, 60, "dim when idle must be from 0 to 60 minutes")
    if key == "sleep_behavior":
        return _member(value, SLEEP_BEHAVIORS, "sleep behavior must be clock, off, or keep")
    raise ValueError("unknown display setting")


def _privacy_value(key: str, value: object):
    if key in PRIVACY_TOGGLES:
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
        return value
    if key == "proxy_mode":
        return _member(value, PROXY_MODES, "proxy must be system, none, or manual")
    if key == "host_agent_port":
        return _bounded_int(value, 1024, 65535, "host agent port must be from 1024 to 65535")
    raise ValueError("unknown privacy setting")


def log_folder_caption(path: str) -> str:
    return str(Path(path).resolve()).upper()


def secrets_caption(token: str) -> str:
    if token:
        return "1 ACCESS TOKEN"
    return "NONE STORED"


def default_cache_folder() -> Path:
    return Path("cache")


def cache_size(folder: Path) -> int:
    root = Path(folder)
    if not root.is_dir():
        return 0
    total = 0
    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file() or not _contained(root, path):
            continue
        try:
            total += path.stat().st_size
        except OSError:
            continue
    return total


def cache_button_caption(folder: Path) -> str:
    size = cache_size(folder)
    mb = size / 1_000_000
    if mb < 0.1:
        label = "0 MB"
    elif mb < 10:
        label = f"{mb:.1f} MB"
    else:
        label = f"{round(mb)} MB"
    return f"CLEAR CACHE · {label}"


def clear_cache(folder: Path) -> int:
    """Delete files inside `folder`. Returns the bytes removed. The folder itself stays."""

    root = Path(folder)
    if not root.is_dir():
        return 0
    removed = 0
    paths = [path for path in root.rglob("*") if path.is_symlink() or path.is_file()]
    for path in paths:
        if not _contained(root, path):
            continue
        try:
            size = 0 if path.is_symlink() else path.stat().st_size
            path.unlink()
            removed += size
        except OSError:
            continue
    return removed


def _contained(root: Path, path: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _bounded_int(value: object, low: int, high: int, message: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(message)
    return value


def library_caption(path: str) -> str:
    """Short label for the library folder. The Documents default reads as the mockup."""

    folder = Path(path)
    documents = Path.home() / "Documents"
    try:
        relative = folder.relative_to(documents)
    except ValueError:
        text = str(folder)
    else:
        tail = str(relative)
        text = "Documents" if tail == "." else str(Path("Documents") / relative)
    return text.upper()


def _member(value: object, allowed: tuple[str, ...], message: str) -> str:
    if not isinstance(value, str):
        raise ValueError(message)
    name = value.strip().lower()
    if name not in allowed:
        raise ValueError(message)
    return name
