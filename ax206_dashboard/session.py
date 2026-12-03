"""Atomic, local dashboard session snapshots in the selected library."""

from __future__ import annotations

import json
from pathlib import Path
import re

from ax206_dashboard.plugins import KINDS
from ax206_dashboard.widget_style import clean_style
from ax206_dashboard.compound_preferences import valid_editor_id
from ax206_dashboard.compound import MAX_DEPTH, MAX_CHILDREN, MAX_NODES
from ax206_dashboard.desktop_monitors import MAX_SCREEN_DIMENSION
from ax206_dashboard.mosaic import MosaicArrangement


def clean_widgets(raw, *, _children=False, _depth=0, _budget=None):
    if not isinstance(raw, list) or len(raw) > (MAX_CHILDREN if _children else 256):
        raise ValueError('A compound may contain at most 32 elements; a dashboard at most 256 widgets.')
    if _budget is None:
        _budget = [0]
    geometry_limit = 4096 if _children else MAX_SCREEN_DIMENSION
    widgets = []
    ids = set()
    for item in raw:
        _budget[0] += 1
        if _budget[0] > MAX_NODES:
            raise ValueError('Dashboard may contain at most 1024 total elements.')
        if not isinstance(item, dict) or item.get('kind') not in KINDS:
            raise ValueError('Invalid saved widget.')
        widget = {}
        for key in ('id', 'label', 'value', 'unit', 'source', 'plugin', 'refresh', 'caution', 'critical'):
            value = item.get(key, '')
            if not isinstance(value, str) or len(value) > 4096:
                raise ValueError('Invalid saved widget text.')
            widget[key] = value
        if not widget['id'] or widget['id'] in ids:
            raise ValueError('Saved widget IDs must be unique.')
        ids.add(widget['id'])
        widget['kind'] = item['kind']
        for key in ('source_ref', 'secondary_source_ref'):
            if key in item:
                from uuid import UUID

                ref = item[key]
                try:
                    valid = (isinstance(ref, dict) and set(ref) == {'version', 'agent_id', 'plugin_id', 'source_id'} and
                             type(ref['version']) is int and ref['version'] == 1 and
                             isinstance(ref['agent_id'], str) and str(UUID(ref['agent_id'])) == ref['agent_id'] and
                             (ref['plugin_id'] is None or isinstance(ref['plugin_id'], str) and 0 < len(ref['plugin_id']) <= 64) and
                             isinstance(ref['source_id'], str) and 0 < len(ref['source_id']) <= 256 and
                             widget['kind'] != 'COMPOUND')
                except ValueError:
                    valid = False
                if not valid:
                    raise ValueError('Invalid qualified widget source.')
                widget[key] = dict(ref)
                widget['source' if key == 'source_ref' else 'secondary_source'] = ref['source_id']
                if key == 'source_ref':
                    widget['plugin'] = ref['plugin_id'] or ''
        if widget['kind'] == 'COMPOUND' and _depth >= MAX_DEPTH:
            raise ValueError('Compounds may be nested at most four levels deep.')
        for key in ('x', 'y', 'w', 'h'):
            value = item.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or not -geometry_limit <= value <= geometry_limit:
                raise ValueError('Invalid saved widget geometry.')
            if key in ('w', 'h') and value <= 0:
                raise ValueError('Saved widget sizes must be positive.')
            widget[key] = value
        accent = item.get('accent', '#e8ecef')
        if not isinstance(accent, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', accent):
            raise ValueError('Invalid saved widget accent.')
        widget['accent'] = accent
        if 'style' in item:
            widget['style'] = clean_style(item['style'])
        if widget['kind'] == 'COMPOUND':
            if 'editor_id' in item:
                if not valid_editor_id(item['editor_id']):
                    raise ValueError('Invalid compound editor identity.')
                widget['editor_id'] = item['editor_id']
            spec = item.get('compound')
            if not isinstance(spec, dict) or set(spec) != {'version', 'size', 'children'} or type(spec['version']) is not int or spec['version'] != 1:
                raise ValueError('Invalid compound widget version or fields.')
            size = spec['size']
            if not isinstance(size, list) or len(size) != 2 or any(type(value) is not int or not 1 <= value <= 4096 for value in size):
                raise ValueError('Invalid compound design size.')
            children = clean_widgets(spec['children'], _children=True, _depth=_depth + 1, _budget=_budget)
            for child in children:
                if child['x'] < 0 or child['y'] < 0 or child['x'] + child['w'] > size[0] or child['y'] + child['h'] > size[1]:
                    raise ValueError('Compound elements must stay inside the design bounds.')
            widget['compound'] = dict(version=1, size=list(size), children=children)
            if widget['source'] or widget['plugin'] or item.get('secondary_source') is not None:
                raise ValueError('Compound bindings belong to its elements.')
        elif 'compound' in item:
            raise ValueError('Only COMPOUND widgets may contain elements.')
        for key in ('weather_location', 'weather_country'):
            if key in item:
                if not isinstance(item[key], str) or len(item[key]) > 4096:
                    raise ValueError('Invalid weather location.')
                widget[key] = item[key]
        for key in ('show_interface_name', 'show_ip_address'):
            if key in item:
                if not isinstance(item[key], bool):
                    raise ValueError('Invalid network graph display option.')
                widget[key] = item[key]
        secondary = item.get('secondary_source')
        if secondary is not None:
            if not isinstance(secondary, str) or not secondary or len(secondary) > 4096:
                raise ValueError('Invalid secondary widget source.')
            widget['secondary_source'] = secondary
        group = item.get('group')
        if group is not None:
            if not isinstance(group, str) or not group or len(group) > 128:
                raise ValueError('Invalid saved widget group.')
            widget['group'] = group
        widgets.append(widget)
    return widgets


class SessionStore:
    def __init__(self, folder):
        self.path = Path(folder).expanduser().resolve() / 'layouts' / 'last-session.json'

    def save(self, document):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(document, indent=2, allow_nan=False) + '\n'
        temporary = self.path.with_suffix('.json.tmp')
        temporary.write_text(text, encoding='utf-8')
        temporary.replace(self.path)

    def load(self):
        if not self.path.exists():
            return None
        raw = json.loads(self.path.read_text(encoding='utf-8'))
        if not isinstance(raw, dict) or type(raw.get('version')) is not int or raw['version'] != 1:
            raise ValueError('Unsupported saved dashboard session.')
        raw['widgets'] = clean_widgets(raw.get('widgets'))
        active = raw.get('active', {})
        if not isinstance(active, dict) or len(active) > 32:
            raise ValueError('Invalid saved dashboard targets.')
        raw['active'] = {str(name): clean_widgets(widgets) for name, widgets in active.items()}
        mosaic = raw.get('mosaic')
        if mosaic is not None:
            if not isinstance(mosaic, dict) or not isinstance(mosaic.get('arrangement'), dict):
                raise ValueError('Invalid saved Mosaic session.')
            record = mosaic['arrangement']
            name = record.get('name')
            if not isinstance(name, str):
                raise ValueError('Invalid saved Mosaic name.')
            arrangement = MosaicArrangement.from_record(record)
            mosaic_active = mosaic.get('active')
            if mosaic_active is not None:
                if not isinstance(mosaic_active, dict):
                    raise ValueError('Invalid saved Mosaic stream.')
                excluded = mosaic_active.get('excluded', [])
                if (not isinstance(excluded, list) or len(excluded) > len(arrangement.displays)
                        or any(not isinstance(panel, str) or panel not in arrangement.displays for panel in excluded)):
                    raise ValueError('Invalid saved Mosaic panel exclusions.')
                mosaic_active = {'widgets': clean_widgets(mosaic_active.get('widgets')),
                                 'excluded': sorted(set(excluded))}
            raw['mosaic'] = {'arrangement': arrangement.record(name), 'active': mosaic_active}
        if raw.get('zoom') not in (100, 125, 150, 200):
            raise ValueError('Invalid saved zoom.')
        if raw.get('workspace_mode', 'edit') not in ('edit', 'preview'):
            raise ValueError('Invalid saved workspace mode.')
        for key in ('target', 'preview', 'page'):
            if not isinstance(raw.get(key, ''), str):
                raise ValueError('Invalid saved display selection.')
        return raw
