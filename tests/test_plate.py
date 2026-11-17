"""The identity plate is centered, and an alias sits above the name."""

from ax206_dashboard.plate import ink_bounds, render_plate


def _groups(pixels: bytes, width: int, height: int) -> list[int]:
    heights = []
    run = 0
    for y in range(height):
        row = y * width * 2
        ink = any(pixels[row + x * 2 : row + x * 2 + 2] == b"\xff\xff" for x in range(width))
        if ink:
            run += 1
        elif run:
            heights.append(run)
            run = 0
    if run:
        heights.append(run)
    return heights


def test_a_name_is_centered() -> None:
    width, height = 480, 320
    pixels = render_plate(width, height, "Left")
    bounds = ink_bounds(pixels, width, height)
    assert bounds is not None
    left, top, right, bottom = bounds
    assert abs((left + right) // 2 - width // 2) <= 4
    assert abs((top + bottom) // 2 - height // 2) <= 4
    assert _groups(pixels, width, height) == [56]


def test_an_alias_is_the_larger_line_above_the_name() -> None:
    width, height = 480, 320
    pixels = render_plate(width, height, "Left", "Desk")
    bounds = ink_bounds(pixels, width, height)
    assert bounds is not None
    left, top, right, bottom = bounds
    assert abs((left + right) // 2 - width // 2) <= 4
    assert abs((top + bottom) // 2 - height // 2) <= 4
    alias_h, name_h = _groups(pixels, width, height)
    assert alias_h > name_h
    assert alias_h == 56
    assert name_h == 28
