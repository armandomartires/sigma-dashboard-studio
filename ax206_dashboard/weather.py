"""Key-free weather/geocoding clients and a bounded background weather feed."""

from copy import deepcopy
from datetime import datetime
import json
import math
import threading
import time
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener, urlopen

SOURCE = 'OUTDOOR °C'


def place(raw):
    if not isinstance(raw, dict):
        raise ValueError('Choose a location from the search results.')
    result = {key: str(raw.get(key) or '').strip()[:256]
              for key in ('name', 'country', 'country_code', 'admin1')}
    result['country_code'] = result['country_code'].upper()
    if not result['name'] or not result['country'] or len(result['country_code']) != 2 or not result['country_code'].isalpha():
        raise ValueError('Location is missing its city or country.')
    for key, limit in (('latitude', 90), ('longitude', 180)):
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value) > limit:
            raise ValueError('Location has invalid coordinates.')
        result[key] = float(value)
    return result


def configuration(raw=None):
    raw = raw if isinstance(raw, dict) else {}
    location = place(raw['location']) if raw.get('location') is not None else None
    revision = raw.get('revision', 0)
    return {'automatic': raw.get('automatic', True) is True, 'enabled': raw.get('enabled', True) is True,
            'location': location, 'revision': revision if type(revision) is int and 0 <= revision < 2**31 else 0}


def location_key(location):
    return tuple(location.get(key) for key in ('name', 'country', 'latitude', 'longitude')) if location else None


def config_key(config):
    return (config['enabled'], config['automatic'], config['revision'],
            None if config['automatic'] else location_key(config['location']))


def initial_state(config, status='CONNECTING'):
    return {'status': status, 'number': None, 'location': deepcopy(config.get('location')),
            'automatic': config['automatic'], 'revision': config['revision'], 'error': '', 'updated': '', 'history': []}


class WeatherClient:
    def __init__(self, fetch=None, *, use_proxy=True):
        self.open_url = urlopen if use_proxy else build_opener(ProxyHandler({})).open
        self.fetch = fetch or self._json

    def _json(self, url):
        request = Request(url, headers={'User-Agent': 'AX206Dashboard/0.1', 'Accept': 'application/json'})
        with self.open_url(request, timeout=8) as response:
            payload = response.read(1_000_001)
        if len(payload) > 1_000_000:
            raise ValueError('Weather service response is too large.')
        result = json.loads(payload)
        if not isinstance(result, dict):
            raise ValueError('Weather service returned an invalid response.')
        return result

    def search(self, query, country_code=''):
        query = query.strip()
        if len(query) < 2:
            raise ValueError('Enter at least two characters for a city or postal code.')
        params = dict(name=query[:256], count=30, language='en', format='json')
        if country_code:
            params['countryCode'] = country_code
        data = self.fetch('https://geocoding-api.open-meteo.com/v1/search?' + urlencode(params))
        if data.get('error'):
            raise ValueError(str(data.get('reason') or 'Location search failed.'))
        results = []
        for row in data.get('results') or []:
            try:
                found = place(row)
            except ValueError:
                continue
            if not country_code or found['country_code'] == country_code:
                results.append(found)
        return results

    def detect(self):
        data = self.fetch('https://ipwho.is/?fields=success,message,city,region,country,country_code,latitude,longitude')
        if data.get('success') is not True:
            raise ValueError(str(data.get('message') or 'Automatic location detection failed.'))
        return place(dict(data, name=data.get('city') or data.get('region') or 'Current location', admin1=data.get('region')))

    def temperature(self, location):
        data = self.fetch('https://api.open-meteo.com/v1/forecast?' + urlencode(dict(
            latitude=location['latitude'], longitude=location['longitude'], current='temperature_2m',
            temperature_unit='celsius', timezone='auto')))
        current = data.get('current') or {}
        number = current.get('temperature_2m')
        if (data.get('error') or isinstance(number, bool) or not isinstance(number, (int, float)) or
                not math.isfinite(number) or not -150 <= number <= 100 or
                (data.get('current_units') or {}).get('temperature_2m') != '°C'):
            raise ValueError('Weather service returned no valid Celsius temperature.')
        stamp = current.get('time')
        if not isinstance(stamp, str) or len(stamp) > 64:
            raise ValueError('Weather service returned no observation time.')
        datetime.fromisoformat(stamp)
        return float(number), stamp


class WeatherFeed:
    """One network worker; config changes invalidate in-flight results."""
    def __init__(self, client=None, clock=time.monotonic):
        self.client = client or WeatherClient()
        self.clock = clock
        self.condition = threading.Condition()
        self.config = configuration({'enabled': False})
        self.state = initial_state(self.config, 'DISABLED')
        self.generation = 0
        self.due = float('inf')
        self.fetched = None
        self.closed = False
        self.worker = threading.Thread(target=self._run, daemon=True, name='weather-feed')
        self.worker.start()

    def configure(self, raw, *, client=None):
        config = configuration(raw)
        with self.condition:
            if config_key(config) == config_key(self.config) and (client is None or client is self.client):
                self.config = config
                return
            if client is not None:
                self.client = client
            self.config = config
            self.generation += 1
            self.state = initial_state(config, 'CONNECTING' if config['enabled'] else 'DISABLED')
            self.fetched = None
            self.due = 0 if config['enabled'] else float('inf')
            self.condition.notify_all()

    def snapshot(self):
        with self.condition:
            state = deepcopy(self.state)
            if self.fetched is not None and self.clock() - self.fetched > 1800:
                state.update(status='UNAVAILABLE', number=None, error='Weather reading expired. Retrying…')
            elif self.fetched is not None:
                state['sampled_monotonic'] = self.fetched
            return state

    def _run(self):
        while True:
            with self.condition:
                if self.closed:
                    return
                remaining = self.due - self.clock()
                if remaining > 0:
                    self.condition.wait(min(remaining, 60))
                    continue
                config, generation, client = deepcopy(self.config), self.generation, self.client
                previous = deepcopy(self.state)
            try:
                location = previous['location']
                if config['automatic'] and previous['status'] != 'READING':
                    location = client.detect()
                with self.condition:
                    if generation != self.generation or self.closed:
                        continue
                if location is None:
                    raise ValueError('Choose a location or enable automatic detection.')
                number, stamp = client.temperature(location)
                state = initial_state(config, 'READING')
                history = previous['history'] if location_key(location) == location_key(previous['location']) else []
                state.update(location=location, number=number, updated=stamp, history=(history + [number])[-60:])
                delay = 600
            except Exception as exc:
                state = initial_state(config, 'UNAVAILABLE')
                state['location'] = previous['location'] or config['location']
                state['error'] = str(exc)[:300] or 'Weather request failed.'
                delay = 300
            with self.condition:
                if generation == self.generation and not self.closed:
                    self.state = state
                    self.fetched = self.clock() if state['status'] == 'READING' else None
                    self.due = self.clock() + delay

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        self.worker.join(timeout=1)


def widget_weather(widget, state=None):
    if widget.get('source') != SOURCE:
        return {}
    state = state or {}
    location = state.get('location') or {}
    number = state.get('number') if state.get('status') == 'READING' else None
    return {'value': f'{number:.1f}' if number is not None else '—',
            'weather_live_location': location.get('name', ''), 'weather_live_country': location.get('country', ''),
            'weather_status': state.get('status', 'CONNECTING'), 'weather_updated': state.get('updated', '')}


def weather_reading(state):
    from ax206_dashboard.sensors import Reading
    state = state or {}
    location = state.get('location') or {}
    number = state.get('number') if state.get('status') == 'READING' else None
    history = tuple(state.get('history') or ()) if number is not None else ()
    sampled = state.get('sampled_monotonic')
    return Reading(f'{number:.1f}' if number is not None else '—', number, 1,
                   state.get('status', 'CONNECTING'), ', '.join(filter(None, (location.get('name'), location.get('country')))) or 'LOCATION NOT SET',
                   '/weather/current/temperature_2m', 'OPEN-METEO', history,
                   f'{min(history):.1f}' if history else '—', f'{max(history):.1f}' if history else '—',
                   (sampled,) if history and sampled is not None else ())
