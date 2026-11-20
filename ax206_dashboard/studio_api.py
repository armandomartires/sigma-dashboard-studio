"""The service-side Studio view and serialized browser commands."""

from collections import OrderedDict, deque
from concurrent.futures import Future, TimeoutError
from dataclasses import asdict
from datetime import datetime, timezone
from io import BytesIO
from queue import Empty, Full, Queue
from threading import Lock
import time
from uuid import uuid4

from ax206_dashboard.canvas_library import CanvasLibrary, canvas_document
from ax206_dashboard.compatibility import SourceRef
from ax206_dashboard.live import refresh_widgets
from ax206_dashboard.present import dashboard_frame
from ax206_dashboard.render import frame_image, render_dashboard
from ax206_dashboard.sensors import source_value
from ax206_dashboard.session import clean_widgets
from ax206_dashboard.studio_library import StudioLibrary, design_id, revision
from ax206_dashboard.studio_mosaic import StudioMosaic


from ax206_dashboard.protocol_error import StudioError


def _now():
    return datetime.now(timezone.utc).isoformat()


class StudioAPI:
    def __init__(self, assignments, agent, panels, library, sampler, fields, *, plugins=None, state=None):
        self.assignments = assignments
        self.agent = agent
        self.panels = panels
        self.library = library
        self.authoring_library = StudioLibrary(library)
        self.sampler = sampler
        self.initial_fields = fields
        self.plugins = plugins
        self.mosaic = StudioMosaic(self, state)
        self.epoch = str(uuid4())
        self.attached = set()
        self.writes = {}
        self.commands = Queue(maxsize=16)
        self.accepted = OrderedDict()
        self.lock = Lock()
        self.events = deque(maxlen=32)
        self.sample_sequence = None
        self.sample_time = None
        self.sample_monotonic = None
        self.publish()

    @property
    def fields(self):
        return self.plugins.fields if self.plugins is not None else self.initial_fields

    def publish(self, *, attached=None, frames=(), mosaic=None):
        """Called by the service loop. Readers only see complete snapshots."""
        if attached is not None:
            self.attached = attached
        state = self.assignments.state
        mosaic_state = state['mosaic']
        mosaic_names = set()
        if mosaic_state is not None:
            mosaic_names = set(mosaic_state['panels']) & set(mosaic_state['arrangement']['slots'])
            mosaic_names -= set(mosaic_state['excluded']) - set(mosaic_state['results'])
        for name, error, *_ in frames:
            self.record_write(name, error)
        if mosaic is not None:
            for name, error in mosaic['writes'].items():
                self.record_write(name, error)
        rows = []
        for name, panel in self.panels.items():
            target = state['targets'].get(name)
            mode = 'dashboard' if target else 'mosaic' if name in mosaic_names else None
            rows.append({'display_ref': asdict(self.agent.display_ref(panel['key'])), 'name': name,
                         'attached': panel['key'] in self.attached, 'assignment': mode,
                         'backlight': panel['backlight'], 'orientation': panel['orientation'],
                         **self.writes.get(name, {'last_write': None, 'write_error': None})})
        snapshot = {'epoch': self.epoch, 'revision': state['revision'], 'agent': self.agent.status(), 'panels': rows,
                    'mosaic': self.mosaic.output(mosaic_state)}
        snapshot['agents'] = [self.agent.status(), *getattr(self.sampler, 'remote_agents', lambda: [])()]
        with self.lock:
            if self.sampler.sequence != self.sample_sequence:
                self.sample_sequence = self.sampler.sequence
                self.sample_time, self.sample_monotonic = _now(), time.monotonic()
            if not self.events or self.events[-1]['status'] != snapshot:
                cursor = self.events[-1]['id'] + 1 if self.events else 1
                self.events.append({'id': cursor, 'status': snapshot})

    def record_write(self, name, error):
        previous = self.writes.get(name, {}).get('last_write')
        self.writes[name] = {'last_write': _now() if error is None else previous,
                             'write_error': 'The driver could not deliver a frame.' if error else None}

    def status(self):
        with self.lock:
            event = self.events[-1]
        return {**event['status'], 'cursor': event['id']}

    def changes(self, epoch, after):
        with self.lock:
            oldest, latest = self.events[0], self.events[-1]
            reset = epoch != self.epoch or after < oldest['id'] - 1 or after > latest['id']
            updates = [latest] if reset else [event for event in self.events if event['id'] > after]
        return {'epoch': self.epoch, 'cursor': latest['id'], 'reset': reset, 'events': updates}

    def sources(self):
        with self.lock:
            observed, stamp = self.sample_time, self.sample_monotonic
        sweep = self.sampler.read()
        fresh = stamp is not None and time.monotonic() - stamp < 4
        rows = []
        for item in self.fields:
            reading = sweep.readings.get(item.field.id)
            state = ('stale' if not fresh else
                     'unavailable' if reading is None or reading.value in ('', '—') else 'fresh')
            rows.append({'source_ref': asdict(SourceRef(self.agent.agent_id, item.plugin_id, item.field.source)),
                         'label': item.display, 'unit': item.field.unit, 'state': state,
                         'field_id': item.field.id, 'kind': item.field.kind, 'picker': item.picker,
                         'accent': item.field.accent,
                         'value': source_value(reading, item) if state != 'unavailable' and reading else None})
        rows.extend(getattr(self.sampler, 'remote_sources', lambda: [])())
        return {'observed_at': observed, 'sources': rows,
                'catalog': list(self.plugins.catalog) if self.plugins is not None else []}

    def designs(self):
        library = CanvasLibrary(self.library)
        for entry in library.entries():
            try:
                document = library.read(entry)
            except (OSError, ValueError):
                continue
            yield design_id(entry, document), document

    def design(self, design_id):
        for key, document in self.designs():
            if key == design_id:
                return document
        raise StudioError(404, 'design_not_found', 'The saved design changed or is unavailable. Refresh the design list.')

    def panel(self, reference):
        if not isinstance(reference, dict) or type(reference.get('version')) is not int:
            raise StudioError(400, 'invalid_target', 'A versioned display reference is required.')
        for panel in self.panels.values():
            if reference == asdict(self.agent.display_ref(panel['key'])):
                return panel
        raise StudioError(404, 'display_not_found', 'The selected display is not saved on this agent.')

    def preview(self, design_id, key, agent_id=None, driver=None):
        panel = next((panel for panel in self.panels.values()
                      if (self.agent.display_ref(panel['key']).device_key == key and
                          self.agent.display_ref(panel['key']).agent_id == (agent_id or self.agent.agent_id) and
                          (driver is None or self.agent.display_ref(panel['key']).driver == driver))), None)
        if panel is None:
            raise StudioError(404, 'display_not_found', 'Select a saved display to preview.')
        return self.render(self.design(design_id)['widgets'], panel=panel)

    def render(self, widgets, panel=None, size=(480, 320)):
        refresh_widgets(widgets, self.fields, self.sampler)
        if panel is None:
            pixels = render_dashboard(widgets, *size)
        else:
            pixels = dashboard_frame(widgets, backlight=panel['backlight'], orientation=panel['orientation'])
        output = BytesIO()
        frame_image(pixels, *size).save(output, format='PNG')
        return output.getvalue()

    @staticmethod
    def canvas(value):
        try:
            return canvas_document(value)
        except ValueError as exc:
            raise StudioError(400, 'invalid_canvas', str(exc)) from exc

    def preview_draft(self, data):
        keys = set(data)
        if keys == {'compound'}:
            try:
                root, = clean_widgets([data['compound']])
                if root['kind'] != 'COMPOUND':
                    raise ValueError('Choose a compound to preview.')
            except ValueError as exc:
                raise StudioError(400, 'invalid_widget', str(exc)) from exc
            root.update(x=0, y=0, w=480, h=320,
                        style={'version': 1, 'elements': {'label': {'visible': False}}})
            width, height = root['compound']['size']
            scale = min(720 / max(width, height), 1)
            return self.render([root], size=(max(1, round(width * scale)), max(1, round(height * scale))))
        if keys not in ({'document'}, {'document', 'display_ref'}, {'document', 'arrangement'}):
            raise StudioError(400, 'invalid_preview', 'Provide a draft canvas and optional display or arrangement.')
        document = self.canvas(data['document'])
        if 'arrangement' in data:
            return self.render(document['widgets'], size=self.mosaic.arrangement(data['arrangement']).size)
        return self.render(document['widgets'], panel=self.panel(data['display_ref']) if 'display_ref' in data else None)

    def submit(self, action, key, data):
        fields = {'push': {'display_ref', 'design_id'}, 'push-draft': {'display_ref', 'document'},
                  'push-mosaic': {'arrangement', 'document'}, 'retry-slice': {'display_ref'}, 'stop': set()}
        expected = {'epoch', 'revision'} | fields[action]
        if (set(data) != expected or not isinstance(data['epoch'], str) or
                type(data['revision']) is not int or data['revision'] < 0 or
                action == 'push' and not isinstance(data['design_id'], str)):
            raise StudioError(400, 'invalid_request', 'Provide the current revision and the required command fields.')
        fingerprint = (action, revision(data))
        with self.lock:
            cached = self.accepted.get(key)
        if cached is not None:
            return self.replay(cached, fingerprint)
        document = self.design(data['design_id']) if action == 'push' else (
            self.canvas(data['document']) if 'document' in data else None)
        arrangement = self.mosaic.arrangement(data['arrangement']) if action == 'push-mosaic' else None
        if arrangement is not None and not arrangement.displays:
            raise StudioError(400, 'invalid_mosaic', 'Assign at least one display before pushing.')
        panel = self.panel(data['display_ref']) if 'display_ref' in data else None
        future = Future()
        try:
            self.commands.put_nowait((future, key, fingerprint, data, panel, document, arrangement))
        except Full as exc:
            raise StudioError(503, 'busy', 'The engine is busy. Retry this command.') from exc
        try:
            return future.result(timeout=4)
        except TimeoutError as exc:
            future.cancel()
            raise StudioError(503, 'busy', 'The engine has not confirmed the command. Retry with the same key.') from exc

    @staticmethod
    def replay(cached, fingerprint):
        original, result = cached
        if original != fingerprint:
            raise StudioError(409, 'idempotency_conflict', 'This command key already belongs to a different request.')
        return result

    def drain(self):
        """Apply commands on the assignment owner's thread before scheduling frames."""
        for _ in range(4):
            try:
                future, key, fingerprint, data, panel, document, arrangement = self.commands.get_nowait()
            except Empty:
                return
            if not future.set_running_or_notify_cancel():
                continue
            try:
                cached = self.accepted.get(key)
                if cached is not None:
                    result = self.replay(cached, fingerprint)
                else:
                    if data['epoch'] != self.epoch or data['revision'] != self.assignments.state['revision']:
                        raise StudioError(409, 'stale_revision', 'Output changed. Refresh the status before retrying.')
                    action = fingerprint[0]
                    if action == 'push-mosaic':
                        panels = {name: self.panels[name] for name in arrangement.displays}
                        self.assignments.start_mosaic(arrangement.record(document['name']), document['widgets'], panels)
                        for name in panels:
                            self.writes.pop(name, None)
                    elif action == 'retry-slice':
                        try:
                            self.assignments.retry_mosaic(panel['name'], panel)
                        except ValueError as exc:
                            raise StudioError(409, 'slice_not_retryable', str(exc)) from exc
                    elif panel is not None:
                        self.assignments.start(panel, document['widgets'])
                        self.writes.pop(panel['name'], None)
                    else:
                        self.assignments.stop()
                    self.publish()
                    result = {'epoch': self.epoch, 'revision': self.assignments.state['revision']}
                    with self.lock:
                        self.accepted[key] = (fingerprint, result)
                        if len(self.accepted) > 256:
                            self.accepted.popitem(last=False)
                future.set_result(result)
            except StudioError as exc:
                future.set_exception(exc)
            except (OSError, ValueError):
                future.set_exception(StudioError(503, 'assignment_failed', 'The engine could not save the assignment.'))
