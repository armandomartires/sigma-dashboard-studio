"""Display driver boundary.

Callers open one panel, fill it, and close it. They do not name a brand
or a USB command. A second panel is never required.
"""

from __future__ import annotations

import logging
import threading
from contextlib import ExitStack
from typing import Protocol

import ax206_dashboard.log  # noqa: F401  null handler until configure_logging

log = logging.getLogger("ax206_dashboard.driver")


class Display(Protocol):
    def open(self) -> str:
        """Claim one panel. Return a short identity string."""

    def fill(self, red: int, green: int, blue: int) -> None:
        """Paint the whole panel with one color. Channels are 0..255."""

    def show_frame(self, pixels: bytes) -> None:
        """Paint one full RGB565 frame. The buffer is big-endian, row by row."""

    def close(self) -> None:
        """Release the panel."""


class DisplaySessions:
    """Keep each panel open between frames; serialize access per device."""

    def __init__(self, factory) -> None:
        self.factory = factory
        self.panels = {}
        self.locks = {}

    def _use(self, key, action, cancelled=None) -> None:
        with self.locks.setdefault(key, threading.Lock()):
            if cancelled is not None and cancelled():
                return
            panel = self.panels.get(key)
            if panel is None:
                panel = self.factory(key)
                try:
                    panel.open()
                except Exception:
                    panel.close()
                    raise
                self.panels[key] = panel
            try:
                if cancelled is None or not cancelled():
                    action(panel)
            except Exception:
                self.panels.pop(key, None)
                try:
                    panel.close()
                except Exception:
                    log.exception("release failed for %s", key)
                raise

    def show(self, key, pixels, *, cancelled=None) -> None:
        self._use(key, lambda panel: panel.show_frame(pixels), cancelled)

    def fill(self, key, rgb) -> None:
        self._use(key, lambda panel: panel.fill(*rgb))

    def release(self, key) -> None:
        lock = self.locks.get(key)
        if lock is not None:
            with lock:
                panel = self.panels.pop(key, None)
                if panel is not None:
                    panel.close()

    def close(self) -> None:
        with ExitStack() as cleanup:
            for key in list(self.panels):
                cleanup.callback(self.release, key)


def fill_one(display: Display, red: int, green: int, blue: int) -> str:
    """Fill the given panel. No other panel is opened."""

    log.info("fill rgb=%s,%s,%s", red, green, blue)
    try:
        label = display.open()
        try:
            display.fill(red, green, blue)
        finally:
            display.close()
    except Exception:
        log.exception("fill failed")
        raise
    log.info("filled %s", label)
    return label


def show_one(display: Display, pixels: bytes) -> str:
    """Send one full frame. No other panel is opened."""

    log.info("show frame %s bytes", len(pixels))
    try:
        label = display.open()
        try:
            display.show_frame(pixels)
        finally:
            display.close()
    except Exception:
        log.exception("show frame failed")
        raise
    log.info("showed %s", label)
    return label
