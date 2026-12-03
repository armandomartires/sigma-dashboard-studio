"""How the app names a panel it has seen.

On this machine both panels answer the serial string ``20201115``, so the
serial is not a unit id. The USB bus and port path is unique while the
cable stays in the same hub port. The address changes on replug and is
never part of the key. A serial is the key only when the port is missing.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PanelSighting:
    key: str
    serial: str
    location: str
    firmware: str | None = None

    def line(self) -> str:
        who = f"serial {self.serial}" if self.serial else "no serial"
        identity = self.key if self.key else "no stable id"
        return f"{who} — {self.location} — {identity}"


def panel_key(serial: str, bus: str, port: str) -> str:
    serial = serial.strip()
    if bus and port:
        return f"port:{bus}:{port}"
    if serial:
        return f"serial:{serial}"
    return ""


def suggested_name(row: PanelSighting, rows: list[PanelSighting]) -> str:
    """A name the operator can accept. Repeated serials are not useful names."""

    if row.serial and sum(1 for item in rows if item.serial == row.serial) == 1:
        return row.serial
    marker = "port "
    if marker in row.location:
        return "port " + row.location.split(marker, 1)[1].split()[0]
    return row.serial or "Display"


def sightings_from_devices(devices) -> list[PanelSighting]:
    rows = [sighting_from_device(device) for device in devices]
    return sorted(rows, key=lambda row: (row.key or "zzzz", row.location))


def sighting_from_device(device) -> PanelSighting:
    serial = _serial_of(device)
    bus = _text(getattr(device, "bus", ""))
    address = _text(getattr(device, "address", ""))
    port = _port_of(device)
    parts: list[str] = []
    if bus:
        parts.append(f"bus {bus}")
    if port:
        parts.append(f"port {port}")
    if address:
        parts.append(f"address {address}")
    location = " ".join(parts) if parts else "location unknown"
    release = getattr(device, "bcdDevice", None)
    digits = f"{release:04x}" if type(release) is int and 0 < release <= 0xffff else ""
    firmware = f"{int(digits[:2])}.{digits[2:]}" if digits.isdecimal() else None
    return PanelSighting(key=panel_key(serial, bus, port), serial=serial, location=location, firmware=firmware)


def _serial_of(device) -> str:
    try:
        value = device.serial_number
    except Exception:
        return ""
    if value is None:
        return ""
    return str(value).strip()


def _port_of(device) -> str:
    numbers = getattr(device, "port_numbers", None)
    if numbers:
        return ".".join(str(number) for number in numbers)
    number = getattr(device, "port_number", None)
    if number in (None, 0):
        return ""
    return str(number)


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value)
