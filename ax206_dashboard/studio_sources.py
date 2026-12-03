"""Service-owned plugin configuration and the browser's source catalog."""

from dataclasses import asdict
from threading import Lock

from ax206_dashboard.plugins import PluginLibrary
from ax206_dashboard.protocol_error import StudioError
from ax206_dashboard.studio_library import require_revision, revision
from ax206_dashboard.weather import WeatherClient


def active_fields(plugins):
    return tuple(item for view in plugins.views()
                 if view.enabled and view.plugin.id in ('system-monitor', 'weather')
                 for item in view.fields)


class StudioSources:
    def __init__(self, plugins, sampler):
        self.plugins = plugins
        self.sampler = sampler
        self.fields = active_fields(plugins)
        self.catalog = self.static_catalog(plugins)
        self.lock = Lock()
        self.discovery = ()
        self.allow_remote = True
        self.proxy_mode = 'system'
        self.weather_clients = {'system': WeatherClient(), 'none': WeatherClient(use_proxy=False)}

    def _configure_weather(self, plugins):
        self.sampler.weather.configure({
            **plugins.weather,
            'enabled': self.allow_remote and plugins.view('weather').enabled and plugins.weather['enabled'],
        }, client=self.weather_clients[self.proxy_mode])

    def set_network_preferences(self, allow_remote, proxy_mode):
        with self.lock:
            self.allow_remote = allow_remote
            self.proxy_mode = proxy_mode
            self._configure_weather(self.plugins)

    def weather_search_client(self):
        with self.lock:
            if not self.allow_remote:
                raise StudioError(403, 'remote_sources_disabled', 'Enable remote API sources in Settings to search for weather locations.')
            return self.weather_clients[self.proxy_mode]

    def discover(self):
        # A plugin save may wait for the sampler. It must not delay output.
        found = self.sampler.latest.fields
        if found == self.discovery or not self.lock.acquire(blocking=False):
            return
        try:
            self.discovery = found
            if self.plugins.discover(found):
                self.fields = active_fields(self.plugins)
        finally:
            self.lock.release()

    def snapshot(self):
        with self.lock:
            return self._snapshot()

    def _snapshot(self):
        plugins = self.plugins
        views = plugins.views()
        config = {'include_ipv6': plugins.include_ipv6, 'weather': plugins.weather,
                  'plugins': [{'id': view.plugin.id, 'name': view.plugin.name,
                               'enabled': view.enabled, 'bundled': view.plugin.bundled,
                               'fields': [asdict(item) for item in view.fields]} for view in views]}
        # Source discovery changes the catalog independently of operator edits.
        stored = plugins.state_path
        stamp = stored.read_bytes().hex() if stored and stored.exists() else ''
        return {**config, 'revision': revision(stamp)}

    @staticmethod
    def static_catalog(plugins):
        return tuple({'catalog_id': f'{view.plugin.id}/{item.field.id}', 'label': item.display,
                      'kind': item.field.kind, 'unit': item.field.unit, 'accent': item.field.accent,
                      'value': item.field.value, 'source_id': item.field.source, 'plugin_name': view.plugin.name}
                     for view in plugins.views() if view.enabled and view.plugin.id not in ('system-monitor', 'weather')
                     for item in view.fields if item.picker)

    def update(self, request):
        action, changes = request.get('action'), request.get('changes')
        if set(request) != {'revision', 'action', 'changes'} or not isinstance(changes, dict):
            raise StudioError(400, 'invalid_plugin_settings', 'Provide a supported plugin change and the current revision.')
        with self.lock:
            require_revision(request, self._snapshot()['revision'])
            candidate = PluginLibrary(self.plugins.state_path, self.plugins.folder)
            if candidate.load_error:
                raise StudioError(503, 'plugin_settings_unavailable', 'Studio could not load the plugin settings.')
            candidate.discover(self.discovery)
            try:
                error = self.mutate(candidate, action, changes)
            except (ValueError, OverflowError) as exc:
                raise StudioError(400, 'invalid_plugin_settings', 'The plugin change has invalid values.') from exc
            if error:
                if error.startswith('Could not save'):
                    raise StudioError(503, 'plugin_save_failed', 'Studio could not save the plugin settings.')
                raise StudioError(400, 'invalid_plugin_settings', error)
            fields = active_fields(candidate)
            self.sampler.configure(fields)
            self._configure_weather(candidate)
            self.fields = fields
            self.catalog = self.static_catalog(candidate)
            self.plugins = candidate
            return self._snapshot()

    @staticmethod
    def mutate(plugins, action, changes):
        if any(not isinstance(changes[key], str) for key in changes.keys() & {'id', 'field_id'}):
            raise ValueError('Expected a plugin or field ID.')
        if action == 'enabled' and set(changes) == {'id', 'enabled'} and type(changes['enabled']) is bool:
            return plugins.set_enabled(changes['id'], changes['enabled'])
        if action == 'ipv6' and set(changes) == {'enabled'} and type(changes['enabled']) is bool:
            return plugins.set_include_ipv6(changes['enabled'])
        if action == 'weather' and changes and changes.keys() <= {'enabled', 'automatic', 'location'}:
            if any(type(changes[key]) is not bool for key in changes.keys() & {'enabled', 'automatic'}):
                raise ValueError('Expected a switch value.')
            return plugins.set_weather(**changes)
        if action == 'field' and {'id', 'field_id'} < changes.keys() <= {
                'id', 'field_id', 'display', 'sample_ms', 'smoothing', 'picker'}:
            if any(type(changes[key]) is not expected for key, expected in
                   {'display': str, 'sample_ms': int, 'smoothing': str, 'picker': bool}.items() if key in changes):
                raise ValueError('Invalid field settings.')
            return plugins.set_field(changes['id'], changes['field_id'],
                                     **{key: value for key, value in changes.items() if key not in ('id', 'field_id')})
        raise ValueError('Unsupported plugin action.')
