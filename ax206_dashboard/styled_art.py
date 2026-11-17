"""Bounded internal layout for widgets with presentation overrides.

Uses the same canvas drawing protocol as legacy artwork and the device raster.
Named text elements keep presentation independent of live data bindings.
"""

from datetime import datetime
import textwrap

from ax206_dashboard.widget_style import font_pixels, visible, autofit


def default_padding(widget):
    if widget['kind'] == 'GAUGE':
        pad = round(min(widget['w'], widget['h']) * .08)
    else:
        pad = 2 if widget['kind'] == 'METER' else 4
    return dict.fromkeys(('top', 'right', 'bottom', 'left'), pad)


def label_visible(widget):
    source = str(widget.get('source', ''))
    automatic = widget['kind'] != 'TEXT' or source == 'NETWORK INTERFACES' or source.startswith('/NET/INTERFACE/')
    return visible(widget.get('style', {}), 'label', automatic)


class _Layout:
    def __init__(self, canvas, x, y, w, h, widget, backlight, tag, sx, sy):
        from ax206_dashboard.dashboard_art import _dim
        self.canvas, self.widget, self.tag = canvas, widget, tag
        self.style = widget['style']
        self.scale = min(sx, sy)
        padding = self.style.get('padding', default_padding(widget))
        left, right = padding['left'] * sx, padding['right'] * sx
        top, bottom = padding['top'] * sy, padding['bottom'] * sy
        # Resizing a heavily padded widget never creates inverted geometry.
        horizontal = min(1, max(0, w - 1) / max(1, left + right))
        vertical = min(1, max(0, h - 1) / max(1, top + bottom))
        self.box = (x + left * horizontal, y + top * vertical,
                    max(1, w - (left + right) * horizontal), max(1, h - (top + bottom) * vertical))
        self.height = self.box[3]
        self.ink = _dim(widget.get('accent') or '#e8ecef', backlight)
        self.muted = _dim('#7e8790', backlight)
        self.track = _dim('#262d35', backlight)
        self.other = _dim('#7fe7ff' if (widget.get('accent') or '').lower() == '#ffc857' else '#ffc857', backlight)
        self.gap = max(1, 3 * self.scale)

    def font(self, ident, automatic, family='Share Tech Mono'):
        return family, font_pixels(self.style, ident, automatic, self.height, self.scale)

    def line_height(self, ident, automatic):
        from ax206_dashboard.dashboard_art import _text_size
        return _text_size(self.canvas, 'Mg', self.font(ident, automatic))[1] + self.gap

    def text(self, ident, text, box, automatic, *, ink=None, family='Share Tech Mono', align=None,
             valign=None, wrap=False, measure_only=False, clip_box=None):
        from ax206_dashboard.dashboard_art import _text_size, _short_text
        if not text or not visible(self.style, ident):
            return (0, 0) if measure_only else 0
        x, y, w, h = box
        if w < 1 or h < 1:
            return (0, 0) if measure_only else 0
        fit = autofit(self.style, ident)

        def measure(size):
            font = family, size
            line_h = max(1, _text_size(self.canvas, 'Mg', font)[1] + self.gap)
            if wrap:
                columns = max(1, int(w / max(1, _text_size(self.canvas, 'M', font)[0])))
                lines = [part for line in str(text).splitlines()
                         for part in (textwrap.wrap(line, columns, break_on_hyphens=False) or [''])]
            else:
                lines = [str(text).replace('\n', ' ')]
            return font, line_h, lines

        size = self.font(ident, automatic, family)[1]
        if fit:
            low, high = 1, size
            while low < high:
                middle = (low + high + 1) // 2
                font, line_h, lines = measure(middle)
                fits = len(lines) * line_h - self.gap <= h and all(
                    _text_size(self.canvas, line, font)[0] <= w for line in lines)
                if fits:
                    low = middle
                else:
                    high = middle - 1
            size = low
        font, line_h, lines = measure(size)
        count = max(1, int((h + self.gap) / line_h))
        if len(lines) > count:
            more = len(lines) - count
            lines = lines[:count]
            if fit:
                lines[-1] = _short_text(self.canvas, lines[-1], font, max(1, w - _text_size(self.canvas, f' +{more} MORE', font)[0])) + f' +{more} MORE'
        rendered = []
        for index, line in enumerate(lines):
            if fit:
                line = _short_text(self.canvas, line, font, w)
            if fit and _text_size(self.canvas, line, font)[0] > w:
                continue
            rendered.append((index, line, _text_size(self.canvas, line, font)))
        block_w = max((size[0] for _index, _line, size in rendered), default=0)
        block_h = max((index * line_h + size[1] for index, _line, size in rendered), default=0)
        if measure_only:
            return block_w, block_h
        bx, by, bw, bh = self.box
        cx, cy, cw, ch = box if clip_box is None else clip_box
        clip = (max(x, bx, cx), max(y, by, cy), min(x + w, bx + bw, cx + cw), min(y + h, by + bh, cy + ch))
        draw = getattr(self.canvas, 'create_clipped_text', self.canvas.create_text)
        clipping = {'clip': clip} if hasattr(self.canvas, 'create_clipped_text') else {}
        element = self.style.get('elements', {}).get(ident, {})
        align = element.get('align', self.style.get('align', 'left') if align is None else align)
        default_valign = 'middle' if self.style.get('label_position') in ('left', 'right') and label_visible(self.widget) else 'top'
        valign = element.get('valign', self.style.get('valign', default_valign) if valign is None else valign)
        offset_y = (h - block_h) * {'top': 0, 'middle': .5, 'bottom': 1}[valign]
        for index, line, _size in rendered:
            draw(x + (w if align == 'right' else w / 2 if align == 'center' else 0),
                                    y + offset_y + index * line_h, text=line, fill=ink or self.ink,
                                    anchor='ne' if align == 'right' else 'n' if align == 'center' else 'nw',
                                    font=font, tags=(self.tag, 'widget-' + ident), **clipping)
        return min(w, block_w)

    def label(self, box, automatic, default_position='top'):
        if not label_visible(self.widget):
            return box
        x, y, w, h = box
        caption = self.widget['label']
        if self.widget['kind'] == 'SPARKLINE' and not self.widget.get('show_interface_name', True):
            for suffix in (' IN / OUT', ' IN', ' OUT'):
                if caption == self.widget.get('network_name', '') + suffix:
                    caption = 'NET' + suffix
                    break
        position = self.style.get('label_position', default_position)
        if position in ('left', 'right'):
            from ax206_dashboard.dashboard_art import _text_size
            natural = _text_size(self.canvas, caption, self.font('label', automatic))[0] + self.gap
            reserved = min(w * (.4 if autofit(self.style, 'label') else 1), natural)
            label_x = x if position == 'left' else x + w - reserved + self.gap
            self.text('label', caption, (label_x, y, max(0, reserved - self.gap), h), automatic, ink=self.muted)
            return x + reserved if position == 'left' else x, y, max(0, w - reserved), h
        line = min(h * (.35 if autofit(self.style, 'label') else 1), self.line_height('label', automatic))
        label_y = y if position == 'top' else y + h - line
        self.text('label', caption, (x, label_y, w, line), automatic, ink=self.muted)
        return x, y + line if position == 'top' else y, w, max(0, h - line)

    def value(self, box, automatic, *, ident='value', unit_ident='unit', prefix='', value=None, ink=None, family='Orbitron', align=None):
        from ax206_dashboard.dashboard_art import _text_size
        x, y, w, h = box
        unit = self.widget.get('unit', '')
        value = str(self.widget.get('value', '—') if value is None else value)
        element = self.style.get('elements', {}).get(ident, {})
        run_align = element.get('align', self.style.get('align', align or 'left'))
        unit_valign = element.get('valign')
        unit_w = 0
        if unit and visible(self.style, unit_ident):
            unit_w = min(w * .4, _text_size(self.canvas, unit, self.font(unit_ident, automatic * .55))[0] + self.gap)
        if 'align' in self.style or 'align' in element or align is not None:
            value_w, _ = self.text(ident, prefix + value, (x, y, max(0, w - unit_w), h), automatic,
                                  family=family, measure_only=True)
            actual_unit_w, _ = self.text(unit_ident, unit, (x, y, unit_w, h), automatic * .55,
                                        measure_only=True) if unit_w else (0, 0)
            gap = self.gap if value_w and actual_unit_w else 0
            group_w = value_w + gap + actual_unit_w
            start = x + (w - group_w) * {'left': 0, 'center': .5, 'right': 1}[run_align]
            self.text(ident, prefix + value, (start, y, value_w, h), automatic, ink=ink, family=family,
                      align='left', clip_box=box)
            if actual_unit_w:
                self.text(unit_ident, unit, (start + value_w + gap, y, actual_unit_w, h), automatic * .55,
                          ink=ink, align='left', valign=unit_valign, clip_box=box)
            return
        used = self.text(ident, prefix + value, (x, y, max(0, w - unit_w), h), automatic, ink=ink, family=family)
        if unit_w:
            self.text(unit_ident, unit, (x + min(w - unit_w, used + self.gap), y, unit_w, h), automatic * .55, ink=ink,
                      valign=unit_valign)


def paint_styled(canvas, x, y, w, h, widget, backlight, tag, sx, sy):
    from ax206_dashboard.dashboard_art import _series
    from ax206_dashboard.network_display import graph_footer_parts
    layout = _Layout(canvas, x, y, w, h, widget, backlight, tag, sx, sy)
    x, y, w, h = layout.box
    if min(w, h) < 4 * layout.scale:
        return
    kind = widget['kind']
    if kind == 'GAUGE':
        if 'label_position' in layout.style:
            x, y, w, h = layout.label((x, y, w, h), h * .09, default_position='bottom')
        elif label_visible(widget):
            label_h = min(h * (.25 if autofit(layout.style, 'label') else 1), layout.line_height('label', h * .09))
            layout.text('label', widget['label'], (x, y + h - label_h, w, label_h), h * .09, ink=layout.muted,
                        align=layout.style.get('align', 'center'))
            h -= label_h
        if min(w, h) < 4 * layout.scale:
            return
        diameter = max(1, min(w, h) - 4 * layout.scale)
        gx = x + (w - diameter) * {'left': 0, 'center': .5, 'right': 1}[layout.style.get('align', 'center')]
        gy = y + (h - diameter) * {'top': 0, 'middle': .5, 'bottom': 1}[layout.style.get('valign', 'middle')]
        stroke = max(1, diameter * .045)
        box = gx + stroke, gy + stroke, gx + diameter - stroke, gy + diameter - stroke
        try:
            fraction = max(0, min(1, float(widget['value']) / 100))
        except (ValueError, TypeError):
            fraction = 0
        for colour, extent in ((layout.track, -270), (layout.ink, -270 * fraction)):
            canvas.create_arc(*box, start=225, extent=extent, style='arc', outline=colour, width=stroke, tags=tag)
        value_h = diameter * .3
        if not autofit(layout.style, 'value'):
            value_h = min(h, max(value_h, layout.line_height('value', diameter * .25)))
        layout.value((gx + diameter * .16, gy + (diameter - value_h) / 2, diameter * .68, value_h), diameter * .25)
        return

    x, y, w, h = layout.label((x, y, w, h), h * (.16 if kind != 'METER' else .22))
    if min(w, h) < layout.gap * 2:
        return
    if kind == 'SPARKLINE':
        paired = bool(widget.get('secondary_source'))
        names, addresses = graph_footer_parts(widget) if widget.get('network_name') else ('', '')
        parts = [('interface_name', names), ('ip_address', addresses)]
        parts = [(ident, text) for ident, text in parts if text and visible(layout.style, ident)]
        footer_h = min(h * .4, sum(layout.line_height(ident, layout.height * .085) * (2 if ident == 'ip_address' else 1)
                                      for ident, _ in parts)) if parts else 0
        fixed_value = any(not autofit(layout.style, ident) for ident in
                          (('value', 'unit', 'secondary_value', 'secondary_unit') if paired else ('value', 'unit')))
        value_h = min(h * (1 if fixed_value else .3), max(layout.line_height('value', layout.height * .12),
                                  layout.line_height('secondary_value', layout.height * .12) if paired else 0,
                                  layout.line_height('secondary_unit', layout.height * .08) if paired else 0,
                                  layout.line_height('unit', layout.height * .08)))
        value_h = min(value_h, max(0, h - footer_h - layout.gap * 2 - 1))
        if paired:
            layout.value((x, y, w / 2 - layout.gap, value_h), layout.height * .12, prefix='IN ', family='Share Tech Mono', align='left')
            layout.value((x + w / 2, y, w / 2, value_h), layout.height * .12,
                         ident='secondary_value', unit_ident='secondary_unit', prefix='OUT ', value=widget.get('secondary_value', '—'),
                         ink=layout.other, family='Share Tech Mono', align='right')
        else:
            layout.value((x, y, w, value_h), layout.height * .16, family='Share Tech Mono')
        top = y + value_h + layout.gap
        graph_h = max(1, h - value_h - footer_h - layout.gap * 2)
        for percent in (0, 25, 50, 75, 100):
            gy = top + graph_h * (1 - percent / 100)
            canvas.create_line(x, gy, x + w, gy, fill=layout.track, tags=(tag, 'spark-reference'))
        incoming = widget.get('history', ())
        outgoing = widget.get('secondary_history', ()) if paired else ()
        maximum = (max((*incoming, *outgoing, 0)) or 1) if paired else 100 if widget.get('unit') == '%' else widget.get('history_max')
        count = max(len(incoming), len(outgoing))
        if count < 2:
            layout.text('status', 'WAITING FOR SAMPLES', (x, top, w, graph_h), layout.height * .12, ink=layout.muted,
                        align=layout.style.get('align', 'center'))
        else:
            for samples, colour in ((incoming, layout.ink), (outgoing, layout.other)):
                if len(samples) >= 2:
                    span = w * (len(samples) - 1) / (count - 1)
                    _series(canvas, x + w - span, top, span, graph_h, colour, tag, samples, maximum)
        fy = y + h - footer_h
        for index, (ident, text) in enumerate(parts):
            fh = footer_h / len(parts) if index == 0 else y + h - fy
            layout.text(ident, text, (x, fy, w, fh), layout.height * .085, ink=layout.muted, wrap=True)
            fy += fh
    elif kind == 'METER':
        value_h = min(h - layout.gap, layout.line_height('value', layout.height * .24)) if not autofit(layout.style, 'value') else h * .5
        layout.value((x, y, w, value_h), layout.height * .24, family='Share Tech Mono')
        try:
            fraction = max(0, min(1, float(widget['value']) / 100))
        except (ValueError, TypeError):
            fraction = 0
        gap = min(2 * layout.scale, w / 32)
        cell_w = max(0, (w - gap * 15) / 16)
        for index in range(16):
            left = x + index * (cell_w + gap)
            canvas.create_rectangle(left, y + value_h + layout.gap, left + cell_w, y + h,
                                    fill=layout.ink if index < round(16 * fraction) else layout.track, outline='', tags=tag)
    elif kind == 'CLOCK':
        date_h = min(h * (.4 if autofit(layout.style, 'date') else 1), layout.line_height('date', layout.height * .14))
        layout.text('value', widget['value'], (x, y, w, max(0, h - date_h)), layout.height * .34, family='Orbitron')
        layout.text('date', datetime.now().strftime('%a · %Y-%m-%d').upper(), (x, y + h - date_h, w, date_h), layout.height * .14, ink=layout.muted)
    elif kind == 'READOUT':
        footer_h = min(h * (.35 if autofit(layout.style, 'footer') else 1), layout.line_height('footer', layout.height * .1)) if widget.get('source') == 'OUTDOOR °C' else 0
        layout.value((x, y, w, max(0, h - footer_h)), layout.height * .42)
        if footer_h:
            location = ' '.join(str(widget.get('weather_live_location') or 'Location not set').split())
            country = ' '.join(str(widget.get('weather_live_country') or 'Country not set').split())
            status = widget.get('weather_status', 'CONNECTING')
            context = f'{location}, {country}' if status == 'READING' else f'{status} · {location}, {country}'
            layout.text('footer', context, (x, y + h - footer_h, w, footer_h), layout.height * .1, ink=layout.muted)
    else:
        source = str(widget.get('source', ''))
        wrapped = source == 'NETWORK INTERFACES' or source.startswith('/NET/INTERFACE/') or '\n' in str(widget['value'])
        layout.text('value', str(widget['value']), (x, y, w, h), h,
                    family='Rajdhani', wrap=wrapped)
