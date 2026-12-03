"""Raster output for the same drawing commands used by the Designer.

No screen capture or USB access: this works without a visible Tk window.
Editor grid, selection handles and simulation effects are never exported.
"""

from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from pathlib import Path
import math
from contextlib import contextmanager

from PIL import Image, ImageDraw, ImageFont

from ax206_dashboard.dashboard_art import DESIGN_H, DESIGN_W, paint_single

_FONTS = {
    "Orbitron": "Orbitron-Medium.ttf",
    "Share Tech Mono": "ShareTechMono-Regular.ttf",
    "Rajdhani": "Rajdhani-SemiBold.ttf",
    "JetBrains Mono": "JetBrainsMono-Regular.ttf",
}
_SCALE = 2


def render_dashboard(widgets: list[dict], width: int = DESIGN_W, height: int = DESIGN_H) -> bytes:
    """Render a widget snapshot to a row-major, big-endian RGB565 buffer."""

    if width < 1 or height < 1:
        raise ValueError("width and height must be positive")
    canvas = _RasterCanvas(width, height)
    paint_single(canvas, 0, 0, width, height, widgets)
    image = canvas.image.resize((width, height), Image.Resampling.LANCZOS)
    return image_rgb565(image)


def image_rgb565(image):
    out = bytearray(image.width * image.height * 2)
    rgb = image.tobytes()
    for src in range(0, len(rgb), 3):
        red, green, blue = rgb[src : src + 3]
        value = ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)
        dst = src // 3 * 2
        out[dst] = value >> 8
        out[dst + 1] = value & 0xFF
    return bytes(out)


def layout_image(widgets, canvas_size, output_size):
    """Render design coordinates into an overlay, fitting saved aspect ratios uniformly."""
    from ax206_dashboard.screen_overlay import MAX_OVERLAY_PIXELS

    width, height = output_size
    scale = min(1, math.sqrt(MAX_OVERLAY_PIXELS / (width * height)))
    width, height = max(1, int(width * scale)), max(1, int(height * scale))
    fit = min(width / canvas_size[0], height / canvas_size[1])
    fitted = tuple(max(1, round(axis * fit)) for axis in canvas_size)
    canvas = _RasterCanvas(*fitted)
    paint_single(canvas, 0, 0, *fitted, widgets, design_size=tuple(canvas_size))
    image = canvas.image.resize(fitted, Image.Resampling.LANCZOS)
    if fitted != (width, height):
        panel = Image.new('RGB', (width, height), 'black')
        panel.paste(image, ((width - fitted[0]) // 2, (height - fitted[1]) // 2))
        image = panel
    return image


def layout_png(widgets, canvas_size, output_size):
    image = layout_image(widgets, canvas_size, output_size)
    result = BytesIO()
    image.save(result, format='PNG', compress_level=1)
    return result.getvalue(), image.size


def frame_image(pixels: bytes, width: int = DESIGN_W, height: int = DESIGN_H) -> Image.Image:
    """Decode a device frame for an exact colour-depth preview."""

    if len(pixels) != width * height * 2:
        raise ValueError("frame size does not match its dimensions")
    rgb = bytearray(width * height * 3)
    for src in range(0, len(pixels), 2):
        value = (pixels[src] << 8) | pixels[src + 1]
        red, green, blue = value >> 11, (value >> 5) & 63, value & 31
        dst = src // 2 * 3
        rgb[dst : dst + 3] = bytes(((red << 3) | (red >> 2), (green << 2) | (green >> 4), (blue << 3) | (blue >> 2)))
    return Image.frombytes("RGB", (width, height), bytes(rgb))


@lru_cache(maxsize=128)
def _font(family: str, size: int) -> ImageFont.FreeTypeFont:
    path = Path(__file__).with_name("fonts") / _FONTS[family]
    return ImageFont.truetype(str(path), max(1, size) * _SCALE)


class _RasterCanvas:
    """The small subset of Canvas used by dashboard_art, backed by Pillow."""

    def __init__(self, width: int, height: int) -> None:
        self.image = Image.new("RGB", (width * _SCALE, height * _SCALE), "#07080a")
        self.draw = ImageDraw.Draw(self.image)

    def delete(self, _tag) -> None:
        # Each render starts with a fresh image; there are no retained items.
        pass

    @contextmanager
    def clipped(self, bounds):
        saved = self.image.copy()
        try:
            yield
        finally:
            box = (max(0, math.ceil(bounds[0] * _SCALE)), max(0, math.ceil(bounds[1] * _SCALE)),
                   min(self.image.width, math.floor(bounds[2] * _SCALE)),
                   min(self.image.height, math.floor(bounds[3] * _SCALE)))
            content = self.image.crop(box) if box[2] > box[0] and box[3] > box[1] else None
            self.image.paste(saved)
            if content is not None:
                self.image.paste(content, box)

    def create_rectangle(self, *coords, fill=None, outline=None, width=1, **_options) -> None:
        self.draw.rectangle(
            [round(value * _SCALE) for value in coords],
            fill=fill or None,
            outline=outline or None,
            width=max(1, round(width * _SCALE)),
        )

    def create_arc(self, *coords, start=0, extent=90, outline=None, width=1, **_options) -> None:
        if extent == 0:
            return
        # Tk counts angles counterclockwise; Pillow counts clockwise.
        self.draw.arc(
            [round(value * _SCALE) for value in coords],
            start=min(-start, -(start + extent)),
            end=max(-start, -(start + extent)),
            fill=outline,
            width=max(1, round(width * _SCALE)),
        )

    def create_line(self, *coords, fill=None, width=1, **_options) -> None:
        points = list(zip(coords[::2], coords[1::2]))
        self.draw.line(
            [(round(x * _SCALE), round(y * _SCALE)) for x, y in points],
            fill=fill,
            width=max(1, round(width * _SCALE)),
            joint="curve",
        )

    def text_size(self, text, font):
        face = _font(font[0], int(font[1]))
        left, top, right, bottom = self.draw.multiline_textbbox((0, 0), text, font=face)
        return (right - left) / _SCALE, (bottom - top) / _SCALE

    def create_clipped_text(self, *coords, clip, **options):
        self.create_text(*coords, clip=clip, **options)

    def create_text(self, *coords, text="", fill=None, font=None, anchor="center", clip=None, **_options) -> None:
        x, y = coords[0] if len(coords) == 1 else coords
        face = _font(font[0], int(font[1]))
        text = str(text)
        left, top, right, bottom = self.draw.textbbox((0, 0), text, font=face)
        w, h = right - left, bottom - top
        ax = 0 if "w" in anchor else (1 if "e" in anchor and anchor != "center" else 0.5)
        ay = 0 if "n" in anchor and anchor != "center" else (1 if "s" in anchor else 0.5)
        position = (x * _SCALE - ax * w - left, y * _SCALE - ay * h - top)
        if clip is None:
            self.draw.text(position, text, font=face, fill=fill)
        else:
            # Crop the drawing surface, not the font. Fixed-size text may be
            # partially visible but cannot paint over padding or neighbours.
            bounds = (max(0, math.ceil(clip[0] * _SCALE)), max(0, math.ceil(clip[1] * _SCALE)),
                      min(self.image.width, math.floor(clip[2] * _SCALE)),
                      min(self.image.height, math.floor(clip[3] * _SCALE)))
            if bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
                return
            tile = self.image.crop(bounds)
            ImageDraw.Draw(tile).text((position[0] - bounds[0], position[1] - bounds[1]), text, font=face, fill=fill)
            self.image.paste(tile, bounds)
