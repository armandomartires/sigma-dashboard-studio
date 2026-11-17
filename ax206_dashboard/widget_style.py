"""Versioned presentation data, independent of sources and live widget values.

Element IDs address internal parts, not source IDs. Future compound widgets can
use the same style records for their own named elements and separate bindings.
Absent overrides deliberately retain the original widget artwork.
"""

from copy import deepcopy
import json
from pathlib import Path
import re

from ax206_dashboard.plugins import KINDS

SIDES = ('top', 'right', 'bottom', 'left')
LAYOUT_OPTIONS = {
    'align': ('left', 'center', 'right'),
    'valign': ('top', 'middle', 'bottom'),
    'label_position': ('top', 'bottom', 'left', 'right'),
}
ELEMENT_NAMES = {
    'label': 'Label', 'value': 'Value', 'unit': 'Unit',
    'secondary_value': 'Secondary value', 'secondary_unit': 'Secondary unit', 'date': 'Date',
    'footer': 'Location / status', 'interface_name': 'Interface name',
    'ip_address': 'IP address', 'status': 'Empty graph message',
}


def _integer(value, low, high, description):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{description} must be an integer from {low} to {high}.')
    return value


def clean_style(raw):
    if not isinstance(raw, dict) or type(raw.get('version')) is not int or raw['version'] != 1:
        raise ValueError('Unsupported widget style version.')
    if raw.keys() - {'version', 'padding', 'elements', *LAYOUT_OPTIONS}:
        raise ValueError('Unknown widget style field.')
    result = {'version': 1}
    for key, choices in LAYOUT_OPTIONS.items():
        if key in raw:
            if raw[key] not in choices:
                raise ValueError('Invalid widget alignment or label position.')
            result[key] = raw[key]
    if 'padding' in raw:
        padding = raw['padding']
        if not isinstance(padding, dict) or set(padding) != set(SIDES):
            raise ValueError('Widget padding needs top, right, bottom and left.')
        result['padding'] = {side: _integer(padding[side], 0, 4096, 'Padding') for side in SIDES}
    if 'elements' in raw:
        elements = raw['elements']
        if not isinstance(elements, dict) or len(elements) > 64:
            raise ValueError('Invalid widget style elements.')
        cleaned = {}
        for ident, element in elements.items():
            if not isinstance(ident, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', ident):
                raise ValueError('Invalid widget element ID.')
            if not isinstance(element, dict) or element.keys() - {'visible', 'font', 'autofit', 'align', 'valign'}:
                raise ValueError('Invalid widget element style.')
            value = {}
            for axis in ('align', 'valign'):
                if axis in element:
                    if element[axis] not in LAYOUT_OPTIONS[axis]:
                        raise ValueError('Invalid element alignment.')
                    value[axis] = element[axis]
            if 'visible' in element:
                if type(element['visible']) is not bool:
                    raise ValueError('Element visibility must be a boolean.')
                value['visible'] = element['visible']
            if 'autofit' in element:
                if type(element['autofit']) is not bool:
                    raise ValueError('Element autofit must be a boolean.')
                value['autofit'] = element['autofit']
            if 'font' in element:
                font = element['font']
                if not isinstance(font, dict) or set(font) != {'mode', 'size'} or font['mode'] not in ('px', 'percent'):
                    raise ValueError('Invalid widget font specification.')
                value['font'] = {'mode': font['mode'], 'size': _integer(font['size'], 1, 256, 'Font size')}
            cleaned[ident] = value
        result['elements'] = cleaned
    return result


def element_ids(widget):
    kind = widget['kind']
    if kind == 'COMPOUND':
        return ('label',)
    parts = ['label', 'value']
    if kind in ('READOUT', 'METER', 'SPARKLINE', 'GAUGE'):
        parts.append('unit')
    if kind == 'CLOCK':
        parts.append('date')
    if kind == 'SPARKLINE':
        if widget.get('secondary_source'):
            parts.extend(('secondary_value', 'secondary_unit'))
        parts.extend(('interface_name', 'ip_address', 'status'))
    if kind == 'READOUT' and widget.get('source') == 'OUTDOOR °C':
        parts.append('footer')
    return tuple(parts)


def font_pixels(style, ident, automatic, height, scale=1):
    font = style.get('elements', {}).get(ident, {}).get('font')
    if font is None:
        if not autofit(style, ident):
            return max(1, round(16 * scale))
        return max(1, round(automatic))
    return max(1, round(font['size'] * (height / 100 if font['mode'] == 'percent' else scale)))


def visible(style, ident, default=True):
    return style.get('elements', {}).get(ident, {}).get('visible', default)


def autofit(style, ident):
    return style.get('elements', {}).get(ident, {}).get('autofit', True)


class WidgetDefaults:
    """Creation presets, never linked live to existing widget instances."""

    def __init__(self, folder):
        self.path = Path(folder) / 'widget-defaults.json'

    def load(self):
        if not self.path.exists():
            return {}
        raw = json.loads(self.path.read_text(encoding='utf-8'))
        if not isinstance(raw, dict) or type(raw.get('version')) is not int or raw['version'] != 1:
            raise ValueError('Unsupported widget defaults file.')
        kinds = raw.get('kinds')
        if not isinstance(kinds, dict) or kinds.keys() - set(KINDS):
            raise ValueError('Invalid widget defaults types.')
        return {kind: self._clean(preset) for kind, preset in kinds.items()}

    @staticmethod
    def _clean(preset):
        if not isinstance(preset, dict) or preset.keys() - {'w', 'h', 'style'}:
            raise ValueError('Invalid widget defaults.')
        result = {key: _integer(preset.get(key), 1, 480 if key == 'w' else 320, 'Default dimension')
                  for key in ('w', 'h')}
        if 'style' in preset:
            result['style'] = clean_style(preset['style'])
        return result

    def save(self, kind, preset=None):
        if kind not in KINDS:
            raise ValueError('Unknown widget display type.')
        kinds = self.load()
        if preset is None:
            kinds.pop(kind, None)
        else:
            kinds[kind] = self._clean(preset)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.json.tmp')
        temporary.write_text(json.dumps({'version': 1, 'kinds': kinds}, indent=2) + '\n', encoding='utf-8')
        temporary.replace(self.path)

    def apply(self, widget):
        preset = self.load().get(widget['kind'])
        if preset is not None:
            widget.update(deepcopy(preset))
