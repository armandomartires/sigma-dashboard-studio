"""Studio-owned engine supervisor; design state survives child replacement."""

from __future__ import annotations

import base64
from dataclasses import asdict
from copy import deepcopy
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tempfile
import uuid

from ax206_dashboard.panels import PanelSighting
from ax206_dashboard.mosaic import LANDSCAPE_ORIENTATIONS
from ax206_dashboard.plugins import Field
from ax206_dashboard.sensors import Reading, Sweep

WATCHED = ('engine.py', 'live.py', 'sensors.py', 'render.py', 'dashboard_art.py',
           'present.py', 'plate.py', 'ax206.py', 'driver.py', 'packets.py', 'plugins.py', 'hardware.py',
           'interface_traffic.py', 'weather.py', 'mosaic.py')


class EngineClient:
    def __init__(self, panel_provider, *, watch=True, fake=False):
        self.panel_provider = panel_provider
        self.watch = watch
        self.fake = fake
        self.targets = {}
        self._mosaic = None
        self.mosaic_update = None
        self.events = queue.SimpleQueue()
        self._pending = {}
        self._lock = threading.Lock()
        self._sensor_lock = threading.Lock()
        self._serial = 0
        self._closed = False
        self._fields = []
        self._weather = None
        self.telemetry = None
        self.sensor_reader = None
        self._hardware_sent = None
        self._panels = {}
        self._stderr = None
        self._signature = self._sources()
        self._changed_at = None
        self._retry_at = 0
        self.process = None
        self.sampler = self
        self._spawn()

    def _sources(self):
        folder = Path(__file__).parent
        signature = []
        for name in WATCHED:
            try:
                signature.append((folder / name).stat().st_mtime_ns)
            except OSError:
                signature.append(None)
        return tuple(signature)

    def _spawn(self):
        # A unique, unwritten cache prefix also avoids reading stale timestamp
        # bytecode after two same-size source saves within the same second.
        cache = str(Path(tempfile.gettempdir()) / ('ax206-engine-' + uuid.uuid4().hex))
        args = [sys.executable, '-B', '-X', 'pycache_prefix=' + cache,
                '-u', '-m', 'ax206_dashboard.engine']
        if self.fake:
            args.append('--fake')
        Path('logs').mkdir(exist_ok=True)
        if self._stderr:
            self._stderr.close()
        self._stderr = open('logs/ax206-engine.log', 'a', encoding='utf-8')
        self.process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=self._stderr, text=True, encoding='utf-8',
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self._retry_at = time.monotonic() + 1
        threading.Thread(target=self._receive, args=(self.process,), daemon=True).start()
        self._write({'op': 'fields', 'fields': self._fields})
        if self._weather is not None:
            self._write({'op': 'weather', 'config': self._weather})
        self._write({'op': 'subscribe'})
        for name, widgets in list(self.targets.items()):
            try:
                panel = self._panel(name)
            except StopIteration:
                self.targets.pop(name)
                continue
            self._panels[name] = panel
            self._write({'op': 'start', 'panel': panel, 'widgets': widgets})
        if self._mosaic is not None:
            update = self.mosaic_update or {}
            self._write({**self._mosaic, 'retrying': update.get('pending', ())})

    def _panel(self, name):
        return asdict(next(panel for panel in self.panel_provider() if panel.name == name))

    def _receive(self, process):
        try:
            for line in process.stdout:
                message = json.loads(line)
                if message.get('event'):
                    self.events.put((process, message))
                elif message.get('id') is not None:
                    with self._lock:
                        pending = self._pending.get(message['id'])
                    if pending:
                        pending[1].put(message)
        except (OSError, ValueError):
            # A malformed/partial message is also a failed engine generation.
            # Keep the editor and desired layouts, then let tick replace it.
            if process.poll() is None:
                process.terminate()
        finally:
            process.stdout.close()
            with self._lock:
                for owner, pending in list(self._pending.values()):
                    if owner is process:
                        pending.put({'error': 'Engine disconnected; restarting.'})

    def _write(self, message):
        with self._lock:
            if self._closed or self.process.poll() is not None:
                raise RuntimeError('Engine is restarting. Try again shortly.')
            self.process.stdin.write(json.dumps(message, ensure_ascii=True) + '\n')
            self.process.stdin.flush()

    def request(self, op, **fields):
        reply = queue.Queue()
        with self._lock:
            self._serial += 1
            ident = self._serial
            self._pending[ident] = (self.process, reply)
        try:
            self._write({'id': ident, 'op': op, **fields})
            response = reply.get(timeout=60)
            if response.get('error'):
                raise RuntimeError(response['error'])
            return response.get('result')
        finally:
            with self._lock:
                self._pending.pop(ident, None)

    def start(self, name, widgets):
        self._panel(name)
        self.targets[name] = json.loads(json.dumps(widgets))
        self._panels[name] = self._panel(name)
        if self.process.poll() is None:
            self._write({'op': 'start', 'panel': self._panels[name], 'widgets': self.targets[name]})
        if self._mosaic is not None:
            panel = self._mosaic['panels'].get(name)
            if panel and panel['orientation'] in LANDSCAPE_ORIENTATIONS and name not in self._mosaic['excluded']:
                self._mosaic['excluded'].append(name)
            update = self.mosaic_update
            if update:
                self.mosaic_update = {
                    **update,
                    'active': [target for target in update['active'] if target != name],
                    'pending': [target for target in update.get('pending', ()) if target != name],
                    'results': {target: error for target, error in update['results'].items() if target != name},
                }

    def stop(self):
        self.targets.clear()
        self._mosaic = self.mosaic_update = None
        if not self._closed and self.process.poll() is None:
            self._write({'op': 'stop'})

    def restart(self):
        self._terminate()
        self._spawn()

    def enable_hardware(self):
        from ax206_dashboard.sensor_setup import ElevatedReader
        with self._sensor_lock:
            with self._lock:
                if self._closed:
                    raise RuntimeError('Studio closed before sensor setup completed.')
            if self.sensor_reader is not None and self.sensor_reader.latest() is not None:
                return
            if self.sensor_reader is not None:
                self.sensor_reader.close()
            reader = ElevatedReader()
            reader.start()
            with self._lock:
                closed = self._closed
                if not closed:
                    self.sensor_reader = reader
            if closed:
                reader.close()
                raise RuntimeError('Studio closed before sensor setup completed.')

    def _terminate(self):
        if self.process and self.process.poll() is None:
            try:
                with self._lock:
                    self.process.stdin.write(json.dumps({'op': 'quit'}) + '\n')
                    self.process.stdin.flush()
                self.process.wait(timeout=6)
            except (OSError, subprocess.TimeoutExpired):
                self.process.kill()
                self.process.wait(timeout=1)
        if self.process and self.process.stdin:
            self.process.stdin.close()

    def close(self):
        with self._lock:
            self._closed = True
            reader = self.sensor_reader
            self.sensor_reader = None
        self.targets.clear()
        self._mosaic = self.mosaic_update = None
        self._terminate()
        if reader is not None:
            reader.close()
        if self._stderr:
            self._stderr.close()

    def configure_weather(self, config):
        if config != self._weather:
            from copy import deepcopy
            self._weather = deepcopy(config)
            if not self._closed and self.process.poll() is None:
                self._write({'op': 'weather', 'config': self._weather})

    def tick(self, fields):
        if self._closed:
            return []
        now = time.monotonic()
        if self.watch:
            signature = self._sources()
            if signature != self._signature:
                self._signature = signature
                self._changed_at = now
            if self._changed_at is not None and now - self._changed_at >= .5:
                self._changed_at = None
                self.restart()
        if self.process.poll() is not None and now >= self._retry_at:
            self.restart()
        reader = self.sensor_reader
        if reader is not None and self.process.poll() is None:
            rows = reader.latest()
            stamp = (self.process, reader.sequence)
            if rows is not None and stamp != self._hardware_sent:
                self._write({'op': 'hardware_rows', 'rows': rows})
                self._hardware_sent = stamp
        for name in list(self.targets):
            try:
                panel = self._panel(name)
            except StopIteration:
                self.targets.pop(name)
                if self.process.poll() is None:
                    self._write({'op': 'stop', 'name': name})
                continue
            if panel != self._panels.get(name) and self.process.poll() is None:
                self._panels[name] = panel
                self._write({'op': 'start', 'panel': panel, 'widgets': self.targets[name]})
        packed = [asdict(item) for item in fields]
        if packed != self._fields:
            self._fields = packed
            if self.process.poll() is None:
                self._write({'op': 'fields', 'fields': packed})
        updates = []
        while not self.events.empty():
            process, event = self.events.get()
            if process is not self.process:
                continue
            if event.get('event') == 'telemetry':
                self.telemetry = self._sweep(event['sweep'])
                continue
            if event.get('event') == 'mosaic':
                self._accept_mosaic(event)
                continue
            if event['name'] not in self.targets:
                continue
            # Keep desired layouts even after a frame error. The engine stops
            # that stream, but a later code restart must be able to restore it.
            readings = {key: Reading(**value) for key, value in event['readings'].items()}
            updates.append((event['name'], event['error'], readings, event['values']))
        return updates

    def scan(self):
        return [PanelSighting(**row) for row in self.request('scan')]

    def paint(self, key, *rgb):
        self.request('paint', key=key, rgb=rgb)

    def show(self, key, pixels):
        self.request('show', key=key, pixels=base64.b64encode(pixels).decode('ascii'))

    def start_mosaic(self, arrangement, widgets, panels, revision, excluded=()):
        command = {'op': 'mosaic', 'arrangement': arrangement.record(''), 'widgets': deepcopy(widgets),
                   'panels': deepcopy(panels), 'revision': revision, 'excluded': sorted(excluded)}
        if self.process.poll() is None:
            self._write(command)
        # A later engine restart must not revive replaced Designer streams.
        for name in arrangement.displays:
            if name not in excluded and name in panels and panels[name]['orientation'] in LANDSCAPE_ORIENTATIONS:
                self.targets.pop(name, None)
        self._mosaic = command
        self.mosaic_update = None

    def mosaic_session(self):
        mosaic = self._mosaic
        if mosaic is None:
            return None
        if not any(name not in mosaic['excluded'] and panel['orientation'] in LANDSCAPE_ORIENTATIONS
                   for name, panel in mosaic['panels'].items()):
            return None
        return {'widgets': mosaic['widgets'], 'excluded': mosaic['excluded']}

    def retry_mosaic(self, name, panel, revision):
        mosaic, update = self._mosaic, self.mosaic_update
        if mosaic is None or update is None or not update['results'].get(name):
            raise ValueError('This Mosaic slice is no longer available to retry.')
        if name in self.targets:
            raise ValueError('This panel has a Designer stream. Push Mosaic to take it back.')
        if panel['orientation'] not in LANDSCAPE_ORIENTATIONS:
            raise ValueError('Retry requires a landscape orientation.')
        if self.process.poll() is None:
            self._write({'op': 'retry_mosaic', 'name': name, 'panel': panel, 'revision': revision})
        mosaic['revision'] = revision
        mosaic['panels'][name] = deepcopy(panel)
        results = {target: value for target, value in update['results'].items() if target != name}
        self.mosaic_update = {**update, 'revision': revision, 'results': results,
                              'pending': sorted({*update.get('pending', ()), name})}
        return self.mosaic_update

    def _accept_mosaic(self, event):
        mosaic = self._mosaic
        if mosaic is None or mosaic['revision'] != event['revision']:
            return
        # A locally requested Designer handoff can precede older events in the pipe.
        retrying = set(self.mosaic_update.get('pending', ())) if self.mosaic_update else set()
        requested = set(mosaic['excluded']) - set(event['excluded']) - retrying
        active = set(event['active']) - requested - self.targets.keys()
        pending = set(event.get('pending', ())) - self.targets.keys()
        previous = self.mosaic_update['results'] if self.mosaic_update else {}
        results = {name: error for name, error in previous.items() if error is not None and name not in self.targets}
        results.update({name: error for name, error in event['results'].items()
                        if name not in requested and name not in self.targets})
        mosaic['excluded'] = sorted(requested | set(event['excluded']))
        self.mosaic_update = {**event, 'active': sorted(active), 'pending': sorted(pending), 'results': results}

    def present(self, panel, *, text):
        self.request('present', panel=asdict(panel), text=text)

    def read(self, hardware=False):
        result = self.request('sample', hardware=hardware)
        return self._sweep(result)

    @staticmethod
    def _sweep(result):
        result['readings'] = {key: Reading(**value) for key, value in result['readings'].items()}
        result['fields'] = tuple(Field(**field) for field in result.get('fields', ()))
        return Sweep(**result)
