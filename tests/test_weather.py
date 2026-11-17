"""Weather requests, configuration and asynchronous feed with no real network."""

from copy import deepcopy
from queue import Queue
from threading import Event
from types import SimpleNamespace
import time
from urllib.parse import parse_qs, urlparse

import pytest

from ax206_dashboard.weather import WeatherClient, WeatherFeed, configuration, initial_state, place, widget_weather

A = dict(name='Paris', country='France', country_code='FR', latitude=48.85, longitude=2.35, admin1='Ile-de-France')
B = dict(name='Porto', country='Portugal', country_code='PT', latitude=41.15, longitude=-8.61, admin1='Porto')


def ready(feed, status='READING'):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        state = feed.snapshot()
        if state['status'] == status:
            return state
        Event().wait(.01)
    raise AssertionError(feed.snapshot())


def test_weather_client_country_filter_detection_and_celsius():
    urls = []
    def fetch(url):
        urls.append(url)
        if 'geocoding-api' in url:
            return {'results': [A, B, dict(A, latitude=999)]}
        if 'ipwho.is' in url:
            return dict(A, city=A['name'], success=True)
        return {'current': {'temperature_2m': 10.8, 'time': '2026-11-15T12:00'}, 'current_units': {'temperature_2m': '°C'}}
    client = WeatherClient(fetch)
    assert client.search('Paris & suburbs', 'FR') == [place(A)]
    params = parse_qs(urlparse(urls[-1]).query)
    assert params['countryCode'] == ['FR'] and params['name'] == ['Paris & suburbs']
    assert client.detect()['name'] == 'Paris'
    assert client.temperature(A) == (10.8, '2026-11-15T12:00')
    assert all(url.startswith('https://') for url in urls)
    assert parse_qs(urlparse(urls[-1]).query)['current'] == ['temperature_2m']


@pytest.mark.parametrize('data', [
    {'current': {'temperature_2m': float('nan'), 'time': '2026-11-15T12:00'}, 'current_units': {'temperature_2m': '°C'}},
    {'current': {'temperature_2m': 10, 'time': 'invalid'}, 'current_units': {'temperature_2m': '°C'}},
    {'current': {'temperature_2m': True, 'time': '2026-11-15T12:00'}, 'current_units': {'temperature_2m': '°C'}},
    {'current': {'temperature_2m': 50, 'time': '2026-11-15T12:00'}, 'current_units': {'temperature_2m': '°F'}},
    {'error': True, 'reason': 'bad request'},
])
def test_invalid_weather_data_never_becomes_a_reading(data):
    with pytest.raises(ValueError):
        WeatherClient(lambda url: data).temperature(A)


def test_detection_failure_and_missing_country_are_explicit():
    with pytest.raises(ValueError, match='failed'):
        WeatherClient(lambda url: {'success': False, 'message': 'failed'}).detect()
    with pytest.raises(ValueError, match='country'):
        place(dict(A, country=''))
    with pytest.raises(ValueError, match='coordinates'):
        place(dict(A, latitude=True))


def test_background_detection_cadence_expiry_and_no_duplicate_cache_lookup():
    calls = Queue()
    detects = []
    now = [0]
    client = SimpleNamespace(detect=lambda: detects.append(True) or deepcopy(A),
                             temperature=lambda location: calls.put(location) or (10.8, '2026-11-15T12:00'))
    feed = WeatherFeed(client, lambda: now[0])
    try:
        feed.configure(configuration())
        assert calls.get(timeout=2) == A
        state = ready(feed)
        assert state['location'] == A and state['history'] == [10.8]
        feed.configure(configuration({'location': A}))
        assert feed.snapshot()['number'] == 10.8
        assert len(detects) == 1 and calls.empty()
        now[0] = 600
        with feed.condition:
            feed.condition.notify_all()
        calls.get(timeout=2)
        deadline = time.monotonic() + 2
        while len(feed.snapshot()['history']) != 2 and time.monotonic() < deadline:
            Event().wait(.01)
        assert len(detects) == 1 and len(feed.snapshot()['history']) == 2
        now[0] = 2500
        assert feed.snapshot()['status'] == 'UNAVAILABLE'
        assert widget_weather({'source': 'OUTDOOR °C'}, feed.snapshot())['value'] == '—'
        feed.configure(configuration({'enabled': False}))
        assert feed.snapshot()['status'] == 'DISABLED'
    finally:
        feed.close()


def test_location_change_discards_old_inflight_temperature_without_blocking():
    entered, release = Event(), Event()
    def temperature(location):
        if location['name'] == A['name']:
            entered.set()
            assert release.wait(3)
            return 10, '2026-11-15T12:00'
        return 20, '2026-11-15T12:00'
    feed = WeatherFeed(SimpleNamespace(temperature=temperature))
    try:
        feed.configure(configuration({'automatic': False, 'location': A}))
        assert entered.wait(2)
        feed.configure(configuration({'automatic': False, 'location': B}))
        assert feed.snapshot()['location'] == B and feed.snapshot()['number'] is None
        release.set()
        state = ready(feed)
        assert state['number'] == 20 and state['location'] == B
    finally:
        release.set()
        feed.close()


def test_disabling_during_detection_prevents_a_followup_weather_request():
    entered, release, fetched = Event(), Event(), Event()
    def detect():
        entered.set()
        assert release.wait(2)
        return A
    feed = WeatherFeed(SimpleNamespace(detect=detect, temperature=lambda location: fetched.set()))
    try:
        feed.configure(configuration())
        assert entered.wait(1)
        feed.configure(configuration({'enabled': False}))
        release.set()
        assert not fetched.wait(.1)
        assert feed.snapshot()['status'] == 'DISABLED'
    finally:
        release.set()
        feed.close()


def test_errors_do_not_return_sample_temperature_or_legacy_widget_location():
    def fail(location):
        raise OSError('offline')
    feed = WeatherFeed(SimpleNamespace(temperature=fail))
    try:
        feed.configure(configuration({'automatic': False, 'location': A}))
        state = ready(feed, 'UNAVAILABLE')
        assert 'offline' in state['error'] and state['number'] is None
        widget = {'source': 'OUTDOOR °C', 'value': '18', 'weather_location': 'Wrong city', 'weather_country': 'Wrong country'}
        data = widget_weather(widget, state)
        assert data['value'] == '—' and data['weather_live_location'] == 'Paris'
        assert widget_weather(widget)['weather_live_location'] == ''
    finally:
        feed.close()


def test_weather_configuration_persists_and_rejects_invalid_locations(tmp_path):
    from ax206_dashboard.plugins import PluginLibrary
    library = PluginLibrary(tmp_path / 'plugins.json', None)
    assert library.weather['automatic']
    assert library.set_weather(automatic=False, location=B) is None
    restored = PluginLibrary(tmp_path / 'plugins.json', None)
    assert restored.weather == library.weather and restored.weather['location'] == B
    assert restored.set_weather(location=dict(A, longitude=999))
    assert restored.weather['location'] == B


def test_invalid_saved_manual_location_does_not_silently_enable_ip_detection(tmp_path):
    import json
    from ax206_dashboard.plugins import PluginLibrary
    path = tmp_path / 'plugins.json'
    path.write_text(json.dumps({'weather': {'automatic': False, 'enabled': False,
                                          'location': dict(A, latitude=999)}}), encoding='utf-8')
    library = PluginLibrary(path, None)
    assert library.weather['location'] is None
    assert not library.weather['automatic'] and not library.weather['enabled']


def test_real_engine_replays_weather_configuration_after_restart():
    from ax206_dashboard.engine_client import EngineClient
    client = EngineClient(lambda: [], fake=True, watch=False)
    try:
        assert 'weather' not in client.request('sample', hardware=False)
        config = configuration({'automatic': False, 'location': A})
        client.configure_weather(config)
        assert 'weather' in client.request('sample', hardware=False)
        old = client.process.pid
        client.restart()
        assert client.process.pid != old and client._weather == config
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            client.tick([])
            if client.telemetry is not None and client.telemetry.weather:
                break
            Event().wait(.05)
        assert client.telemetry.weather['location'] == A
        assert client.telemetry.weather['status'] == 'DISABLED'  # Fake engine never makes HTTP calls.
    finally:
        client.close()


def test_slow_weather_does_not_block_sampling_and_reaches_live_frames():
    from ax206_dashboard.sensors import SensorFeed, Sweep
    from ax206_dashboard.plugins import PluginLibrary
    from ax206_dashboard.live import LiveDashboards
    from tests.test_live import _complete
    entered, release = Event(), Event()
    def temperature(location):
        entered.set()
        assert release.wait(3)
        return 10.8, '2026-11-15T12:00'
    weather = WeatherFeed(SimpleNamespace(temperature=temperature))
    feed = SensorFeed(hardware=False, weather=weather)
    feed.sampler.read = lambda **kwargs: Sweep({}, '0', 'TEST', 0)
    sent = []
    live = LiveDashboards(lambda name, widgets: sent.extend(widgets), sampler_factory=lambda: feed)
    try:
        weather.configure(configuration({'automatic': False, 'location': A}))
        assert entered.wait(1)
        before = feed.sequence
        deadline = time.monotonic() + 2
        while feed.sequence == before and time.monotonic() < deadline:
            Event().wait(.01)
        assert feed.sequence > before
        assert feed.read().weather['number'] is None
        release.set()
        ready(weather)
        deadline = time.monotonic() + 2
        while feed.read().weather.get('number') is None and time.monotonic() < deadline:
            Event().wait(.01)
        live.start('Left', [{'source': 'OUTDOOR °C', 'kind': 'READOUT', 'value': '18', 'weather_location': 'Wrong'}])
        live.tick(PluginLibrary(None, None).view('weather').fields)
        _complete(live)
        assert sent[0]['value'] == '10.8'
        assert sent[0]['weather_live_location'] == 'Paris' and sent[0]['weather_live_country'] == 'France'
        assert sent[0]['weather_status'] == 'READING'
    finally:
        release.set()
        live.close()
        feed.close()
