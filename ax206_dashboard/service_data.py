"""Windows service paths and allowlisted desktop data import."""

import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import shutil
import stat
from tempfile import NamedTemporaryFile
import time

from ax206_dashboard.assignments import Assignments
from ax206_dashboard.canvas_library import CanvasLibrary
from ax206_dashboard.catalog import DisplayStore
from ax206_dashboard.compatibility import AGENT_IDENTITY_FILE, local_agent_id
from ax206_dashboard.compound import WidgetLibrary
from ax206_dashboard.mosaic import MosaicArrangement
from ax206_dashboard.plugins import PluginLibrary, bundled_plugins
from ax206_dashboard.session import SessionStore
from ax206_dashboard.settings import AppSettings
from ax206_dashboard.weather import configuration
from ax206_dashboard.widget_style import WidgetDefaults


PRODUCT = Path('SigmaRecon') / 'AX206 Dashboard'
from ax206_dashboard.service_names import SERVICE_NAME
from ax206_dashboard.state_json import read_json, write_json
LIBRARY_FILES = ('layouts/last-session.json', 'layouts/assignments.json', 'canvases/*.canvas.json',
                 'widgets/*.widget.json', 'widget-defaults.json', 'plugins/*/plugin.json')


@dataclass(frozen=True)
class ServicePaths:
    state: Path
    library: Path
    logs: Path
    restore: bool
    verify_keys: tuple[str, ...]
    browser_port: int

    @classmethod
    def load(cls, config):
        config = Path(config)
        if not config.is_absolute() or config.name != 'service.json' or config.parent.name != 'config':
            raise ValueError('Use an absolute path to config/service.json.')
        raw = read_json(config)
        if not isinstance(raw, dict) or type(raw.get('version')) is not int or raw['version'] != 1:
            raise ValueError('Unsupported service configuration version.')
        root = config.parent.parent
        if str(root).startswith(('\\\\', '//')):
            raise ValueError('Service state must use a local volume.')
        directories = []
        for key, name in (('state_directory', 'state'), ('library_directory', 'library'), ('log_directory', 'logs')):
            value = raw.get(key, '')
            path = root / name
            if not isinstance(value, str) or Path(value) != path or not path.is_dir():
                raise ValueError(f'{key} must be the existing directory {path}.')
            _reject_links(root, path)
            directories.append(path)
        _reject_links(root, config)
        restore = raw.get('restore_assignments')
        keys = raw.get('verify_panel_keys', [])
        port = raw.get('browser_port', 8765)
        if (type(restore) is not bool or not isinstance(keys, list)
                or any(not isinstance(key, str) or not key for key in keys)
                or len(keys) != len(set(keys))):
            raise ValueError('Invalid restore preference or verification panel keys.')
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError('browser_port must be an integer from 1024 through 65535.')
        return cls(*directories, restore, tuple(keys), port)


def _reject_links(root, path):
    for part in (path, *path.parents):
        info = part.lstat()
        if part.is_symlink() or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f'Reparse points are not supported: {part}')
        if part == root:
            return
    raise ValueError(f'{path} is outside {root}.')


def _copy(root, source, destination):
    _reject_links(root, source)
    if not source.is_file():
        raise ValueError(f'Expected an ordinary file at {source}.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def load_service_data(state, library):
    catalog = DisplayStore(state / 'displays.json')
    settings = AppSettings(state / 'settings.json')
    plugins = PluginLibrary(state / 'plugins.json', library / 'plugins')
    for store in (catalog, settings, plugins):
        if store.load_error:
            raise ValueError(store.load_error)
    panels = {row.name: asdict(row) for row in catalog.displays}
    if len(panels) != len(catalog.displays) or len({row['key'] for row in panels.values()}) != len(panels):
        raise ValueError('Saved displays contain duplicate names or device keys.')
    for mosaic in settings.mosaics:
        MosaicArrangement.from_record(mosaic)
    return panels, plugins


def stage_import(output, destination, *, installation=None, library=None, verify_keys=()):
    output = Path(output).absolute()
    destination = Path(destination)
    if not destination.is_absolute() or str(destination).startswith(('\\\\', '//')):
        raise ValueError('The final destination must be an absolute local path.')
    if installation is None and library is not None:
        raise ValueError('Select an installation when overriding the library.')
    state, staged_library = output / 'state', output / 'library'
    output.mkdir()
    for directory in (state, staged_library, output / 'config', output / 'logs'):
        directory.mkdir()

    restore = True
    if installation is not None:
        source = Path(installation).resolve(strict=True)
        source_settings = source / 'settings.json'
        _reject_links(source, source_settings)
        settings = AppSettings(source_settings)
        if settings.load_error:
            raise ValueError(settings.load_error)
        restore = settings.restore_dashboards
        original_library = Path(library or settings.library_folder).expanduser()
        if not original_library.is_absolute():
            original_library = source / original_library
        original_library = original_library.resolve(strict=True)
        if not original_library.is_dir():
            raise ValueError('The source library is not a directory.')
        for name in (AGENT_IDENTITY_FILE, 'displays.json'):
            path = source / name
            if path.exists() or path.is_symlink():
                _copy(source, path, state / name)
        plugin_path = source / 'plugins.json'
        if plugin_path.exists() or plugin_path.is_symlink():
            _reject_links(source, plugin_path)
            raw = read_json(plugin_path)
            if not isinstance(raw, dict):
                raise ValueError('Invalid desktop plugin configuration.')
            fields = {'display', 'smoothing', 'sample_ms', 'picker'}
            cleaned = {name: {key: value for key, value in record.items() if key in fields}
                       for name, record in raw.get('fields', {}).items() if isinstance(record, dict)}
            write_json(state / 'plugins.json', {'enabled': raw.get('enabled', {}), 'fields': cleaned,
                                                'include_ipv6': raw.get('include_ipv6', False),
                                                'weather': configuration(raw.get('weather'))})
        write_json(state / 'settings.json', {'mosaics': settings.mosaics})
        for pattern in LIBRARY_FILES:
            for item in original_library.glob(pattern):
                _copy(original_library, item, staged_library / item.relative_to(original_library))

    local_agent_id(state)
    panels, _ = load_service_data(state, staged_library)
    accepted_keys = {row['key'] for row in panels.values()}
    if set(verify_keys) - accepted_keys or len(verify_keys) != len(set(verify_keys)):
        raise ValueError('Verification keys must be distinct saved panel keys.')
    validate_library(state, staged_library)
    write_json(output / 'config' / 'service.json', {
        'version': 1, 'state_directory': str(destination / 'state'),
        'library_directory': str(destination / 'library'), 'log_directory': str(destination / 'logs'),
        'restore_assignments': restore, 'verify_panel_keys': list(verify_keys),
    })


def validate_library(state, library):
    agent_id = local_agent_id(state)
    _, plugins = load_service_data(state, library)
    canvas, widgets = CanvasLibrary(library), WidgetLibrary(library)
    canvas.entries()
    widgets.entries()
    if canvas.errors or widgets.errors:
        raise ValueError('; '.join(canvas.errors + widgets.errors))
    manifest_ids = {path.parent.name for path in (library / 'plugins').glob('*/plugin.json')}
    installed_ids = {view.plugin.id for view in plugins.views()} - {plugin.id for plugin in bundled_plugins()}
    if manifest_ids != installed_ids:
        raise ValueError('One or more installed plugins failed validation.')
    WidgetDefaults(library).load()
    session = SessionStore(library)
    session.load()
    assignment_file = session.path.with_name('assignments.json')
    if assignment_file.exists():
        Assignments(None, agent_id)._validate(read_json(assignment_file))


def main():
    parser = argparse.ArgumentParser(description='Stage a fresh or imported Windows service data tree.')
    parser.add_argument('--installation', type=Path)
    parser.add_argument('--library', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--destination', type=Path, default=Path(os.getenv('ProgramData', r'C:\ProgramData')) / PRODUCT)
    parser.add_argument('--verify-panel', action='append', default=[])
    args = parser.parse_args()
    try:
        stage_import(args.output, args.destination, installation=args.installation, library=args.library,
                     verify_keys=args.verify_panel)
    except (OSError, ValueError, AttributeError) as exc:
        parser.exit(1, f'Service import failed: {exc}\n')


if __name__ == '__main__':
    main()
