"""The frame a panel should show, with backlight and orientation applied.

The AX206 client only sends a full blit. Brightness is a scale on the
pixels. 90° and 270° draw a 320×480 image and turn it into the physical
480×320 panel. 180° and 360° turn the landscape image upside down.
0° is unchanged.
"""

from __future__ import annotations

from ax206_dashboard.packets import rgb565_be, solid_rgb565
from ax206_dashboard.plate import render_plate

PHYSICAL_WIDTH = 480
PHYSICAL_HEIGHT = 320


def present_frame(item, *, text: bool) -> bytes:
    angle = item.orientation
    sideways = angle in (90, 270)
    width, height = (PHYSICAL_HEIGHT, PHYSICAL_WIDTH) if sideways else (PHYSICAL_WIDTH, PHYSICAL_HEIGHT)
    show_text = text or item.plate or item.color is None
    if show_text:
        pixels = render_plate(width, height, item.name, item.alias)
    else:
        red, green, blue = item.color
        pixels = solid_rgb565(width, height, red, green, blue)
    return _transform(pixels, width, height, item.backlight, angle)


def dashboard_frame(widgets: list[dict], *, backlight: int = 100, orientation: int = 0,
                    canvas_size=(480, 320)) -> bytes:
    """Render the Designer snapshot and apply the target panel's settings."""

    from ax206_dashboard.render import image_rgb565, layout_image, render_dashboard

    if orientation not in (0, 90, 180, 270, 360):
        raise ValueError("unsupported orientation")
    width, height = (PHYSICAL_HEIGHT, PHYSICAL_WIDTH) if orientation in (90, 270) else (PHYSICAL_WIDTH, PHYSICAL_HEIGHT)
    pixels = (render_dashboard(widgets, width, height) if tuple(canvas_size) == (480, 320)
              else image_rgb565(layout_image(widgets, canvas_size, (width, height))))
    return _transform(pixels, width, height, backlight, orientation)


def _transform(pixels: bytes, width: int, height: int, backlight: int, angle: int) -> bytes:
    pixels = scale_brightness(pixels, backlight)
    turns = {0: 0, 90: 1, 180: 2, 270: 3, 360: 2}[angle]
    for _ in range(turns):
        pixels = rotate_clockwise(pixels, width, height)
        width, height = height, width
    return pixels


def scale_brightness(pixels: bytes, level: int) -> bytes:
    if level >= 100:
        return pixels
    if level <= 0:
        return bytes(len(pixels))
    factor = level / 100
    out = bytearray(len(pixels))
    for index in range(0, len(pixels), 2):
        red, green, blue = _decode(pixels[index], pixels[index + 1])
        out[index : index + 2] = rgb565_be(
            int(red * factor),
            int(green * factor),
            int(blue * factor),
        )
    return bytes(out)


def rotate_clockwise(pixels: bytes, width: int, height: int) -> bytes:
    """Turn a y-down image a quarter turn clockwise."""

    new_width = height
    out = bytearray(len(pixels))
    for y in range(height):
        for x in range(width):
            src = (y * width + x) * 2
            nx = height - 1 - y
            ny = x
            dst = (ny * new_width + nx) * 2
            out[dst : dst + 2] = pixels[src : src + 2]
    return bytes(out)


def _decode(hi: int, lo: int) -> tuple[int, int, int]:
    red = hi & 0xF8
    green = ((hi & 0x07) << 5) | ((lo & 0xE0) >> 3)
    blue = (lo & 0x1F) << 3
    return red, green, blue
