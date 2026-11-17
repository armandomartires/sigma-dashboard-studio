"""AX206 blit bytes.

The panel speaks USB mass-storage bulk-only transport. The only command
this client sends is the vendor blit. Other vendor commands have wedged
this firmware until the cable is replugged.
"""

from __future__ import annotations

import struct

BLIT = 0x12
DATA_OUT = 0x00


def rgb565_be(red: int, green: int, blue: int) -> bytes:
    """One pixel, RGB565, high byte first."""

    _channel(red)
    _channel(green)
    _channel(blue)
    hi = (red & 0xF8) | ((green & 0xE0) >> 5)
    lo = ((green & 0x1C) << 3) | ((blue & 0xF8) >> 3)
    return bytes((hi, lo))


def solid_rgb565(width: int, height: int, red: int, green: int, blue: int) -> bytes:
    if width < 1 or height < 1:
        raise ValueError("width and height must be positive")
    return rgb565_be(red, green, blue) * (width * height)


def blit_cdb(x0: int, y0: int, x1: int, y1: int) -> bytes:
    """Rectangle [x0, x1) by [y0, y1). The wire form stores the inclusive end."""

    if x1 <= x0 or y1 <= y0:
        raise ValueError("blit rectangle is empty")
    cdb = bytearray(16)
    cdb[0] = 0xCD
    cdb[5] = 0x06
    cdb[6] = BLIT
    struct.pack_into("<HHHH", cdb, 7, x0, y0, x1 - 1, y1 - 1)
    return bytes(cdb)


def command_block_wrapper(data_len: int, direction: int, cdb: bytes) -> bytes:
    if len(cdb) != 16:
        raise ValueError("CDB must be 16 bytes")
    return (
        b"USBC"
        + b"\xde\xad\xbe\xef"
        + struct.pack("<I", data_len)
        + bytes((direction, 0x00, 0x10))
        + cdb
    )


def _channel(value: int) -> None:
    if not 0 <= value <= 255:
        raise ValueError(f"color channel {value} is outside 0..255")
