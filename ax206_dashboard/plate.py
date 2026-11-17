"""Full-frame identity plate: one centered line, or an alias over the name.

The type is a 5×7 bitmap, scaled up. H1 is the larger line. H2 is the
smaller line under it. The block sits in the middle of the panel.
"""

from __future__ import annotations

from ax206_dashboard.packets import rgb565_be

_INK = rgb565_be(255, 255, 255)
_PAPER = rgb565_be(0, 0, 0)
_H1 = 8
_H2 = 4
_GAP = 18


def render_plate(width: int, height: int, name: str, alias: str = "") -> bytes:
    """RGB565, big-endian, one pixel after another, row by row."""

    if width < 1 or height < 1:
        raise ValueError("width and height must be positive")
    heading = _clean(alias)
    title = _clean(name)
    lines: list[tuple[str, int]] = []
    if heading:
        lines.append((heading, _H1))
        lines.append((title, _H2))
    else:
        lines.append((title, _H1))
    fitted = [(text, _fit(text, scale, width - 16)) for text, scale in lines]
    block_w = max((_width(text, scale) for text, scale in fitted), default=0)
    block_h = sum(7 * scale for _text, scale in fitted) + _GAP * (len(fitted) - 1)
    origin_y = max(0, (height - block_h) // 2)
    frame = bytearray(_PAPER * (width * height))
    y = origin_y
    for text, scale in fitted:
        line_w = _width(text, scale)
        x = max(0, (width - line_w) // 2)
        _draw(frame, width, height, text, x, y, scale)
        y += 7 * scale + _GAP
    return bytes(frame)


def ink_bounds(pixels: bytes, width: int, height: int) -> tuple[int, int, int, int] | None:
    """Inclusive box of white pixels, or None when the frame is blank."""

    left = top = right = bottom = None
    for y in range(height):
        row = y * width * 2
        for x in range(width):
            if pixels[row + x * 2 : row + x * 2 + 2] != _INK:
                continue
            left = x if left is None else min(left, x)
            right = x if right is None else max(right, x)
            top = y if top is None else min(top, y)
            bottom = y if bottom is None else max(bottom, y)
    if left is None:
        return None
    return left, top, right, bottom


def _clean(text: str) -> str:
    return "".join(char for char in text.upper() if char in _FONT or char == " ")


def _fit(text: str, scale: int, limit: int) -> int:
    while scale > 1 and _width(text, scale) > limit:
        scale -= 1
    return scale


def _width(text: str, scale: int) -> int:
    if not text:
        return 0
    return (5 * len(text) + (len(text) - 1)) * scale


def _draw(frame: bytearray, width: int, height: int, text: str, x: int, y: int, scale: int) -> None:
    cursor = x
    for char in text:
        glyph = _FONT.get(char, _FONT[" "])
        for row, bits in enumerate(glyph):
            for col in range(5):
                if (bits >> (4 - col)) & 1 == 0:
                    continue
                for dy in range(scale):
                    py = y + row * scale + dy
                    if not 0 <= py < height:
                        continue
                    for dx in range(scale):
                        px = cursor + col * scale + dx
                        if 0 <= px < width:
                            start = (py * width + px) * 2
                            frame[start : start + 2] = _INK
        cursor += 6 * scale


def _rows(art: str) -> list[int]:
    rows = []
    for line in art.split():
        value = 0
        for char in line:
            value = (value << 1) | (char == "#")
        rows.append(value)
    return rows


_FONT = {
    " ": _rows("..... ..... ..... ..... ..... ..... ....."),
    ".": _rows("..... ..... ..... ..... ..... ..#.. ..#.."),
    "-": _rows("..... ..... ..... ##### ..... ..... ....."),
    "0": _rows(".###. #...# #..## #.#.# ##..# #...# .###."),
    "1": _rows("..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###."),
    "2": _rows(".###. #...# ....# ..##. .#... #.... #####"),
    "3": _rows(".###. #...# ....# ..##. ....# #...# .###."),
    "4": _rows("...#. ..##. .#.#. #..#. ##### ...#. ...#."),
    "5": _rows("##### #.... ####. ....# ....# #...# .###."),
    "6": _rows(".###. #.... #.... ####. #...# #...# .###."),
    "7": _rows("##### ....# ...#. ..#.. .#... .#... .#..."),
    "8": _rows(".###. #...# #...# .###. #...# #...# .###."),
    "9": _rows(".###. #...# #...# .#### ....# ....# .###."),
    "A": _rows(".###. #...# #...# ##### #...# #...# #...#"),
    "B": _rows("####. #...# #...# ####. #...# #...# ####."),
    "C": _rows(".###. #...# #.... #.... #.... #...# .###."),
    "D": _rows("####. #...# #...# #...# #...# #...# ####."),
    "E": _rows("##### #.... #.... ####. #.... #.... #####"),
    "F": _rows("##### #.... #.... ####. #.... #.... #...."),
    "G": _rows(".###. #...# #.... #.### #...# #...# .###."),
    "H": _rows("#...# #...# #...# ##### #...# #...# #...#"),
    "I": _rows("##### ..#.. ..#.. ..#.. ..#.. ..#.. #####"),
    "J": _rows("..### ...#. ...#. ...#. #..#. #..#. .##.."),
    "K": _rows("#...# #..#. #.#.. ##... #.#.. #..#. #...#"),
    "L": _rows("#.... #.... #.... #.... #.... #.... #####"),
    "M": _rows("#...# ##.## #.#.# #...# #...# #...# #...#"),
    "N": _rows("#...# ##..# #.#.# #..## #...# #...# #...#"),
    "O": _rows(".###. #...# #...# #...# #...# #...# .###."),
    "P": _rows("####. #...# #...# ####. #.... #.... #...."),
    "Q": _rows(".###. #...# #...# #...# #.#.# #..#. .##.#"),
    "R": _rows("####. #...# #...# ####. #.#.. #..#. #...#"),
    "S": _rows(".###. #...# #.... .###. ....# #...# .###."),
    "T": _rows("##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#.."),
    "U": _rows("#...# #...# #...# #...# #...# #...# .###."),
    "V": _rows("#...# #...# #...# #...# #...# .#.#. ..#.."),
    "W": _rows("#...# #...# #...# #.#.# #.#.# ##.## #...#"),
    "X": _rows("#...# #...# .#.#. ..#.. .#.#. #...# #...#"),
    "Y": _rows("#...# #...# .#.#. ..#.. ..#.. ..#.. ..#.."),
    "Z": _rows("##### ....# ...#. ..#.. .#... #.... #####"),
}
