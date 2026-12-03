"""Open Studio, fill one AX206 panel, or export a legacy library."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
import sys
from pathlib import Path

from ax206_dashboard.ax206 import AX206Display
from ax206_dashboard.driver import Display, fill_one
from ax206_dashboard.log import configure_logging
from ax206_dashboard.settings import AppSettings
from ax206_dashboard.windows_output import windows_output


def parse_color(text: str) -> tuple[int, int, int]:
    raw = text.removeprefix("#")
    if len(raw) != 6 or any(char not in "0123456789abcdefABCDEF" for char in raw):
        raise ValueError("color must be RRGGBB, for example ff8800")
    return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)


def main(argv: list[str] | None = None, display: Display | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ax206-dashboard",
        description="Open Studio, fill one AX206 panel, or export a legacy library.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ui", help="open the window that lists and saves panels")
    overlay = sub.add_parser("overlay", help="offer Windows monitors as dashboard overlay targets")
    overlay.add_argument("--installation", type=Path, help="use a dedicated overlay pairing directory")
    overlay.add_argument("--invitation", type=Path, help="pair with a server invitation on first launch")
    overlay.add_argument("--background", action="store_true", help="start the Windows overlay helper quietly")
    migrate = sub.add_parser("migrate-library", help="export a versioned agent library snapshot")
    migrate.add_argument("--installation", type=Path, required=True, help="directory containing settings and displays")
    migrate.add_argument("--library", type=Path, required=True, help="legacy library directory")
    migrate.add_argument("--output", type=Path, required=True, help="new snapshot JSON file")
    fill = sub.add_parser("fill", help="paint one panel a single color")
    fill.add_argument("color", help="RRGGBB")
    fill.add_argument("--width", type=int, default=480)
    fill.add_argument("--height", type=int, default=320)
    args = parser.parse_args(argv)
    if args.command == "overlay":
        from ax206_dashboard.desktop_overlay import run_overlay

        try:
            return run_overlay(args.installation, args.invitation, background=args.background)
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"Overlay could not start: {exc}", file=sys.stderr)
            return 1
    if args.command == "migrate-library":
        from ax206_dashboard.compatibility import export_legacy_library

        try:
            export_legacy_library(args.installation, args.library, args.output)
        except (OSError, ValueError) as exc:
            print(f"Library export failed: {exc}", file=sys.stderr)
            return 1
        print(f"Exported {args.output}")
        return 0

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
        with windows_output() if display is None else nullcontext():
            label = fill_one(panel, red, green, blue)
    except (OSError, RuntimeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"filled {label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
