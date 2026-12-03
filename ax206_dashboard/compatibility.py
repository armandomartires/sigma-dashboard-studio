"""Read legacy Studio data and export agent-qualified library snapshots."""

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4



AGENT_IDENTITY_FILE = 'agent-identity.json'
LIBRARY_FORMAT = 'ax206-agent-library'
LIBRARY_VERSION = 2


@dataclass(frozen=True)
class SourceRef:
    agent_id: str
    plugin_id: str | None
    source_id: str
    version: int = field(default=1, init=False)


@dataclass(frozen=True)
class DisplayRef:
    agent_id: str
    driver: str
    device_key: str
    version: int = field(default=1, init=False)


def _write_new_json(path, document):
    text = json.dumps(document, indent=2, allow_nan=False) + '\n'
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, suffix='.json.tmp', delete=False) as output:
            temporary = Path(output.name)
            output.write(text)
        if os.name == 'nt':
            temporary.rename(path)  # Windows declines to replace an existing destination.
        elif hasattr(sys, 'getandroidapilevel'):
            _publish_android_json(temporary, path)
        else:
            path.hardlink_to(temporary)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _publish_android_json(temporary, path):
    # Android app sandboxes can deny hard links. Serialize the existence check
    # and atomic rename with a persistent lock file, released on process exit.
    from fcntl import LOCK_EX, flock

    lock_path = path.with_suffix(path.suffix + '.lock')
    flags = os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW
    with os.fdopen(os.open(lock_path, flags, 0o600), 'wb') as lock:
        flock(lock, LOCK_EX)
        try:
            path.lstat()
        except FileNotFoundError:
            temporary.replace(path)
        else:
            raise FileExistsError(path)


def _read_agent_id(path):
    raw = json.loads(path.read_text(encoding='utf-8'))
    if isinstance(raw, dict) and type(raw.get('version')) is int and raw['version'] == 1:
        value = raw.get('agent_id')
        if isinstance(value, str):
            try:
                if str(UUID(value)) == value:
                    return value
            except ValueError:
                pass
    raise ValueError(f'Invalid local agent identity in {path}.')


def local_agent_id(installation: Path) -> str:
    """Reuse the installation ID, including when two callers initialize at once."""
    path = Path(installation).expanduser() / AGENT_IDENTITY_FILE
    try:
        return _read_agent_id(path)
    except FileNotFoundError:
        agent_id = str(uuid4())
        try:
            _write_new_json(path, {'version': 1, 'agent_id': agent_id})
        except FileExistsError:
            return _read_agent_id(path)
        return agent_id


def _qualify_widgets(widgets, agent_id):
    for widget in widgets:
        source = widget.pop('source', '')
        secondary = widget.pop('secondary_source', '')
        if source or secondary:
            plugin = widget.pop('plugin', '') or None
            if source:
                widget.setdefault('source_ref', asdict(SourceRef(agent_id, plugin, source)))
            if secondary:
                widget.setdefault('secondary_source_ref', asdict(SourceRef(agent_id, plugin, secondary)))
        if widget['kind'] == 'COMPOUND':
            _qualify_widgets(widget['compound']['children'], agent_id)


def _display_selection(name, display_refs):
    if name:
        reference = display_refs.get(name)
        return {'name': name, 'display_ref': asdict(reference) if reference else None}
    return None


def _qualify_arrangement(record, display_refs):
    from ax206_dashboard.mosaic import MosaicArrangement

    arrangement = MosaicArrangement.from_record(record)
    if not isinstance(record.get('name'), str):
        raise ValueError('Invalid saved Mosaic name.')
    return {
        'name': record['name'],
        'layout_id': arrangement.layout,
        'slots': [_display_selection(name, display_refs) for name in arrangement.slots],
        'compensate': arrangement.compensate,
        'bezel_gap': arrangement.bezel_gap,
    }


def _qualify_session(session, agent_id, display_refs):
    _qualify_widgets(session['widgets'], agent_id)
    active = session.pop('active')
    session['active'] = []
    for name, widgets in active.items():
        _qualify_widgets(widgets, agent_id)
        session['active'].append({'display': _display_selection(name, display_refs), 'widgets': widgets})
    for key in ('target', 'preview'):
        session[key] = _display_selection(session.get(key, ''), display_refs)
    mosaic = session.get('mosaic')
    if mosaic is not None:
        mosaic['arrangement'] = _qualify_arrangement(mosaic['arrangement'], display_refs)
        if mosaic['active'] is not None:
            _qualify_widgets(mosaic['active']['widgets'], agent_id)
            mosaic['active']['excluded'] = [_display_selection(name, display_refs)
                                            for name in mosaic['active']['excluded']]
    session['version'] = LIBRARY_VERSION


def read_legacy_library(installation: Path, library: Path) -> dict:
    """Read version 1 data into the agent model, initializing the installation ID if needed."""
    from ax206_dashboard.canvas_library import CanvasLibrary
    from ax206_dashboard.catalog import DisplayStore
    from ax206_dashboard.compound import WidgetLibrary
    from ax206_dashboard.mosaic import MosaicArrangement
    from ax206_dashboard.session import SessionStore
    from ax206_dashboard.settings import AppSettings

    installation = Path(installation).expanduser()
    library = Path(library).expanduser()
    for directory in (installation, library):
        if not directory.is_dir():
            raise ValueError(f'Expected an existing directory at {directory}.')

    catalog = DisplayStore(installation / 'displays.json')
    settings = AppSettings(installation / 'settings.json')
    for store in (catalog, settings):
        if store.load_error:
            raise ValueError(store.load_error)
    names = {panel.name for panel in catalog.displays}
    keys = {panel.key for panel in catalog.displays}
    if len(names) != len(catalog.displays) or len(keys) != len(catalog.displays):
        raise ValueError('The display catalog contains duplicate names or device keys.')

    session = SessionStore(library).load()
    canvas_library = CanvasLibrary(library)
    widget_library = WidgetLibrary(library)
    canvas_entries = canvas_library.entries()
    widget_entries = widget_library.entries()
    errors = canvas_library.errors + widget_library.errors
    if errors:
        raise ValueError('\n'.join(errors))

    agent_id = local_agent_id(installation)
    displays = []
    display_refs = {}
    for panel in catalog.displays:
        record = asdict(panel)
        reference = DisplayRef(agent_id, 'ax206', record.pop('key'))
        display_refs[panel.name] = reference
        displays.append({**record, 'display_ref': asdict(reference)})

    mosaics = [_qualify_arrangement(record, display_refs) for record in settings.mosaics]
    if session is not None:
        _qualify_session(session, agent_id, display_refs)
    canvases = {}
    for entry in canvas_entries:
        canvas = canvas_library.read(entry)
        _qualify_widgets(canvas['widgets'], agent_id)
        canvases[entry.path.name] = {**canvas, 'version': LIBRARY_VERSION}
    widgets = {}
    for entry in widget_entries:
        name, widget = widget_library.read(entry)
        _qualify_widgets([widget], agent_id)
        widgets[entry.path.name] = {'format': 'ax206-widget', 'version': LIBRARY_VERSION, 'name': name, 'widget': widget}

    return {
        'format': LIBRARY_FORMAT,
        'version': LIBRARY_VERSION,
        'local_agent_id': agent_id,
        'displays': displays,
        'session': session,
        'canvases': canvases,
        'widgets': widgets,
        'mosaics': mosaics,
    }


def export_legacy_library(installation: Path, library: Path, destination: Path) -> None:
    """Publish a new snapshot while keeping the inputs readable by legacy Studio."""
    snapshot = read_legacy_library(installation, library)
    _write_new_json(Path(destination).expanduser(), snapshot)
