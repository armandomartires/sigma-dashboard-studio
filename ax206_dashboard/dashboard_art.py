"""Shared dashboard drawings for the studio and device raster renderer.

Callers supply the widgets, their current values, and the backlight level.
The default layout and sparkline history are examples.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
import textwrap
from datetime import datetime

if TYPE_CHECKING:
    import tkinter as tk

DESIGN_W = 480
DESIGN_H = 320

SOURCES = (
    "CPU LOAD %",
    "GPU LOAD %",
    "CPU TEMP °C",
    "LOCAL TIME",
    "NET DOWN",
    "DISK C:",
    "RAM USED",
    "HOST NAME",
)

_DEFAULT = (
    {"id": "w1", "kind": "GAUGE", "label": "CPU LOAD", "value": "17", "unit": "%", "source": "CPU LOAD %", "x": 8, "y": 22, "w": 148, "h": 148, "accent": "#e8ecef", "caution": "70", "critical": "90", "refresh": "1000MS"},
    {"id": "w2", "kind": "GAUGE", "label": "GPU LOAD", "value": "62", "unit": "%", "source": "GPU LOAD %", "x": 164, "y": 22, "w": 148, "h": 148, "accent": "#e8ecef", "caution": "70", "critical": "90", "refresh": "1000MS"},
    {"id": "w3", "kind": "READOUT", "label": "CPU TEMP", "value": "58.2", "unit": "°C", "source": "CPU TEMP °C", "x": 324, "y": 18, "w": 148, "h": 72, "accent": "#e8ecef", "caution": "70", "critical": "90", "refresh": "2000MS"},
    {"id": "w4", "kind": "CLOCK", "label": "LOCAL TIME", "value": "14:41:23", "unit": "", "source": "LOCAL TIME", "x": 324, "y": 96, "w": 148, "h": 74, "accent": "#e8ecef", "caution": "", "critical": "", "refresh": "1000MS"},
    {"id": "w5", "kind": "SPARKLINE", "label": "NET DOWN", "value": "114.6", "unit": "MB/S", "source": "NET DOWN", "x": 8, "y": 178, "w": 300, "h": 78, "accent": "#7fe7ff", "caution": "", "critical": "", "refresh": "500MS"},
    {"id": "w6", "kind": "METER", "label": "DISK C:", "value": "71", "unit": "%", "source": "DISK C:", "x": 316, "y": 178, "w": 156, "h": 56, "accent": "#ffc857", "caution": "80", "critical": "95", "refresh": "5000MS"},
    {"id": "w7", "kind": "METER", "label": "RAM USED", "value": "37", "unit": "%", "source": "RAM USED", "x": 8, "y": 268, "w": 300, "h": 40, "accent": "#e8ecef", "caution": "80", "critical": "95", "refresh": "5000MS"},
    {"id": "w8", "kind": "TEXT", "label": "HOST", "value": "—", "unit": "", "source": "HOST NAME", "x": 316, "y": 248, "w": 156, "h": 60, "accent": "#e8ecef", "caution": "", "critical": "", "refresh": "10000MS"},
)

_SERIES = (46, 52, 48, 61, 58, 70, 66, 74, 63, 68, 60, 55, 58, 49, 52, 44, 48, 42, 46)


def default_widgets() -> list[dict]:
    return [dict(item) for item in _DEFAULT]


def paint_single(
    canvas: tk.Canvas,
    x: int,
    y: int,
    width: int,
    height: int,
    widgets: list[dict],
    *,
    selected: str | None = None,
    grid: bool = False,
    backlight: int = 100,
    banding: bool = False,
    tag: str = "art",
    design_size: tuple[int, int] = (DESIGN_W, DESIGN_H),
) -> list[dict]:
    """Draw one 480×320 example board. Returns hit boxes in canvas pixels."""

    canvas.delete(tag)
    _panel(canvas, x, y, width, height, backlight, tag)
    if grid and width >= 160:
        _grid(canvas, x, y, width, height, backlight, tag)
    if banding:
        _bands(canvas, x, y, width, height, tag)
    boxes = []
    for widget in widgets:
        box = _widget(canvas, x, y, width, height, widget, backlight, selected == widget["id"], tag, design_size)
        boxes.append(box)
    return boxes


def _panel(canvas, x, y, width, height, backlight, tag) -> None:
    canvas.create_rectangle(x, y, x + width, y + height, fill=_dim("#07080a", backlight), outline="", tags=tag)


def _grid(canvas, x, y, width, height, backlight, tag) -> None:
    step_x = width / (DESIGN_W / 8)
    step_y = height / (DESIGN_H / 8)
    ink = _dim("#1c2026", backlight)
    gx = x
    while gx <= x + width:
        canvas.create_line(gx, y, gx, y + height, fill=ink, tags=tag)
        gx += step_x
    gy = y
    while gy <= y + height:
        canvas.create_line(x, gy, x + width, gy, fill=ink, tags=tag)
        gy += step_y


def _bands(canvas, x, y, width, height, tag) -> None:
    band = max(2, height // 80)
    for top in range(y, y + height, band * 2):
        canvas.create_rectangle(x, top, x + width, min(top + band, y + height), fill="#000000", stipple="gray50", outline="", tags=tag)


def _widget(canvas, ox, oy, width, height, widget, backlight, selected, tag, design_size=(DESIGN_W, DESIGN_H)) -> dict:
    sx = width / design_size[0]
    sy = height / design_size[1]
    x = ox + widget["x"] * sx
    y = oy + widget["y"] * sy
    w = widget["w"] * sx
    h = widget["h"] * sy
    if w <= 0 or h <= 0:
        raise ValueError("Widget width and height must be positive.")
    kind = widget["kind"]
    style = widget.get('style', {})
    if kind == 'COMPOUND':
        from ax206_dashboard.compound import paint_compound
        paint_compound(canvas, x, y, w, h, widget, backlight, tag, sx, sy)
    elif style.get('padding') is not None or any(style.get('elements', {}).values()) or any(
            key in style for key in ('align', 'valign', 'label_position')):
        from ax206_dashboard.styled_art import paint_styled
        paint_styled(canvas, x, y, w, h, widget, backlight, tag, sx, sy)
    elif kind == "GAUGE":
        _gauge(canvas, x, y, w, h, widget, backlight, tag)
    elif kind == "READOUT":
        _readout(canvas, x, y, w, h, widget, backlight, tag)
    elif kind == "CLOCK":
        _clock(canvas, x, y, w, h, widget, backlight, tag)
    elif kind == "SPARKLINE":
        _spark(canvas, x, y, w, h, widget, backlight, tag)
    elif kind == "METER":
        _meter(canvas, x, y, w, h, widget, backlight, tag)
    else:
        _text(canvas, x, y, w, h, widget, backlight, tag)
    if selected:
        ink = _dim("#7fe7ff", backlight)
        canvas.create_rectangle(x, y, x + w, y + h, outline=ink, width=2, tags=tag)
        handle = max(6, 8 * min(sx, sy))
        canvas.create_rectangle(x + w - handle, y + h - handle, x + w, y + h, fill=ink, outline="", tags=(tag, "handle"))
    return {"id": widget["id"], "x": x, "y": y, "w": w, "h": h}


def _gauge(canvas, x, y, w, h, widget, backlight, tag) -> None:
    pad = min(w, h) * 0.08
    box = (x + pad, y + pad, x + w - pad, y + h - pad * 2)
    track = _dim("#3a4048", backlight)
    ink = _dim(widget.get("accent") or "#e8ecef", backlight)
    canvas.create_arc(*box, start=225, extent=-270, style='arc', outline=track, width=max(2, int(min(w, h) * 0.04)), tags=tag)
    try:
        fraction = max(0.0, min(1.0, float(widget["value"]) / 100))
    except ValueError:
        fraction = 0
    canvas.create_arc(*box, start=225, extent=-270 * fraction, style='arc', outline=ink, width=max(2, int(min(w, h) * 0.045)), tags=tag)
    size = max(8, int(h * 0.28))
    canvas.create_text((x + w / 2, y + h * 0.46), text=widget["value"], fill=ink, font=("Orbitron", size), tags=tag)
    canvas.create_text((x + w / 2, y + h * 0.82), text=widget["label"], fill=_dim("#7e8790", backlight), font=("Share Tech Mono", max(6, int(h * 0.09))), tags=tag)


def _readout(canvas, x, y, w, h, widget, backlight, tag) -> None:
    muted = _dim("#7e8790", backlight)
    ink = _dim(widget.get("accent") or "#e8ecef", backlight)
    canvas.create_text(x + 4, y + 4, text=widget["label"], fill=muted, anchor="nw", font=("Share Tech Mono", max(6, int(h * 0.18))), tags=tag)
    text = f"{widget['value']} {widget['unit']}".strip()
    size = max(8, int(min(h * .42, (w - 8) / max(1, len(text)) / .7)))
    canvas.create_text(x + 4, y + h * 0.55, text=text, fill=ink, anchor="w", font=("Orbitron", size), tags=tag)
    if widget.get('source') == 'OUTDOOR °C':
        location = ' '.join(str(widget.get('weather_live_location') or '').split()) or 'Location not set'
        country = ' '.join(str(widget.get('weather_live_country') or '').split()) or 'Country not set'
        status = widget.get('weather_status', 'CONNECTING')
        context = f'{location}, {country}' if status == 'READING' else f'{status} · {location}, {country}'
        font = ('Share Tech Mono', max(6, min(10, int(h * .1))))
        canvas.create_text(x + 4, y + h * .79, text=_short_text(canvas, context, font, w - 8),
                           fill=muted, anchor='nw', font=font, tags=(tag, 'weather-location'))


def _clock(canvas, x, y, w, h, widget, backlight, tag) -> None:
    muted = _dim("#7e8790", backlight)
    ink = _dim(widget.get("accent") or "#e8ecef", backlight)
    canvas.create_text(x + 4, y + 2, text=widget["label"], fill=muted, anchor="nw", font=("Share Tech Mono", max(6, int(h * 0.16))), tags=tag)
    canvas.create_text(x + 4, y + h * 0.42, text=widget["value"], fill=ink, anchor="nw", font=("Orbitron", max(8, int(h * 0.34))), tags=tag)
    date = widget.get('clock_date') or datetime.now().strftime("%a  ·  %Y-%m-%d").upper()
    canvas.create_text(x + 4, y + h * 0.78, text=date, fill=muted, anchor="nw", font=("Share Tech Mono", max(6, int(h * 0.14))), tags=tag)


def _spark(canvas, x, y, w, h, widget, backlight, tag) -> None:
    from ax206_dashboard.network_display import graph_footer_parts
    muted = _dim("#7e8790", backlight)
    ink = _dim(widget.get("accent") or "#7fe7ff", backlight)
    paired = bool(widget.get('secondary_source'))
    network = bool(widget.get('network_name'))
    footer_name, footer_address = graph_footer_parts(widget) if network else ('', '')
    footer = bool(footer_name or footer_address)
    other_ink = _dim('#7fe7ff' if (widget.get('accent') or '').lower() == '#ffc857' else '#ffc857', backlight)
    title_size = max(6, int(h * (.14 if paired or network else .16)))
    if paired or network:
        while title_size > 6 and _text_size(canvas, widget['label'], ('Share Tech Mono', title_size))[0] > w - 8:
            title_size -= 1
    title_font = ('Share Tech Mono', title_size)
    caption = widget['label']
    if network and not widget.get('show_interface_name', True):
        for suffix in (' IN / OUT', ' IN', ' OUT'):
            if caption == widget['network_name'] + suffix:
                caption = 'NET' + suffix
                break
    title = _short_text(canvas, caption, title_font, w - 8) if network else caption
    canvas.create_text(x + 4, y + 2, text=title, fill=muted, anchor="nw", font=title_font, tags=tag)
    if paired:
        font = ('Share Tech Mono', max(6, int(h * .11)))
        canvas.create_text(x + 4, y + h * .21, text=f"IN {widget['value']} {widget['unit']}".strip(),
                           fill=ink, anchor='nw', font=font, tags=tag)
        canvas.create_text(x + w - 4, y + h * .21, text=f"OUT {widget.get('secondary_value', '—')} {widget['unit']}".strip(),
                           fill=other_ink, anchor='ne', font=font, tags=tag)
    else:
        canvas.create_text(x + w - 4, y + h * .21 if network else y + 2,
                           text=f"{widget['value']} {widget['unit']}".strip(), fill=ink, anchor="ne",
                           font=("Share Tech Mono", max(6, int(h * (.11 if network else .16)))), tags=tag)
    history = widget.get('history', ())
    outgoing = widget.get('secondary_history', ()) if paired else ()
    left, top, graph_w, graph_h = x + 6, y + h * (.42 if paired or network else .38), w - 12, h * (.48 if paired else .5)
    if footer:
        graph_h = max(1, y + h * .65 - top)
        _network_footer(canvas, x + 4, y + h * .69, w - 8, h * .29, widget, muted, tag)
    for percent in (0, 25, 50, 75, 100):
        gy = top + graph_h * (1 - percent / 100)
        canvas.create_line(left, gy, left + graph_w, gy,
                           fill=_dim('#262d35', backlight), tags=(tag, 'spark-reference'))
    maximum = 100 if widget.get('unit') == '%' else widget.get('history_max')
    if paired:
        maximum = max((*history, *outgoing, 0)) or 1
    count = max(len(history), len(outgoing))
    if count < 2:
        canvas.create_text(x + w / 2, top + graph_h / 2 if network else y + h * .7, text='WAITING FOR SAMPLES', fill=muted,
                           font=('Share Tech Mono', max(6, int(h * .13))), tags=tag)
    else:
        for samples, colour in ((history, ink), (outgoing, other_ink)):
            if len(samples) < 2:
                continue
            # Align the newest samples when a direction has less history.
            span = graph_w * (len(samples) - 1) / (count - 1)
            _series(canvas, left + graph_w - span, top, span, graph_h, colour, tag, samples, maximum=maximum)


def _network_footer(canvas, x, y, w, h, widget, ink, tag):
    from ax206_dashboard.network_display import graph_footer_parts
    name, address = graph_footer_parts(widget)
    for size in range(min(11, max(6, int(h / 3))), 5, -1):
        font = ('Share Tech Mono', size)
        columns = max(1, int(w / max(1, _text_size(canvas, 'M', font)[0])))
        lines = [_short_text(canvas, name, font, w)] if name else []
        lines += [part for line in address.splitlines()
                  for part in (textwrap.wrap(line, columns, break_on_hyphens=False) or [''])]
        line_h = _text_size(canvas, 'M', font)[1] + 1
        count = max(1, int(h / line_h))
        if len(lines) <= count:
            break
    if len(lines) > count:
        message = f' · +{len(lines) - count} MORE'
        message_w = _text_size(canvas, message, font)[0]
        last = _short_text(canvas, lines[count - 1], font, w - message_w)
        lines = lines[:count - 1] + [last + message if message_w < w / 2 else '…']
    for index, line in enumerate(lines):
        canvas.create_text(x, y + index * line_h, text=line, fill=ink, anchor='nw',
                           font=font, tags=(tag, 'network-context'))


def _short_text(canvas, text, font, width):
    if _text_size(canvas, text, font)[0] <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if _text_size(canvas, text[:middle] + '…', font)[0] <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low] + '…'


def _meter(canvas, x, y, w, h, widget, backlight, tag) -> None:
    muted = _dim("#7e8790", backlight)
    ink = _dim(widget.get("accent") or "#e8ecef", backlight)
    canvas.create_text(x + 2, y, text=widget["label"], fill=muted, anchor="nw", font=("Share Tech Mono", max(6, int(h * 0.28))), tags=tag)
    canvas.create_text(x + w - 2, y, text=f"{widget['value']}{widget['unit']}", fill=ink, anchor="ne", font=("Share Tech Mono", max(6, int(h * 0.28))), tags=tag)
    try:
        fraction = max(0.0, min(1.0, float(widget["value"]) / 100))
    except ValueError:
        fraction = 0
    cells = 16
    gap = 2
    cell_w = max(2, (w - gap * (cells - 1)) / cells)
    top = y + h * 0.55
    for index in range(cells):
        left = x + index * (cell_w + gap)
        fill = ink if index < round(cells * fraction) else _dim("#1c2026", backlight)
        canvas.create_rectangle(left, top, left + cell_w, top + max(4, h * 0.28), fill=fill, outline="", tags=tag)


def _text(canvas, x, y, w, h, widget, backlight, tag) -> None:
    ink = _dim(widget.get("accent") or "#e8ecef", backlight)
    source = str(widget.get('source', ''))
    if source == 'NETWORK INTERFACES' or source.startswith('/NET/INTERFACE/'):
        text = widget['label'] + '\n' + str(widget['value'])
        for size in range(min(16, max(6, int(h * .17))), 5, -1):
            font = ('Share Tech Mono', size)
            columns = max(1, int((w - 12) / max(1, _text_size(canvas, 'M', font)[0])))
            lines = [part for line in text.splitlines()
                     for part in (textwrap.wrap(line, columns, break_on_hyphens=False) or [''])]
            text_w, text_h = _text_size(canvas, '\n'.join(lines), font)
            if text_w <= w - 12 and text_h <= h - 8:
                break
        canvas.create_text(x + 6, y + 4, text='\n'.join(lines), fill=ink, anchor='nw',
                           font=font, tags=tag)
        return
    size = max(8, int(min(h * 0.42, (w - 8) / max(1, len(str(widget["value"]))) / 0.65)))
    canvas.create_text(x + w / 2, y + h / 2, text=widget["value"], fill=ink, font=("Rajdhani", size, "bold"), tags=tag)


def _text_size(canvas, text, font):
    if hasattr(canvas, 'text_size'):
        return canvas.text_size(text, font)
    from tkinter import font as tkfont
    face = tkfont.Font(root=canvas, font=font)
    lines = text.splitlines() or ['']
    return max(face.measure(line) for line in lines), len(lines) * face.metrics('linespace')


def _series(canvas, x, y, w, h, ink, tag, samples=_SERIES, maximum=None) -> None:
    low = 0 if maximum is not None else min(0, min(samples))
    peak = maximum if maximum is not None else max(samples)
    span = peak - low or 1
    points = []
    for index, sample in enumerate(samples):
        px = x + (w * index / (len(samples) - 1))
        fraction = max(0, min(1, (sample - low) / span))
        py = y + h - h * fraction
        points.extend((px, py))
    canvas.create_line(*points, fill=ink, width=2, smooth=True, tags=(tag, 'spark-series'))


def _dim(color: str, level: int) -> str:
    factor = max(0, min(100, int(level))) / 100
    text = color.removeprefix("#")
    channels = [int(int(text[index : index + 2], 16) * factor) for index in (0, 2, 4)]
    return "#" + "".join(f"{channel:02x}" for channel in channels)
