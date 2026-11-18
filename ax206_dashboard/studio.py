"""Actions behind the desktop studio: scan, name, paint, mosaic, log level."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from ax206_dashboard.catalog import DisplayDesk
from ax206_dashboard.log import LEVELS
from ax206_dashboard.mosaic import MosaicArrangement
from ax206_dashboard.panels import suggested_name
from ax206_dashboard.present import dashboard_frame, present_frame
from ax206_dashboard.settings import AppSettings, GENERAL_DEFAULTS

class Studio:
    def __init__(
        self,
        desk: DisplayDesk,
        settings: AppSettings,
        paint: Callable | None = None,
        show: Callable | None = None,
        log_path: Path | None = None,
        identify_pause: float = 0.7,
        present: Callable | None = None,
    ) -> None:
        self.desk = desk
        self.settings = settings
        self.paint = paint if paint is not None else _paint_key
        self.show = show if show is not None else _show_key
        self.log_path = Path("logs/ax206-dashboard.log") if log_path is None else Path(log_path)
        self.identify_pause = identify_pause
        self.present = present
        self.general_changed = None
        self.selected: set[str] = set()
        self._device_lock = threading.Lock()

    def scan(self) -> str | None:
        self.desk.rescan()
        return self.desk.error or None

    def add(self, key: str, name: str) -> str | None:
        return self.desk.add(key, name)

    def forget(self, name: str) -> str | None:
        error = self.desk.remove(name)
        if error is None:
            self.selected.discard(name)
        return error

    def select(self, name: str, on: bool) -> str | None:
        if not any(item.name == name for item in self.desk.store.displays):
            return "That display is not saved."
        if on:
            self.selected.add(name)
        else:
            self.selected.discard(name)
        return None

    def paint_display(self, name: str, color: str) -> str | None:
        rgb = _rgb(color)
        if rgb is None:
            return "Color must be RRGGBB."
        return self.desk.apply_color(name, rgb, self.paint)

    def push_dashboard(self, name: str, widgets: list[dict]) -> str | None:
        """Render and send the current design to this panel alone."""

        match = next((item for item in self.desk.store.displays if item.name == name), None)
        if match is None:
            return "That display is not saved."
        if not any(row.key == match.key for row in self.desk.attached):
            return f"{name} is not attached."
        try:
            pixels = dashboard_frame(widgets, backlight=match.backlight, orientation=match.orientation)
            with self._device_lock:
                self.show(match.key, pixels)
        except Exception as exc:
            return str(exc)
        return None

    def set_alias(self, name: str, alias: str) -> str | None:
        if not any(item.name == name for item in self.desk.store.displays):
            return "That display is not saved."
        try:
            self.desk.store.set_alias(name, alias)
        except OSError as exc:
            return f"Could not save displays: {exc}"
        return None

    def set_location_label(self, name: str, label: str) -> str | None:
        if not any(item.name == name for item in self.desk.store.displays):
            return "That display is not saved."
        try:
            self.desk.store.set_location_label(name, label)
        except OSError as exc:
            return f"Could not save displays: {exc}"
        return None

    def identify(self, name: str) -> str | None:
        match = next((item for item in self.desk.store.displays if item.name == name), None)
        if match is None:
            return "That display is not saved."
        seen = {row.key for row in self.desk.attached if row.key}
        if match.key not in seen:
            return f"{name} is not attached."
        try:
            if self.present is not None:
                self.present(match, text=True)
            else:
                self.show(match.key, present_frame(match, text=True))
        except Exception as exc:
            return str(exc)
        try:
            self.desk.store.set_plate(name, True)
        except OSError as exc:
            return f"Could not save displays: {exc}"
        return None

    def saved_mosaic_name(self, name: str) -> str | None:
        name = name.strip()
        matches = [item["name"] for item in self.settings.mosaics
                   if isinstance(item.get("name"), str) and item["name"].strip().casefold() == name.casefold()]
        return name if name in matches else next(iter(matches), None)

    def save_mosaic(
        self, name: str, layout: str | None = None, canvas: str | None = None,
        *, arrangement: MosaicArrangement | None = None, replace: bool = False,
    ) -> str | None:
        name = name.strip()
        if not name:
            return "Enter a mosaic name."
        existing = self.saved_mosaic_name(name)
        if existing is not None:
            if not replace:
                return f"Confirm before replacing saved Mosaic {existing}."
            name = existing
        saved_names = [item.name for item in self.desk.store.displays]
        chosen = arrangement.displays if arrangement else [name for name in saved_names if name in self.selected]
        if len(chosen) < 2:
            return "Select 2 or more displays."
        if arrangement:
            if missing := next((name for name in chosen if name not in saved_names), None):
                return f"{missing} is no longer a saved display."
            record = arrangement.record(name)
        else:
            width = 480 * len(chosen)
            record = {
                "name": name,
                "layout": layout or f"{len(chosen)} × 1",
                "canvas": canvas or f"{width} × 320 PX",
                "displays": chosen,
            }
        records = list(self.settings.mosaics)
        if existing is None:
            records.append(record)
        else:
            index = next(index for index, item in enumerate(records) if item.get("name") == existing)
            records[index] = record
        return self.settings.save_mosaics(records)

    def set_logging_level(self, level: str) -> str | None:
        return self.settings.set_logging_level(level)

    def set_developer_mode(self, on: bool) -> str | None:
        return self.settings.set_developer_mode(on)

    def set_theme(self, theme: str) -> str | None:
        return self.settings.set_theme(theme)

    def set_appearance(self, **fields) -> str | None:
        return self.settings.set_appearance(**fields)

    def reset_appearance(self) -> str | None:
        return self.settings.reset_appearance()

    def set_general(self, **fields) -> str | None:
        previous = self.settings._document()
        error = self.settings.set_general(**fields)
        if error is None:
            error = self._apply_general(previous)
        return error

    def _apply_general(self, previous):
        if self.general_changed is None:
            return None
        try:
            self.general_changed({key: previous[key] for key in GENERAL_DEFAULTS})
        except (OSError, ValueError, RuntimeError) as exc:
            failed = {key: getattr(self.settings, key) for key in GENERAL_DEFAULTS}
            rollback = self.settings.apply_document(previous)
            try:
                self.general_changed(failed)
            except (OSError, ValueError, RuntimeError):
                pass
            return f'Could not apply General settings: {exc}' + (f' ({rollback})' if rollback else '')
        return None

    def reset_general(self) -> str | None:
        return self.set_general(**GENERAL_DEFAULTS)

    def set_logging(self, **fields) -> str | None:
        return self.settings.set_logging(**fields)

    def reset_logging(self) -> str | None:
        return self.settings.reset_logging()

    def set_displays(self, **fields) -> str | None:
        return self.settings.set_displays(**fields)

    def reset_displays(self) -> str | None:
        return self.settings.reset_displays()

    def set_privacy(self, **fields) -> str | None:
        return self.settings.set_privacy(**fields)

    def reset_privacy(self) -> str | None:
        return self.settings.reset_privacy()

    def clear_cache(self, folder: Path) -> int:
        from ax206_dashboard.settings import clear_cache

        return clear_cache(folder)

    def clear_stored_secrets(self) -> str | None:
        """Remove the access token. Windows credentials are not touched."""

        return self.settings.set_developer(access_token="")

    def set_developer(self, **fields) -> str | None:
        return self.settings.set_developer(**fields)

    def reset_developer(self) -> str | None:
        return self.settings.reset_developer()

    def export_diagnostic(self, path: Path) -> str | None:
        import json
        import zipfile

        destination = Path(path)
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                if self.log_path.exists():
                    archive.write(self.log_path, "ax206-dashboard.log")
                text = json.dumps(self.settings.diagnostic_document(), indent=2) + "\n"
                archive.writestr("settings.json", text)
        except OSError as exc:
            return f"Could not export a diagnostic bundle: {exc}"
        return None

    def import_settings(self, path: Path) -> str | None:
        previous = self.settings._document()
        error = self.settings.import_from(Path(path))
        if error is None:
            error = self._apply_general(previous)
        if error is None:
            from ax206_dashboard.log import apply_level

            apply_level(self.settings.effective_level())
        return error

    def export_settings(self, path: Path) -> str | None:
        return self.settings.export_to(Path(path))

    def set_backlight(self, name: str, level: int) -> str | None:
        if not any(item.name == name for item in self.desk.store.displays):
            return "That display is not saved."
        try:
            self.desk.store.set_backlight(name, level)
        except (OSError, ValueError) as exc:
            return str(exc)
        return None

    def set_orientation(self, name: str, orientation: int) -> str | None:
        if not any(item.name == name for item in self.desk.store.displays):
            return "That display is not saved."
        try:
            self.desk.store.set_orientation(name, orientation)
        except (OSError, ValueError) as exc:
            return str(exc)
        return None

    def apply_to_panel(self, name: str) -> str | None:
        """Send the saved name, alias, backlight, and orientation. Used by Set."""

        shown = self._show_saved(name, text=True)
        if shown:
            return shown
        try:
            self.desk.store.set_plate(name, True)
        except OSError as exc:
            return f"Could not save displays: {exc}"
        return None

    def _show_saved(self, name: str, *, text: bool) -> str | None:
        match = next((item for item in self.desk.store.displays if item.name == name), None)
        if match is None:
            return "That display is not saved."
        seen = {row.key for row in self.desk.attached if row.key}
        if match.key not in seen:
            return f"{name} is not attached."
        try:
            with self._device_lock:
                if self.present is not None:
                    self.present(match, text=text)
                else:
                    self.show(match.key, present_frame(match, text=text))
        except Exception as exc:
            return str(exc)
        return None

    def snapshot(self) -> dict:
        seen = {row.key: row for row in self.desk.attached}
        saved_keys = {item.key for item in self.desk.store.displays}
        displays = []
        for item in self.desk.store.displays:
            sighting = seen.get(item.key)
            displays.append(
                {
                    "name": item.name,
                    "key": item.key,
                    "saved": True,
                    "present": sighting is not None,
                    "color": None if item.color is None else _hex(item.color),
                    "alias": item.alias,
                    "site": item.location_label,
                    "plate": item.plate,
                    "backlight": item.backlight,
                    "orientation": item.orientation,
                    "serial": "" if sighting is None else sighting.serial,
                    "location": "" if sighting is None else sighting.location,
                    "place": _place("" if sighting is None else sighting.location, item.key),
                    "selected": item.name in self.selected,
                }
            )
        discovered = []
        for row in self.desk.attached:
            if row.key in saved_keys:
                continue
            discovered.append(
                {
                    "key": row.key,
                    "serial": row.serial,
                    "location": row.location,
                    "place": _place(row.location, row.key),
                    "suggested": suggested_name(row, self.desk.attached),
                }
            )
        online = sum(1 for item in displays if item["present"])
        return {
            "online": online,
            "known": len(displays),
            "selected": len(self.selected),
            "logging_level": self.settings.logging_level,
            "developer_mode": self.settings.developer_mode,
            "theme": self.settings.theme,
            "density": self.settings.density,
            "language": self.settings.language,
            "units": self.settings.units,
            "time_format": self.settings.time_format,
            "reduce_motion": self.settings.reduce_motion,
            "show_canvas_grid": self.settings.show_canvas_grid,
            "mark_example_data": self.settings.mark_example_data,
            "start_with_os": self.settings.start_with_os,
            "start_minimized": self.settings.start_minimized,
            "keep_in_tray": self.settings.keep_in_tray,
            "restore_dashboards": self.settings.restore_dashboards,
            "update_channel": self.settings.update_channel,
            "download_updates": self.settings.download_updates,
            "library_folder": self.settings.library_folder,
            "log_folder": self.settings.log_folder,
            "max_file_mb": self.settings.max_file_mb,
            "keep_days": self.settings.keep_days,
            "log_usb_traffic": self.settings.log_usb_traffic,
            "default_backlight": self.settings.default_backlight,
            "frame_rate_cap": self.settings.frame_rate_cap,
            "dim_after_minutes": self.settings.dim_after_minutes,
            "sleep_behavior": self.settings.sleep_behavior,
            "reconnect_displays": self.settings.reconnect_displays,
            "night_schedule": self.settings.night_schedule,
            "changed_frames_only": self.settings.changed_frames_only,
            "allow_remote_sources": self.settings.allow_remote_sources,
            "send_usage_statistics": self.settings.send_usage_statistics,
            "send_crash_reports": self.settings.send_crash_reports,
            "proxy_mode": self.settings.proxy_mode,
            "host_agent_port": self.settings.host_agent_port,
            "show_fps": self.settings.show_fps,
            "highlight_redraw": self.settings.highlight_redraw,
            "widget_bounds": self.settings.widget_bounds,
            "code_widgets": self.settings.code_widgets,
            "experimental": self.settings.experimental,
            "virtual_displays": self.settings.virtual_displays,
            "automation_api": self.settings.automation_api,
            "access_token": self.settings.access_token,
            "levels": list(LEVELS),
            "log_file": str(self.log_path),
            "displays": displays,
            "discovered": discovered,
            "mosaics": self.settings.mosaics,
            "log": _log_rows(self.log_path),
            "error": self.desk.error or self.settings.load_error,
        }


def _rgb(text: str) -> tuple[int, int, int] | None:
    raw = text.removeprefix("#").strip()
    if len(raw) != 6:
        return None
    try:
        return tuple(int(raw[index : index + 2], 16) for index in (0, 2, 4))
    except ValueError:
        return None


def _hex(color: tuple[int, int, int]) -> str:
    return f"{color[0]:02x}{color[1]:02x}{color[2]:02x}"


def _place(location: str, key: str) -> str:
    if "port " in location:
        return "PORT " + location.split("port ", 1)[1].split()[0].upper()
    if key.startswith("port:"):
        return "PORT " + key.split(":")[-1].upper()
    if key.startswith("serial:"):
        return "SERIAL " + key.split(":", 1)[1]
    return "UNPLACED"


def _log_rows(path: Path, limit: int = 8) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        bits = line.split()
        if len(bits) < 6:
            continue
        rows.append(
            {
                "time": bits[1].split(".")[0],
                "level": bits[2],
                "message": " ".join(bits[5:]),
            }
        )
    return rows[-limit:]


def _show_key(key: str, pixels: bytes) -> None:
    from ax206_dashboard.ax206 import AX206Display
    from ax206_dashboard.driver import show_one

    show_one(AX206Display(key=key), pixels)


def _paint_key(key: str, red: int, green: int, blue: int) -> None:
    from ax206_dashboard.ax206 import AX206Display
    from ax206_dashboard.driver import fill_one

    fill_one(AX206Display(key=key), red, green, blue)
