"""Supervise the engine and project its assignment state into Studio."""

from __future__ import annotations

import base64
from contextlib import suppress
from dataclasses import asdict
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
           'interface_traffic.py', 'weather.py', 'mosaic.py', 'local_agent.py', 'compatibility.py', 'assignments.py',
           'windows_output.py')


class EngineCommandError(RuntimeError):
    """A command rejected by a running engine."""


class EngineClient:
    owns_assignments = True

    def __init__(self, panel_provider, *, watch=True, fake=False, library_folder=None, restore=True):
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
        self._catalog = {}
        self._target_revisions = {}
        self._revision = self._generation = -1
        self._temporary_library = tempfile.TemporaryDirectory(prefix='ax206-assignments-') if library_folder is None else None
        self._library = Path(library_folder if library_folder is not None else self._temporary_library.name).expanduser().resolve()
        self._restore = restore
        self._attached = False
        self._resume_after_command = False
        self.assignment_error = None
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

    def _spawn(self, *, paused=False):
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
        if paused:
            self.request('agent_disconnect')
        catalog = self._panel_catalog()
        try:
            view = self.request('attach_assignments', folder=str(self._library),
                                restore=self._attached or self._restore, panels=catalog)
        except EngineCommandError as exc:
            self.assignment_error = str(exc)
            view = self.request('assignment_state')
        else:
            self.assignment_error = None
            self._attached = True
        self._catalog = catalog
        self._resume_after_command = paused
        self._generation = -1
        self._apply_assignments(view)

    def _panel_catalog(self):
        return json.loads(json.dumps({panel.name: asdict(panel) for panel in self.panel_provider()}))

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
                        pending.put({'disconnected': True})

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
            try:
                response = reply.get(timeout=60)
            except queue.Empty as exc:
                raise RuntimeError(f'Engine did not acknowledge {op}.') from exc
            if response.get('disconnected'):
                raise RuntimeError('Engine disconnected; restarting.')
            if response.get('error'):
                raise EngineCommandError(response['error'])
            return response.get('result')
        finally:
            with self._lock:
                self._pending.pop(ident, None)

    def _apply_assignments(self, view):
        targets = {}
        for name, target in view['targets'].items():
            cached = self.targets.get(name)
            targets[name] = cached if cached == target['widgets'] else target['widgets']
        self.targets = targets
        self._target_revisions = {name: target['revision'] for name, target in view['targets'].items()}
        changed_agent = self._generation != view['generation']
        self._revision, self._generation = view['revision'], view['generation']
        self._mosaic = view['mosaic']
        self.mosaic_update = None
        mosaic = self._mosaic
        if (mosaic is not None and (mosaic['results'] or mosaic['pending'])
                and (not view['connected'] or not changed_agent or mosaic['pending'])):
            self.mosaic_update = {
                'revision': mosaic['revision'],
                'active': sorted(name for name, error in mosaic['results'].items()
                                 if error is None and name not in mosaic['excluded'] and view['connected']),
                'pending': mosaic['pending'], 'results': mosaic['results'], 'excluded': mosaic['excluded'],
            }

    def _assignment_command(self, op, **fields):
        if self.process.poll() is not None and not self._closed:
            self._terminate()
            self._spawn(paused=True)
        if self.assignment_error and op not in ('switch_assignment_library', 'agent_connect', 'agent_disconnect', 'restart_agent'):
            raise RuntimeError(self.assignment_error)
        self._apply_assignments(self.request(op, **fields))

    def start(self, name, widgets):
        self._assignment_command('start', panel=self._panel(name), widgets=widgets)

    def stop(self):
        if not self._closed:
            self._assignment_command('stop')

    def restart(self):
        self._terminate()
        self._spawn()
        if self.assignment_error:
            raise RuntimeError(self.assignment_error)

    def disconnect_agent(self):
        self._assignment_command('agent_disconnect')
        self._resume_after_command = False

    def connect_agent(self):
        self._assignment_command('agent_connect')
        self._resume_after_command = False
        self._hardware_sent = None

    def restart_agent(self):
        self._assignment_command('restart_agent')
        self._resume_after_command = False
        self._hardware_sent = None

    def switch_assignment_library(self, folder):
        if folder != self._library:
            self._assignment_command('switch_assignment_library', folder=str(folder))
            self._library = folder
            self.assignment_error = None
            self._attached = True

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
            with suppress(OSError):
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
        library = getattr(self, '_temporary_library', None)
        if library is not None:
            library.cleanup()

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
        if self._resume_after_command:
            self.connect_agent()
        catalog = self._panel_catalog()
        if catalog != self._catalog and self.process.poll() is None and self.assignment_error is None:
            self._assignment_command('sync_assignment_panels', panels=catalog)
            self._catalog = catalog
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
            if (event['name'] not in self.targets or event.get('generation') != self._generation
                    or event.get('revision') != self._target_revisions[event['name']]):
                continue
            readings = {key: Reading(**value) for key, value in event['readings'].items()}
            updates.append((event['name'], event['error'], readings, event['values']))
        return updates

    def scan(self):
        return [PanelSighting(**row) for row in self.request('scan')]

    def paint(self, key, *rgb):
        self.request('paint', key=key, rgb=rgb)

    def show(self, key, pixels):
        self.request('show', key=key, pixels=base64.b64encode(pixels).decode('ascii'))

    @property
    def mosaic_revision(self):
        return self._mosaic['revision'] if self._mosaic is not None else None

    def start_mosaic(self, arrangement, widgets, panels, revision, excluded=(), *, name=''):
        self._assignment_command('mosaic', arrangement=arrangement.record(name), widgets=widgets,
                                 panels=panels, excluded=sorted(excluded))

    def pushed_mosaic(self):
        if self._mosaic is None:
            return None
        return {'arrangement': self._mosaic['arrangement'],
                'active': {'widgets': self._mosaic['widgets'], 'excluded': self._mosaic['excluded']}}

    def mosaic_session(self):
        mosaic = self._mosaic
        if mosaic is None or not any(
            name not in mosaic['excluded'] and panel['orientation'] in LANDSCAPE_ORIENTATIONS
            for name, panel in mosaic['panels'].items()
        ):
            return None
        return self.pushed_mosaic()['active']

    def retry_mosaic(self, name, panel, revision):
        self._assignment_command('retry_mosaic', name=name, panel=panel)
        return self.mosaic_update

    def _accept_mosaic(self, event):
        if (self._mosaic is None or self.mosaic_revision != event['revision']
                or self._revision != event['assignment_revision'] or self._generation != event['generation']):
            return
        self._mosaic.update({key: event[key] for key in ('excluded', 'results', 'pending')})
        self.mosaic_update = event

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
