"""The operator's saved displays, matched against one scan."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import ax206_dashboard.log  # noqa: F401  null handler until configure_logging
from ax206_dashboard.panels import PanelSighting

log = logging.getLogger("ax206_dashboard.catalog")


@dataclass(frozen=True)
class SavedDisplay:
    name: str
    key: str
    color: tuple[int, int, int] | None = None
    alias: str = ""
    location_label: str = ""
    plate: bool = False
    backlight: int = 80
    orientation: int = 0


class DisplayStore:
    """`displays.json` in the working directory. Missing means an empty set."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.displays: list[SavedDisplay] = []
        self.load_error = ""
        if self.path.exists():
            try:
                self._read()
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                self.load_error = f"Could not read {self.path.name}: {exc}"

    def add(self, item: SavedDisplay) -> None:
        self.displays.append(item)
        try:
            self._write()
        except Exception:
            self.displays.pop()
            raise

    def remove(self, name: str) -> None:
        kept = [item for item in self.displays if item.name != name]
        previous = self.displays
        self.displays = kept
        try:
            self._write()
        except Exception:
            self.displays = previous
            raise

    def _read(self) -> None:
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        rows = raw.get("displays") if isinstance(raw, dict) else None
        if not isinstance(rows, list):
            raise ValueError("displays must be a list")
        loaded: list[SavedDisplay] = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("each display must be an object")
            name = row.get("name")
            key = row.get("key")
            if not isinstance(name, str) or not isinstance(key, str) or not name or not key:
                raise ValueError("each display needs a name and a key")
            alias = row.get("alias", "")
            if not isinstance(alias, str):
                raise ValueError("alias must be text")
            location_label = row.get("location_label", "")
            if not isinstance(location_label, str):
                raise ValueError("location_label must be text")
            plate = row.get("plate", False)
            if not isinstance(plate, bool):
                raise ValueError("plate must be true or false")
            loaded.append(
                SavedDisplay(
                    name=name,
                    key=key,
                    color=_color_of(row),
                    alias=alias,
                    location_label=location_label,
                    plate=plate,
                    backlight=_backlight_of(row),
                    orientation=_orientation_of(row),
                )
            )
        self.displays = loaded

    def set_color(self, name: str, color: tuple[int, int, int]) -> None:
        updated: list[SavedDisplay] = []
        found = False
        for item in self.displays:
            if item.name == name:
                updated.append(_replaced(item, color=color, plate=False))
                found = True
            else:
                updated.append(item)
        if not found:
            raise KeyError(name)
        previous = self.displays
        self.displays = updated
        try:
            self._write()
        except Exception:
            self.displays = previous
            raise

    def set_location_label(self, name: str, label: str) -> None:
        self._update(name, location_label=label.strip())

    def set_alias(self, name: str, alias: str) -> None:
        updated: list[SavedDisplay] = []
        found = False
        for item in self.displays:
            if item.name == name:
                updated.append(_replaced(item, alias=alias.strip()))
                found = True
            else:
                updated.append(item)
        if not found:
            raise KeyError(name)
        previous = self.displays
        self.displays = updated
        try:
            self._write()
        except Exception:
            self.displays = previous
            raise

    def set_plate(self, name: str, plate: bool) -> None:
        updated: list[SavedDisplay] = []
        found = False
        for item in self.displays:
            if item.name == name:
                updated.append(_replaced(item, plate=plate))
                found = True
            else:
                updated.append(item)
        if not found:
            raise KeyError(name)
        previous = self.displays
        self.displays = updated
        try:
            self._write()
        except Exception:
            self.displays = previous
            raise

    def set_backlight(self, name: str, level: int) -> None:
        if not 0 <= level <= 100:
            raise ValueError("backlight must be 0..100")
        self._update(name, backlight=level)

    def set_orientation(self, name: str, orientation: int) -> None:
        if orientation not in (0, 90, 180, 270, 360):
            raise ValueError("orientation must be 0, 90, 180, 270, or 360")
        self._update(name, orientation=orientation)

    def _update(self, name: str, **changes) -> None:
        updated: list[SavedDisplay] = []
        found = False
        for item in self.displays:
            if item.name == name:
                updated.append(_replaced(item, **changes))
                found = True
            else:
                updated.append(item)
        if not found:
            raise KeyError(name)
        previous = self.displays
        self.displays = updated
        try:
            self._write()
        except Exception:
            self.displays = previous
            raise

    def _write(self) -> None:
        payload = {
            "displays": [
                {
                    "name": item.name,
                    "key": item.key,
                    "color": None if item.color is None else _hex(item.color),
                    "alias": item.alias,
                    "location_label": item.location_label,
                    "plate": item.plate,
                    "backlight": item.backlight,
                    "orientation": item.orientation,
                }
                for item in self.displays
            ]
        }
        text = json.dumps(payload, indent=2) + "\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(self.path)


class DisplayDesk:
    def __init__(self, store: DisplayStore, scan: Callable[[], list[PanelSighting]]) -> None:
        self.store = store
        self._scan = scan
        self.attached: list[PanelSighting] = []
        self.error = ""

    def rescan(self) -> None:
        try:
            self.attached = list(self._scan())
        except Exception as exc:
            self.attached = []
            self.error = str(exc)
            log.error("scan failed: %s", exc)
            return
        self.error = ""
        log.info("scan found %s panels", len(self.attached))
        for row in self.attached:
            log.debug("attached %s", row.line())

    def add(self, key: str, name: str) -> str | None:
        if self.store.load_error:
            return _warn(self.store.load_error)
        name = name.strip()
        if not name:
            return _warn("Enter a name.")
        if any(item.name == name for item in self.store.displays):
            return _warn(f"{name} is already saved.")
        if not key:
            return _warn("This panel has no serial and no USB port, so it cannot be saved.")
        if not any(row.key == key for row in self.attached):
            return _warn("Scan again, then add the panel.")
        if any(item.key == key for item in self.store.displays):
            return _warn("That panel is already saved.")
        try:
            self.store.add(SavedDisplay(name=name, key=key))
        except OSError as exc:
            return _warn(f"Could not save displays: {exc}")
        log.info("saved display %s key %s", name, key)
        return None

    def remove(self, name: str) -> str | None:
        if self.store.load_error:
            return _warn(self.store.load_error)
        if not any(item.name == name for item in self.store.displays):
            return _warn("Select a saved display.")
        try:
            self.store.remove(name)
        except OSError as exc:
            return _warn(f"Could not save displays: {exc}")
        log.info("removed display %s", name)
        return None

    def apply_color(self, name: str, color: tuple[int, int, int], paint: Callable) -> str | None:
        """Paint one saved panel, then remember the color. An absent panel is skipped."""

        if self.store.load_error:
            return _warn(self.store.load_error)
        match = next((item for item in self.store.displays if item.name == name), None)
        if match is None:
            return _warn("That display is not saved.")
        seen = {row.key for row in self.attached if row.key}
        if match.key not in seen:
            return _warn(f"{name} is not attached.")
        log.info("paint %s color %s key %s", name, _hex(color), match.key)
        try:
            paint(match.key, color[0], color[1], color[2])
        except Exception as exc:
            log.error("paint failed for %s: %s", name, exc)
            return str(exc)
        try:
            self.store.set_color(name, color)
        except OSError as exc:
            return _warn(f"Could not save displays: {exc}")
        log.info("remembered %s as %s", name, _hex(color))
        return None

    def saved_rows(self) -> list[tuple[str, str, bool]]:
        seen = {row.key for row in self.attached if row.key}
        return [
            (item.name, item.key, item.key in seen)
            for item in self.store.displays
        ]

    def status_text(self) -> str:
        if self.store.load_error:
            return self.store.load_error
        if self.error:
            return self.error
        count = len(self.attached)
        noun = "panel" if count == 1 else "panels"
        return f"{count} {noun} attached"


def _replaced(item: SavedDisplay, **changes) -> SavedDisplay:
    values = {
        "name": item.name,
        "key": item.key,
        "color": item.color,
        "alias": item.alias,
        "location_label": item.location_label,
        "plate": item.plate,
        "backlight": item.backlight,
        "orientation": item.orientation,
    }
    values.update(changes)
    return SavedDisplay(**values)


def _backlight_of(row: dict) -> int:
    raw = row.get("backlight", 80)
    if isinstance(raw, bool) or not isinstance(raw, int) or not 0 <= raw <= 100:
        raise ValueError("backlight must be 0..100")
    return raw


def _orientation_of(row: dict) -> int:
    raw = row.get("orientation", 0)
    if raw == "landscape":
        return 0
    if raw == "portrait":
        return 90
    if raw in (0, 90, 180, 270, 360):
        return raw
    raise ValueError("orientation must be 0, 90, 180, 270, or 360")


def _warn(message: str) -> str:
    log.warning("%s", message)
    return message


def _color_of(row: dict) -> tuple[int, int, int] | None:
    raw = row.get("color")
    if raw is None:
        return None
    if not isinstance(raw, str) or len(raw) != 6:
        raise ValueError("color must be RRGGBB")
    try:
        return tuple(int(raw[index : index + 2], 16) for index in (0, 2, 4))
    except ValueError as exc:
        raise ValueError("color must be RRGGBB") from exc


def _hex(color: tuple[int, int, int]) -> str:
    return f"{color[0]:02x}{color[1]:02x}{color[2]:02x}"
