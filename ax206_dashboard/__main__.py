"""List AX206 panels or fill one of them."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ax206_dashboard.ax206 import AX206Display, PanelNotFound, PanelTransferError
from ax206_dashboard.driver import Display, fill_one
from ax206_dashboard.log import configure_logging
from ax206_dashboard.settings import AppSettings


def parse_color(text: str) -> tuple[int, int, int]:
    raw = text.removeprefix("#")
    if len(raw) != 6 or any(char not in "0123456789abcdefABCDEF" for char in raw):
        raise ValueError("color must be RRGGBB, for example ff8800")
    return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)


def main(argv: list[str] | None = None, display: Display | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ax206-dashboard",
        description="List AX206 panels or fill one. A second panel is not required.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ui", help="open the window that lists and saves panels")
    fill = sub.add_parser("fill", help="paint one panel a single color")
    fill.add_argument("color", help="RRGGBB")
    fill.add_argument("--width", type=int, default=480)
    fill.add_argument("--height", type=int, default=320)
    args = parser.parse_args(argv)
    settings = AppSettings(Path("settings.json"))
    configure_logging(
        settings.effective_level(),
        Path(settings.log_folder),
        max_bytes=settings.max_file_mb * 1_000_000,
        keep_days=settings.keep_days,
    )
    if args.command == "ui":
        from ax206_dashboard.ui import run_ui

        run_ui(settings=settings)
        return 0

    try:
        red, green, blue = parse_color(args.color)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    panel = display if display is not None else AX206Display(width=args.width, height=args.height)
    try:
        label = fill_one(panel, red, green, blue)
    except (PanelNotFound, PanelTransferError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"filled {label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
