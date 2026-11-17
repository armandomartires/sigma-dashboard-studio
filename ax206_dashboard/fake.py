"""In-memory display used by tests and dry runs."""

from __future__ import annotations


class FakeDisplay:
    def __init__(self, label: str = "fake") -> None:
        self.label = label
        self.events: list[object] = []
        self._open = False

    def open(self) -> str:
        self._open = True
        self.events.append("open")
        return self.label

    def fill(self, red: int, green: int, blue: int) -> None:
        if not self._open:
            raise RuntimeError("display is not open")
        self.events.append(("fill", red, green, blue))

    def show_frame(self, pixels: bytes) -> None:
        if not self._open:
            raise RuntimeError("display is not open")
        self.events.append(("frame", len(pixels)))

    def close(self) -> None:
        self._open = False
        self.events.append("close")
