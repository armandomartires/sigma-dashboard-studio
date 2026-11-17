"""Validated editor preferences, separate from compound design records."""

import json
import math
import re
import uuid

ZOOMS = (10, 25, 50, 100, 200, 400, 800)
GRID_SIZES = (1, 2, 4, 8, 16, 32)
VIEW_DEFAULTS = dict(zoom='FIT', grid=False, snap=False, grid_size=8)
PAN_LIMIT = 512


def valid_editor_id(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{32}', value) is not None


def compound_pan_key(widget, scope=()):
    if valid_editor_id(widget.get('editor_id')):
        return widget['editor_id']
    # Legacy records remain untouched; canvas/library scope isolates reused w1 IDs.
    return uuid.uuid5(uuid.NAMESPACE_URL, json.dumps([*scope, widget['id']])).hex


def clean_pan_center(raw):
    if not isinstance(raw, (list, tuple)) or len(raw) != 2 or any(
        type(value) not in (int, float) or not 0 <= value <= 1 or not math.isfinite(value) for value in raw):
        raise ValueError('Invalid compound editor pan center.')
    return [float(value) for value in raw]


def clean_pan_positions(raw):
    result = {}
    if isinstance(raw, dict):
        for ident, center in raw.items():
            if not valid_editor_id(ident):
                continue
            try:
                result[ident] = clean_pan_center(center)
            except ValueError:
                continue
    return dict(list(result.items())[-PAN_LIMIT:])


def clean_view_preferences(raw, *, strict=False):
    result = dict(VIEW_DEFAULTS)
    if not isinstance(raw, dict):
        if strict:
            raise ValueError('Compound editor preferences must be an object.')
        return result
    if strict and raw.keys() - VIEW_DEFAULTS.keys():
        raise ValueError('Unknown compound editor preference.')
    for key in result:
        if key not in raw:
            continue
        value = raw[key]
        if key == 'zoom':
            valid = isinstance(value, str) and value in ('FIT', *(f'{percent}%' for percent in ZOOMS))
        elif key == 'grid_size':
            valid = type(value) is int and value in GRID_SIZES
        else:
            valid = type(value) is bool
        if valid:
            result[key] = value
        elif strict:
            raise ValueError(f'Invalid compound editor {key}.')
    return result
