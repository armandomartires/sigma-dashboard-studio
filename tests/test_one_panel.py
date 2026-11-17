"""One panel can be filled without a second panel and without USB hardware."""

import pytest

from ax206_dashboard.ax206 import AX206Display
from ax206_dashboard.driver import fill_one
from ax206_dashboard.fake import FakeDisplay
from ax206_dashboard.packets import blit_cdb, rgb565_be, solid_rgb565
from ax206_dashboard.__main__ import main


def test_rgb565_primary_colors() -> None:
    assert rgb565_be(255, 0, 0) == bytes.fromhex("F800")
    assert rgb565_be(0, 255, 0) == bytes.fromhex("07E0")
    assert rgb565_be(0, 0, 255) == bytes.fromhex("001F")
    assert rgb565_be(255, 255, 255) == bytes.fromhex("FFFF")
    assert rgb565_be(0, 0, 0) == bytes.fromhex("0000")


def test_full_blit_is_one_rectangle_of_big_endian_pixels() -> None:
    pixels = solid_rgb565(480, 320, 255, 0, 0)
    cdb = blit_cdb(0, 0, 480, 320)
    assert len(pixels) == 480 * 320 * 2
    assert pixels[:2] == bytes.fromhex("F800")
    assert pixels[-2:] == bytes.fromhex("F800")
    assert cdb[0] == 0xCD
    assert cdb[5] == 0x06
    assert cdb[6] == 0x12
    assert cdb[7:15] == bytes.fromhex("0000 0000 DF01 3F01".replace(" ", ""))


def test_fill_one_does_not_touch_a_second_panel() -> None:
    panel = FakeDisplay(label="only")
    other = FakeDisplay(label="other")
    assert fill_one(panel, 255, 128, 0) == "only"
    assert panel.events == ["open", ("fill", 255, 128, 0), "close"]
    assert other.events == []


def test_fill_one_closes_when_the_fill_fails() -> None:
    class Boom(FakeDisplay):
        def fill(self, red: int, green: int, blue: int) -> None:
            raise RuntimeError("usb")

    panel = Boom()
    with pytest.raises(RuntimeError, match="usb"):
        fill_one(panel, 0, 0, 0)
    assert panel.events == ["open", "close"]


class _MemoryTransport:
    def __init__(self) -> None:
        self.transfers: list[tuple[bytes, bytes]] = []
        self.open_count = 0
        self.closed = False

    def open(self) -> str:
        self.open_count += 1
        self.closed = False
        return "memory"

    def transfer(self, cdb: bytes, data: bytes) -> None:
        self.transfers.append((cdb, data))

    def close(self) -> None:
        self.closed = True


def test_ax206_fill_sends_a_single_blit() -> None:
    transport = _MemoryTransport()
    panel = AX206Display(transport, width=2, height=1)
    assert fill_one(panel, 255, 0, 0) == "memory"
    assert transport.open_count == 1
    assert transport.closed
    assert len(transport.transfers) == 1
    cdb, data = transport.transfers[0]
    assert cdb == blit_cdb(0, 0, 2, 1)
    assert data == bytes.fromhex("F800 F800".replace(" ", ""))


def test_command_fills_the_injected_panel() -> None:
    panel = FakeDisplay()
    assert main(["fill", "ff8000"], display=panel) == 0
    assert panel.events[1] == ("fill", 255, 128, 0)
