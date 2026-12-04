"""AX206 panel driver. One open device, blit only."""

from __future__ import annotations

import logging
from typing import Protocol

import ax206_dashboard.log  # noqa: F401  null handler until configure_logging

log = logging.getLogger("ax206_dashboard.ax206")

from ax206_dashboard.packets import (
    DATA_OUT,
    blit_cdb,
    command_block_wrapper,
    solid_rgb565,
)
from ax206_dashboard.panels import PanelSighting, sighting_from_device, sightings_from_devices

VID = 0x1908
PID = 0x0102
EP_OUT = 0x01
EP_IN = 0x81
# 3.5" panels of this USB id are 480x320. Override when a unit differs.
DEFAULT_WIDTH = 480
DEFAULT_HEIGHT = 320


class PanelNotFound(RuntimeError):
    pass


class PanelTransferError(RuntimeError):
    pass


class Transport(Protocol):
    def open(self) -> str: ...

    def transfer(self, cdb: bytes, data: bytes) -> None: ...

    def close(self) -> None: ...


class AX206Display:
    """Fill one AX206 panel. The USB command set stays inside this class."""

    def __init__(
        self,
        transport: Transport | None = None,
        width: int = DEFAULT_WIDTH,
        height: int = DEFAULT_HEIGHT,
        key: str | None = None,
    ) -> None:
        if transport is None:
            transport = UsbPanelTransport(key)
        self._transport = transport
        self.width = width
        self.height = height

    def open(self) -> str:
        return self._transport.open()

    def fill(self, red: int, green: int, blue: int) -> None:
        pixels = solid_rgb565(self.width, self.height, red, green, blue)
        cdb = blit_cdb(0, 0, self.width, self.height)
        log.debug(
            "blit %sx%s color %02x%02x%02x bytes %s cdb %s",
            self.width,
            self.height,
            red,
            green,
            blue,
            len(pixels),
            cdb.hex(),
        )
        self._transport.transfer(cdb, pixels)

    def show_frame(self, pixels: bytes) -> None:
        expected = self.width * self.height * 2
        if len(pixels) != expected:
            raise ValueError(f"frame is {len(pixels)} bytes, expected {expected}")
        cdb = blit_cdb(0, 0, self.width, self.height)
        log.debug("identity frame %s bytes", len(pixels))
        self._transport.transfer(cdb, pixels)

    def close(self) -> None:
        self._transport.close()


class UsbPanelTransport:
    """One 1908:0102 device. A key opens that panel. No key opens the first."""

    def __init__(self, key: str | None = None) -> None:
        self._key = key
        self._dev = None

    def open(self) -> str:
        core, util = _usb()
        log.info("opening %s", self._key or "first 1908:0102")
        if self._key is None:
            dev = core.find(idVendor=VID, idProduct=PID, backend=_backend())
            if dev is None:
                log.error("no 1908:0102 device")
                raise PanelNotFound(
                    "No AX206 panel (1908:0102) could be opened. "
                    "On Windows the panel stays at Code 28 until WinUSB is bound."
                )
            _prepare(dev, core, util)
            self._dev = dev
            label = _identity(dev)
            log.info("opened %s", label)
            return label

        devices = list(_find_ax206())
        log.debug("candidates %s", len(devices))
        chosen = matching_device(devices, self._key)
        for device in devices:
            if device is not chosen:
                try:
                    util.dispose_resources(device)
                except Exception:
                    log.debug("release of a panel that was not selected failed", exc_info=True)
        if chosen is None:
            log.error("no panel matches %s", self._key)
            raise PanelNotFound(f"No AX206 panel matches {self._key}.")
        _prepare(chosen, core, util)
        self._dev = chosen
        label = _identity(chosen)
        log.info("opened %s", label)
        return label

    def transfer(self, cdb: bytes, data: bytes) -> None:
        if self._dev is None:
            raise RuntimeError("panel is not open")
        if len(cdb) != 16:
            raise ValueError("CDB must be 16 bytes")
        cbw = command_block_wrapper(len(data), DATA_OUT, cdb)
        last: Exception | None = None
        for attempt in range(3):
            try:
                _bulk_out(self._dev, cbw)
                _bulk_out(self._dev, data)
                status = _read_csw(self._dev)
            except PanelTransferError as exc:
                last = exc
                log.warning("blit attempt %s failed for %s: %s", attempt + 1, self._key or "first 1908:0102", exc)
                _recover(self._dev, reset=attempt > 0)
                continue
            if status != 0:
                log.error("blit rejected, CSW status %s", status)
                raise PanelTransferError(f"panel rejected the blit (CSW status {status})")
            return
        raise PanelTransferError(f"USB write failed: {last}")

    def close(self) -> None:
        if self._dev is None:
            return
        core, util = _usb()
        try:
            util.release_interface(self._dev, 0)
        except core.USBError:
            pass
        util.dispose_resources(self._dev)
        self._dev = None


def matching_device(devices, key: str):
    """The device whose port path or serial key matches. The rest stay closed."""

    for device in devices:
        try:
            found = sighting_from_device(device).key
        except Exception:
            continue
        if found == key:
            return device
    return None


def list_attached_panels(find=None, dispose=None) -> list[PanelSighting]:
    """Read each 1908:0102 device and release it. This does not paint."""

    devices = list(_find_ax206() if find is None else find())
    log.debug("enumerated %s devices", len(devices))
    try:
        return sightings_from_devices(devices)
    finally:
        if dispose is None:
            _dispose_all(devices)
        else:
            dispose(devices)


def _find_ax206():
    core, _util = _usb()
    found = core.find(find_all=True, idVendor=VID, idProduct=PID, backend=_backend())
    if found is None:
        return []
    return list(found)


def _dispose_all(devices) -> None:
    _core, util = _usb()
    for device in devices:
        try:
            util.dispose_resources(device)
        except Exception:
            pass


def _usb():
    import usb.core
    import usb.util

    return usb.core, usb.util


def _backend():
    import usb.backend.libusb1 as libusb1

    try:
        import libusb_package
    except ImportError:
        return libusb1.get_backend()
    return libusb_package.get_libusb1_backend()


def _prepare(dev, core, util, *, recovering: bool = False) -> None:
    try:
        if dev.is_kernel_driver_active(0):
            dev.detach_kernel_driver(0)
    except (NotImplementedError, core.USBError):
        pass
    # Reapplying SET_CONFIGURATION resets endpoint state on an already
    # configured unit. Preserve that state when a fresh engine reopens it.
    try:
        configured = dev.get_active_configuration() is not None
    except core.USBError:
        configured = False
    if not configured:
        try:
            dev.set_configuration()
        except core.USBError:
            pass
    try:
        util.claim_interface(dev, 0)
    except core.USBError:
        pass
    # On configured AX206 panels, clearing healthy pipes on open can stall
    # the next blit. Keep endpoint state across ordinary Studio restarts.
    if recovering or not configured:
        _clear_halts(dev, core)


def _clear_halts(dev, core) -> None:
    for endpoint in (EP_OUT, EP_IN):
        try:
            dev.clear_halt(endpoint)
        except core.USBError:
            pass


def _identity(dev) -> str:
    serial = ""
    try:
        serial = dev.serial_number or ""
    except Exception:
        serial = ""
    bus = getattr(dev, "bus", "?")
    address = getattr(dev, "address", "?")
    if serial:
        return f"bus {bus} address {address} serial {serial}"
    return f"bus {bus} address {address} no serial"


def _recover(dev, *, reset: bool) -> None:
    """Clear a stalled pipe. A second failure resets the device and claims it again."""

    core, _util = _usb()
    _clear_halts(dev, core)
    if not reset:
        return
    try:
        dev.reset()
    except core.USBError as exc:
        log.debug("device reset failed: %s", exc)
        return
    _prepare(dev, core, _util, recovering=True)


def _bulk_out(dev, data: bytes, timeout: int = 20000) -> None:
    core, _util = _usb()
    try:
        written = dev.write(EP_OUT, data, timeout=timeout)
    except core.USBError as exc:
        log.debug("USB write failed: %s", exc)
        raise PanelTransferError(f"USB write failed: {exc}") from exc
    if written != len(data):
        log.error("short USB write %s of %s", written, len(data))
        raise PanelTransferError(f"short USB write {written} of {len(data)}")
    log.debug("USB write %s bytes", written)


def _read_csw(dev) -> int:
    core, _util = _usb()
    last: Exception | None = None
    for _attempt in range(3):
        try:
            raw = bytes(dev.read(EP_IN, 13, timeout=4000))
        except core.USBError as exc:
            last = exc
            log.debug("CSW read attempt failed: %s", exc)
            try:
                dev.clear_halt(EP_IN)
            except core.USBError:
                pass
            continue
        if len(raw) >= 13 and raw[:4] == b"USBS":
            log.debug("CSW status %s", raw[12])
            return raw[12]
        last = PanelTransferError(f"bad CSW: {raw.hex()}")
        log.debug("bad CSW %s", raw.hex())
    log.error("no CSW from panel: %s", last)
    raise PanelTransferError(f"no CSW from panel: {last}")
