"""Bounded, recursive compound widgets with independently bound leaf elements."""

from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
import re
import uuid

TRANSIENT = {'history', 'history_max', 'secondary_history', 'secondary_value',
             'network_name', 'network_address', 'weather_live_location', 'weather_live_country',
             'weather_status', 'weather_updated'}
MAX_DEPTH = 4
MAX_CHILDREN = 32
MAX_NODES = 1024


def leaf_paths(widgets, path=()):
    for widget in widgets:
        if widget.get('kind') == 'COMPOUND':
            yield from leaf_paths(widget['compound']['children'], path + (widget,))
        else:
            yield path + (widget,)


def leaves(widgets):
    for path in leaf_paths(widgets):
        yield path[-1]


def fresh_editor_ids(widgets):
    """A copied definition gets independent navigation memory at every level."""
    for widget in widgets:
        if widget.get('kind') == 'COMPOUND':
            widget['editor_id'] = uuid.uuid4().hex
            fresh_editor_ids(widget['compound']['children'])


def layout_copy(widgets, *, signature=False):
    """Strip live fields recursively, preserving static text in edit signatures."""
    result = []
    for widget in widgets:
        item = {key: deepcopy(value) for key, value in widget.items() if key not in TRANSIENT}
        if signature:
            item.pop('editor_id', None)
        if signature and item.get('source'):
            item.pop('value', None)
        if item.get('kind') == 'COMPOUND':
            item['compound']['children'] = layout_copy(item['compound']['children'], signature=signature)
        result.append(item)
    return result


def make_compound(items, ident, name='Compound'):
    from ax206_dashboard.arrange import bounds
    from ax206_dashboard.session import clean_widgets
    if not items or len(items) > MAX_CHILDREN:
        raise ValueError('Choose 1–32 widgets.')
    clean_widgets(items)  # Reject malformed/cyclic input before copying it.
    x, y, w, h = bounds(items)
    children = deepcopy(items)
    for index, item in enumerate(children):
        item.update(id=f'e{index + 1}', x=item['x'] - x, y=item['y'] - y)
        item.pop('group', None)
        if item.get('source') and not item.get('plugin'):
            from ax206_dashboard.plugins import bundled_plugins
            item['plugin'] = next((plugin.id for plugin in bundled_plugins()
                if any(field.source == item['source'] for field in plugin.fields)), 'system-monitor'
                if str(item['source']).startswith('/NET/') else 'unknown')
    result = dict(id=ident, editor_id=uuid.uuid4().hex, kind='COMPOUND', label=name, value='', unit='', source='', plugin='',
                x=x, y=y, w=w, h=h, accent='#e8ecef', refresh='1000MS', caution='', critical='',
                style={'version': 1, 'padding': dict.fromkeys(('top', 'right', 'bottom', 'left'), 0),
                       'elements': {'label': {'visible': False}}},
                compound={'version': 1, 'size': [w, h], 'children': children})
    clean_widgets([result])
    return result


def qualified_readings(library):
    """Plugin-qualified readings prevent similarly named sources from crossing."""
    from ax206_dashboard.sensors import source_value
    result = {}
    for view in library.views():
        values = result[view.plugin.id] = {}
        if not view.enabled:
            continue
        for item in view.fields:
            reading = library.reading(view.plugin.id, item.field.id)
            if reading is not None:
                values[item.field.source] = dict(value=source_value(reading, item),
                                                history=list(reading.history), number=reading.number)
    return result


def qualified_sweep(fields, readings):
    from ax206_dashboard.sensors import source_value
    result = {}
    for item in fields:
        plugin = getattr(item, 'plugin_id', '') or ('weather' if item.field.source == 'OUTDOOR °C' else 'system-monitor')
        reading = readings.get(item.field.id)
        if reading is not None:
            result.setdefault(plugin, {})[item.field.source] = dict(value=source_value(reading, item),
                    history=list(getattr(reading, 'history', ())), number=reading.number)
    return result


def refresh_compounds(widgets, values, histories=None, numbers=None, *, qualified=None, network=None, weather=None):
    from ax206_dashboard.sensors import secondary_series_data, sparkline_maximum
    from ax206_dashboard.network_display import graph_identity
    from ax206_dashboard.weather import widget_weather
    changed = 0
    for parent in widgets:
        if parent.get('kind') != 'COMPOUND':
            continue
        for child in leaves(parent['compound']['children']):
            plugin, source = child.get('plugin', ''), child.get('source', '')
            if qualified is None:
                local_values, local_histories, local_numbers = values, histories or {}, numbers or {}
            else:
                # System Info retains its legacy live HOST NAME alias.
                owner = 'system-monitor' if plugin == 'basic' and source == 'HOST NAME' else plugin
                records = qualified.get(owner, {})
                local_values = {key: row['value'] for key, row in records.items()}
                local_histories = {key: row['history'] for key, row in records.items()}
                local_numbers = {key: row['number'] for key, row in records.items()}
            updates = {}
            if source:
                updates.update(value=local_values.get(source, '—'), history=list(local_histories.get(source, ())))
            contexts = network if plugin in ('', 'system-monitor') else {}
            if qualified is not None and contexts:
                contexts = {key: (row[0], local_values.get(key + '/IP', '—')) for key, row in contexts.items()}
            updates.update(graph_identity(child, local_values, contexts))
            updates.update(secondary_series_data(child, local_values, local_histories))
            if child['kind'] == 'SPARKLINE':
                updates['history_max'] = sparkline_maximum(source, local_numbers)
            if plugin in ('', 'weather'):
                updates.update(widget_weather(child, weather))
            for key, value in updates.items():
                if child.get(key) != value:
                    child[key] = value
                    changed += 1
    return changed


def paint_compound(canvas, x, y, w, h, widget, backlight, tag, sx, sy):
    from contextlib import nullcontext
    from ax206_dashboard.dashboard_art import _widget, DESIGN_W, DESIGN_H
    from ax206_dashboard.styled_art import _Layout
    effective = dict(widget, style=widget.get('style', {'version': 1}))
    layout = _Layout(canvas, x, y, w, h, effective, backlight, tag, sx, sy)
    x, y, w, h = layout.label(layout.box, h * .1)
    if min(w, h) < 1:
        return
    basis_w, basis_h = widget['compound']['size']
    clip = canvas.clipped((x, y, x + w, y + h)) if hasattr(canvas, 'clipped') else nullcontext()
    with clip:
        for child in widget['compound']['children']:
            left, top = x + child['x'] * w / basis_w, y + child['y'] * h / basis_h
            bounds = (left, top, left + child['w'] * w / basis_w, top + child['h'] * h / basis_h)
            child_clip = canvas.clipped(bounds) if hasattr(canvas, 'clipped') else nullcontext()
            with child_clip:
                _widget(canvas, x, y, w * DESIGN_W / basis_w, h * DESIGN_H / basis_h,
                        child, backlight, False, tag)


@dataclass(frozen=True)
class WidgetEntry:
    path: Path
    name: str


class WidgetLibrary:
    def __init__(self, folder):
        self.folder = Path(folder).expanduser().resolve() / 'widgets'
        self.errors = []

    def read(self, entry):
        from ax206_dashboard.session import clean_widgets
        raw = json.loads(entry.path.read_text(encoding='utf-8'))
        if not isinstance(raw, dict) or raw.get('format') != 'ax206-widget' or type(raw.get('version')) is not int or raw['version'] != 1:
            raise ValueError('Unsupported saved widget.')
        name = raw.get('name')
        if not isinstance(name, str) or not name.strip() or len(name) > 120:
            raise ValueError('Invalid saved widget name.')
        widget = clean_widgets([raw.get('widget')])[0]
        if widget['kind'] != 'COMPOUND':
            raise ValueError('The widget library requires a compound widget.')
        return name.strip(), widget

    def entries(self):
        self.errors = []
        result = []
        try:
            paths = sorted(self.folder.glob('*.widget.json')) if self.folder.exists() else ()
        except OSError as exc:
            self.errors.append(str(exc))
            return []
        for path in paths:
            try:
                name, _widget = self.read(WidgetEntry(path, ''))
                result.append(WidgetEntry(path, name))
            except (OSError, ValueError) as exc:
                self.errors.append(f'{path.name}: {exc}')
        return sorted(result, key=lambda entry: entry.name.casefold())

    def save(self, name, widget, entry=None):
        from ax206_dashboard.session import clean_widgets
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
            raise ValueError('Widget name must contain 1–120 characters.')
        name = name.strip()
        widget = clean_widgets([widget])[0]
        if widget['kind'] != 'COMPOUND':
            raise ValueError('Only compound widgets can be saved in the widget library.')
        existing = next((row for row in self.entries() if row.name.casefold() == name.casefold()), None)
        if entry is None:
            if existing:
                raise FileExistsError('A widget with this name already exists.')
            slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:48] or 'widget'
            path = self.folder / f'{slug}-{uuid.uuid4().hex[:12]}.widget.json'
        else:
            if entry.path.resolve().parent != self.folder or existing is None or existing.path != entry.path:
                raise ValueError('The saved widget changed. Save again to choose its current entry.')
            path = entry.path
        widget.update(x=0, y=0)
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix('.json.tmp')
        try:
            temporary.write_text(json.dumps(dict(format='ax206-widget', version=1, name=name, widget=widget),
                                           indent=2, allow_nan=False) + '\n', encoding='utf-8')
            if entry is None:
                path.hardlink_to(temporary)
            else:
                temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        return WidgetEntry(path, name)
