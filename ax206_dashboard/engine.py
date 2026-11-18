"""Headless dashboard engine. Private JSON-lines IPC over inherited pipes."""

from __future__ import annotations

import base64
from dataclasses import asdict
import json
import queue
import sys
import threading
from types import SimpleNamespace

from ax206_dashboard.live import LiveDashboards
from ax206_dashboard.mosaic import MosaicArrangement
from ax206_dashboard.sensors import SensorFeed


def _sweep_message(sweep, include_weather=False):
    result = asdict(sweep)
    if not include_weather:
        result.pop('weather', None)
    return result


def serve(input_stream, output_stream, *, fake=False):
    import logging
    logger = logging.getLogger('ax206_dashboard')
    logger.setLevel(logging.WARNING)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter('%(asctime)s %(name)s %(levelname)s %(message)s'))
    logger.addHandler(handler)
    from ax206_dashboard.ax206 import AX206Display, list_attached_panels
    from ax206_dashboard.driver import DisplaySessions
    from ax206_dashboard.present import dashboard_frame, present_frame

    panels = {}
    fields = ()
    sessions = DisplaySessions(lambda key: AX206Display(key=key))
    sampler = SensorFeed(hardware=not fake)
    subscribed = False
    weather_configured = False
    last_sequence = -1
    last_mosaic_update = None

    def show(key, pixels):
        if not fake:
            sessions.show(key, pixels)

    def send(name, widgets):
        panel = panels[name]
        show(panel['key'], dashboard_frame(widgets, backlight=panel['backlight'], orientation=panel['orientation']))

    live = LiveDashboards(send, sampler_factory=lambda: sampler, show_mosaic=show)
    commands = queue.Queue()

    def receive():
        try:
            for line in input_stream:
                commands.put(json.loads(line))
        finally:
            commands.put({'op': 'quit'})

    def emit(message):
        output_stream.write(json.dumps(message, ensure_ascii=True) + '\n')
        output_stream.flush()

    threading.Thread(target=receive, daemon=True).start()
    try:
        while True:
            try:
                command = commands.get(timeout=.05)
            except queue.Empty:
                command = None
            if command:
                op = command['op']
                if op == 'quit':
                    return
                try:
                    result = None
                    if op == 'ping':
                        result = 'ready'
                    elif op == 'subscribe':
                        subscribed = True
                    elif op == 'hardware_rows':
                        from ax206_dashboard.hardware import monitor
                        monitor.inject(command['rows'])
                    elif op == 'fields':
                        fields = tuple(SimpleNamespace(field=SimpleNamespace(**item['field']), smoothing=item['smoothing'], sample_ms=item.get('sample_ms', 1000), include_ipv6=item.get('include_ipv6', False), plugin_id=item.get('plugin_id', '')) for item in command['fields'])
                        sampler.configure(fields)
                    elif op == 'weather':
                        weather_configured = True
                        sampler.weather.configure(dict(command['config'], enabled=False) if fake else command['config'])
                    elif op == 'start':
                        panels[command['panel']['name']] = command['panel']
                        live.start(command['panel']['name'], command['widgets'])
                    elif op == 'stop':
                        if command.get('name'):
                            live.stop_targets((command['name'],))
                        else:
                            live.stop()
                    elif op == 'mosaic':
                        arrangement = MosaicArrangement.from_record(command['arrangement'])
                        live.start_mosaic(arrangement, command['widgets'], command['panels'],
                                          command['revision'], command.get('excluded', ()), command.get('retrying', ()))
                    elif op == 'retry_mosaic':
                        live.retry_mosaic(command['name'], command['panel'], command['revision'])
                    elif op == 'scan':
                        result = [] if fake else [asdict(row) for row in list_attached_panels()]
                    elif op == 'show':
                        show(command['key'], base64.b64decode(command['pixels']))
                    elif op == 'present':
                        panel = SimpleNamespace(**command['panel'])
                        show(panel.key, present_frame(panel, text=command['text']))
                    elif op == 'paint':
                        if not fake:
                            sessions.fill(command['key'], command['rgb'])
                    elif op == 'sample':
                        result = _sweep_message(sampler.read(hardware=command['hardware']), weather_configured)
                    else:
                        raise ValueError(f'Unknown engine command: {op}')
                    if 'id' in command:
                        emit({'id': command['id'], 'result': result})
                except Exception as exc:
                    emit({'id': command.get('id'), 'error': str(exc)})
            for name, error, readings, values in live.tick(fields):
                emit({'event': 'frame', 'name': name, 'error': error,
                      'readings': {key: asdict(value) for key, value in readings.items()}, 'values': values})
            if live.mosaic_update is not last_mosaic_update:
                last_mosaic_update = live.mosaic_update
                if last_mosaic_update is not None:
                    emit({'event': 'mosaic', **last_mosaic_update})
            if subscribed and sampler.sequence != last_sequence:
                last_sequence = sampler.sequence
                emit({'event': 'telemetry', 'sweep': _sweep_message(sampler.latest, weather_configured)})
    finally:
        live.close()
        sessions.close()
        sampler.close()
        from ax206_dashboard.hardware import monitor
        monitor.close()


if __name__ == '__main__':
    serve(sys.stdin, sys.stdout, fake='--fake' in sys.argv)
