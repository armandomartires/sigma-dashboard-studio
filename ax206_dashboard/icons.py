"""Rasterise SIGMAorbital stroke icons for the desktop window.

The kit ships the icons as SVG. Tk needs a bitmap, so the strokes are
drawn here at the icon's 24 px grid. The mark PNGs are the logo pack.
"""

from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw

_ROOT = Path(__file__).with_name("brand")
_TOKEN = re.compile(r"[MmLlHhVvCcZz]|[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?")


def icon_image(name: str, color: str, size: int = 24):
    """Return a Tk photo of one Orbital icon. The caller must keep the reference."""

    from PIL import ImageTk

    image = render_icon(name, color, size)
    return ImageTk.PhotoImage(image)


def mark_image(on_dark: bool, size: int = 24):
    """The SIGMArecon mark. Mono white on Night ops, mono black on Daylight."""

    from PIL import ImageTk

    path = _ROOT / ("mark-dark.png" if on_dark else "mark-light.png")
    image = Image.open(path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    return ImageTk.PhotoImage(image)


def render_icon(name: str, color: str, size: int = 24) -> Image.Image:
    svg = (_ROOT / "icons" / f"{name}.svg").read_text(encoding="utf-8")
    scale = 4
    canvas = Image.new("RGBA", (24 * scale, 24 * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    ink = _rgb(color) + (255,)
    width = max(1, round(1.25 * scale))
    for path in re.findall(r'\bd="([^"]+)"', svg):
        for sub in _paths(path):
            if len(sub) < 2:
                continue
            pts = [(x * scale, y * scale) for x, y in sub]
            draw.line(pts, fill=ink, width=width, joint="curve")
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def _paths(data: str) -> list[list[tuple[float, float]]]:
    tokens = _TOKEN.findall(data)
    index = 0
    command = ""
    x = y = 0.0
    start = (0.0, 0.0)
    current: list[tuple[float, float]] = []
    paths: list[list[tuple[float, float]]] = []

    def take(count: int) -> list[float]:
        nonlocal index
        values = [float(token) for token in tokens[index : index + count]]
        index += count
        return values

    while index < len(tokens):
        token = tokens[index]
        if token.isalpha():
            command = token
            index += 1
        if command in "Mm":
            if current:
                paths.append(current)
            nx, ny = take(2)
            if command == "m":
                nx, ny = x + nx, y + ny
            x, y = nx, ny
            start = (x, y)
            current = [(x, y)]
            command = "L" if command == "M" else "l"
            continue
        if command in "Ll":
            nx, ny = take(2)
            if command == "l":
                nx, ny = x + nx, y + ny
            x, y = nx, ny
            current.append((x, y))
            continue
        if command in "Hh":
            nx = take(1)[0]
            x = x + nx if command == "h" else nx
            current.append((x, y))
            continue
        if command in "Vv":
            ny = take(1)[0]
            y = y + ny if command == "v" else ny
            current.append((x, y))
            continue
        if command in "Cc":
            numbers = take(6)
            points = list(zip(numbers[0::2], numbers[1::2]))
            if command == "c":
                points = [(x + px, y + py) for px, py in points]
            current.extend(_curve((x, y), points[0], points[1], points[2]))
            x, y = points[2]
            continue
        if command in "Zz":
            current.append(start)
            paths.append(current)
            current = []
            x, y = start
            continue
        break
    if current:
        paths.append(current)
    return paths


def _curve(p0, p1, p2, p3, steps: int = 12) -> list[tuple[float, float]]:
    points = []
    for step in range(1, steps + 1):
        t = step / steps
        u = 1 - t
        x = u**3 * p0[0] + 3 * u**2 * t * p1[0] + 3 * u * t**2 * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u**2 * t * p1[1] + 3 * u * t**2 * p2[1] + t**3 * p3[1]
        points.append((x, y))
    return points


def _rgb(color: str) -> tuple[int, int, int]:
    text = color.removeprefix("#")
    return tuple(int(text[index : index + 2], 16) for index in (0, 2, 4))
