"""Versioned preferences for the browser workspace and its launcher."""

import re
from threading import Lock

from ax206_dashboard.about import about_facts, licence_lines
from ax206_dashboard.protocol_error import StudioError
from ax206_dashboard.service_data import _reject_links
from ax206_dashboard.settings import (
    APPEARANCE_DEFAULTS, DISPLAY_DEFAULTS, LOGGING_DEFAULTS, NIGHT_SCHEDULE_DEFAULTS,
    PER_DISPLAY_BACKLIGHT, PRIVACY_DEFAULTS, _bounded_int, _parsed,
)
from ax206_dashboard.state_json import read_json, write_json
from ax206_dashboard.studio_library import revision


LOG_NAME = 'ax206-engine.log'
VERBOSE_LOG_LEVELS = ('DEBUG', 'TRACE')
SECTIONS = {
    'appearance': dict(APPEARANCE_DEFAULTS),
    'general': {'restore_dashboards': True, 'start_minimized': False, 'keep_in_tray': True,
                'library_profile': 'default'},
    'displays': {'reconnect_displays': DISPLAY_DEFAULTS['reconnect_displays'],
                 'default_backlight': PER_DISPLAY_BACKLIGHT, 'frame_rate_cap': 1,
                 'changed_frames_only': False, 'dim_after_minutes': 0, 'night_schedule': False,
                 'sleep_behavior': 'keep', 'shutdown_timestamp': False, **NIGHT_SCHEDULE_DEFAULTS},
    'privacy': {key: PRIVACY_DEFAULTS[key] for key in ('allow_remote_sources', 'proxy_mode')},
    'logging': {**{key: LOGGING_DEFAULTS[key] for key in ('max_file_mb', 'keep_days', 'log_usb_traffic')},
                'logging_level': 'INFO'},
    'developer': {'developer_mode': False, 'widget_bounds': False, 'highlight_redraw': False},
}
DEFAULTS = {key: value for group in SECTIONS.values() for key, value in group.items()}


class StudioSettings:
    def __init__(self, state, library, logs, *, restore):
        self.path = state / 'browser-settings.json'
        self.library = library
        self.desktop = None
        self.logs = logs
        self.defaults = {**DEFAULTS, 'restore_dashboards': restore}
        self.defaults_by_section = {name: {key: self.defaults[key] for key in group}
                                    for name, group in SECTIONS.items()}
        self.values = dict(self.defaults)
        self.lock = Lock()
        self.on_change = lambda previous, current: None
        try:
            stored = read_json(self.path)
        except FileNotFoundError:
            pass
        else:
            if (not isinstance(stored, dict) or type(stored.get('version')) is not int
                    or stored['version'] != 1 or not isinstance(stored.get('preferences'), dict)):
                raise ValueError('Unsupported browser settings document.')
            self.values = self.validated({**self.defaults, **stored['preferences']})
        self.active_profile = self.values['library_profile']
        self.active_library = self.library_path(self.active_profile)

    @staticmethod
    def profile_name(value):
        name = value.strip().lower() if isinstance(value, str) else ''
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,39}', name) or re.fullmatch(r'con|prn|aux|nul|com[0-9]|lpt[0-9]', name):
            raise ValueError('Use a folder name with 1–40 letters, numbers, underscores, or hyphens.')
        return name

    def library_path(self, profile):
        if profile == 'default':
            return self.library
        root = self.library / 'profiles'
        root.mkdir(exist_ok=True)
        _reject_links(self.library, root)
        folder = root / profile
        folder.mkdir(exist_ok=True)
        _reject_links(root, folder)
        # Library components must stay within the service-managed tree.
        for component in ('canvases', 'widgets', 'plugins', 'layouts'):
            child = folder / component
            if child.exists() or child.is_symlink():
                _reject_links(folder, child)
        return folder

    def validated(self, values):
        if not values.keys() <= self.defaults.keys():
            raise ValueError('The document contains unsupported settings.')
        # A browser import is strict. Desktop theme files historically accept aliases.
        if 'theme' in values and values['theme'] not in ('dark', 'light', 'system', 'contrast'):
            raise ValueError('Choose a supported theme.')
        if 'proxy_mode' in values and values['proxy_mode'] not in ('system', 'none'):
            raise ValueError('Choose the system proxy or a direct connection.')
        backlight = values.get('default_backlight')
        if type(backlight) is int and backlight == PER_DISPLAY_BACKLIGHT:
            parsed = _parsed({key: value for key, value in values.items() if key != 'default_backlight'})
            parsed['default_backlight'] = PER_DISPLAY_BACKLIGHT
        else:
            parsed = _parsed(values)
        if 'library_profile' in values:
            parsed['library_profile'] = self.profile_name(values['library_profile'])
        if 'shutdown_timestamp' in values:
            if not isinstance(values['shutdown_timestamp'], bool):
                raise ValueError('Shutdown timestamp must be true or false.')
            parsed['shutdown_timestamp'] = values['shutdown_timestamp']
        for key in ('night_start', 'night_end'):
            if key in values:
                value = values[key]
                if not isinstance(value, str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', value):
                    raise ValueError('Enter a night schedule time from 00:00 to 23:59.')
                parsed[key] = value
        if 'night_brightness_cap' in values:
            parsed['night_brightness_cap'] = _bounded_int(values['night_brightness_cap'], 0, 100,
                                                        'Night brightness cap must be from 0 to 100%.')
        return {key: parsed[key] for key in values}

    @staticmethod
    def effective_level(values):
        level = values['logging_level']
        return 'INFO' if level in VERBOSE_LOG_LEVELS and not values['developer_mode'] else level

    def snapshot(self):
        values = self.values
        return {'revision': revision(values), 'preferences': values, 'desktop_available': self.desktop is not None,
                'active_library_profile': self.active_profile, 'library_folder': str(self.active_library),
                'log_folder': str(self.logs), 'effective_logging_level': self.effective_level(values)}

    def update(self, request):
        with self.lock:
            previous = self.values
            if request.get('revision') != revision(previous):
                raise StudioError(409, 'settings_conflict', 'Settings changed in another tab. Reload and try again.')
            try:
                changes = self.validated(self._changes(request))
                updated = {**previous, **changes}
                if (request['action'] == 'save' and changes.get('logging_level') in VERBOSE_LOG_LEVELS
                        and not updated['developer_mode']):
                    raise ValueError('Turn on Developer mode to select DEBUG or TRACE.')
            except ValueError as exc:
                raise StudioError(400, 'invalid_settings', str(exc)) from exc
            if updated != previous:
                try:
                    if updated['library_profile'] != previous['library_profile']:
                        self.library_path(updated['library_profile'])
                    write_json(self.path, {'version': 1, 'preferences': updated})
                except (OSError, ValueError) as exc:
                    raise StudioError(503, 'settings_save_failed', 'Studio could not save the preferences.') from exc
                self.values = updated
                self.on_change(previous, updated)
            return self.snapshot()

    def _changes(self, request):
        action = request.get('action')
        if action == 'save' and set(request) == {'revision', 'action', 'changes'}:
            changes = request['changes']
            if isinstance(changes, dict) and changes:
                return changes
        if action == 'reset' and set(request) == {'revision', 'action', 'section'}:
            section = request['section']
            if isinstance(section, str) and section in self.defaults_by_section:
                return self.defaults_by_section[section]
        if action == 'import' and set(request) == {'revision', 'action', 'document'}:
            document = request['document']
            if (isinstance(document, dict) and set(document) == {'format', 'version', 'preferences'}
                    and document['format'] == 'ax206-browser-settings'
                    and type(document['version']) is int and document['version'] == 1
                    and isinstance(document['preferences'], dict)):
                return {**self.defaults, **document['preferences']}
        raise ValueError('Provide a supported settings change or a version 1 browser settings export.')

    def export(self):
        return {'format': 'ax206-browser-settings', 'version': 1, 'preferences': self.values}

    def about(self):
        facts = about_facts('stable')
        facts['version'] = facts['version'].split(' · ')[0]
        facts['host_agent'] = 'Running in the engine'
        facts['sensor_provider'] = 'See live readings in Data sources'
        return {'facts': facts, 'licences': licence_lines()}

    def tail(self):
        path = self.logs / LOG_NAME
        try:
            with path.open('rb') as stream:
                size = stream.seek(0, 2)
                start = max(0, size - 32768)
                stream.seek(start)
                data = stream.read(32768)
        except FileNotFoundError:
            data, start = b'', 0
        if start:
            data = data.partition(b'\n')[2]
        return {'name': LOG_NAME, 'lines': data.decode('utf-8', 'replace').splitlines()[-100:]}
