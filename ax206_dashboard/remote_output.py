"""Newest-only per-output delivery, revision fencing and driver acknowledgements."""

from base64 import b64encode
from copy import deepcopy
from threading import Condition
import time
from urllib.parse import quote, unquote
from uuid import uuid4

from ax206_dashboard.compatibility import DisplayRef
from ax206_dashboard.state_json import read_json, write_json
from ax206_dashboard.protocol_error import StudioError


def output_key(reference):
    return 'paired:' + ':'.join(quote(value, safe='') for value in
                               (reference.agent_id, reference.driver, reference.device_key))


def output_ref(key):
    if not key.startswith('paired:'):
        return None
    parts = key.split(':')
    if len(parts) != 4:
        raise ValueError('Invalid paired output key.')
    return DisplayRef(*(unquote(value) for value in parts[1:]))


class RemoteOutputs:
    def __init__(self, directory):
        self.path = directory / 'outputs.json'
        self.condition = Condition()
        self.intents = {}
        self.pending = {}
        self.connected = set()
        try:
            self.catalog = read_json(self.path)
        except FileNotFoundError:
            self.catalog = {}
        if not isinstance(self.catalog, dict) or len(self.catalog) > 256:
            raise ValueError('Invalid remote output catalog.')
        for agent_id, outputs in self.catalog.items():
            self._validate(agent_id, outputs)

    @staticmethod
    def _validate(agent_id, outputs):
        from ax206_dashboard.pairing import agent_identity

        try:
            agent_identity(agent_id)
        except StudioError as exc:
            raise ValueError('Invalid remote output owner.') from exc
        if not isinstance(outputs, list) or len(outputs) > 16:
            raise ValueError('At most 16 outputs per agent are supported.')
        keys = set()
        for row in outputs:
            if (not isinstance(row, dict) or set(row) != {'driver', 'device_key', 'width', 'height', 'pixel_format'} or
                    any(not isinstance(row.get(key), str) or not 1 <= len(row[key]) <= 128
                        for key in ('driver', 'device_key')) or
                    any(any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in row[key])
                        for key in ('driver', 'device_key')) or
                    type(row.get('width')) is not int or type(row.get('height')) is not int or
                    not 1 <= row['width'] <= 1024 or not 1 <= row['height'] <= 1024 or
                    row['width'] * row['height'] > 524288 or row.get('pixel_format') != 'rgb565-be'):
                raise ValueError('Invalid dimensions, pixel format or output identity.')
            key = (row['driver'], row['device_key'])
            if key in keys:
                raise ValueError('Duplicate output identity.')
            keys.add(key)

    def advertise(self, agent_id, outputs):
        self._validate(agent_id, outputs)
        with self.condition:
            known = {(row['driver'], row['device_key']): row for row in self.catalog.get(agent_id, ())}
            for row in outputs:
                identity = (row['driver'], row['device_key'])
                if identity in known and known[identity] != row:
                    raise ValueError('Output capabilities changed; use an explicitly rebound device key.')
                known[identity] = deepcopy(row)
            if len(known) > 16:
                raise ValueError('The retained output catalog is full for this agent.')
            catalog = {**self.catalog, agent_id: list(known.values())}
            if catalog != self.catalog:
                write_json(self.path, catalog)
            self.catalog = catalog
            self.connected = {key for key in self.connected if output_ref(key).agent_id != agent_id}
            self.connected.update(output_key(DisplayRef(agent_id, row['driver'], row['device_key'])) for row in outputs)
            self.condition.notify_all()

    def fence(self, agent_id):
        with self.condition:
            self.connected = {key for key in self.connected if output_ref(key).agent_id != agent_id}
            for key, frame in list(self.pending.items()):
                if output_ref(key).agent_id == agent_id:
                    frame['error'] = 'Agent session changed.'
                    del self.pending[key]
            self.condition.notify_all()

    def reconcile(self, intents):
        with self.condition:
            self.intents = dict(intents)
            for key, frame in list(self.pending.items()):
                if intents.get(key) != frame['revision']:
                    frame['error'] = 'Assignment was stopped or replaced.'
                    del self.pending[key]
            self.condition.notify_all()

    def panels(self):
        with self.condition:
            return {output_key(DisplayRef(agent_id, row['driver'], row['device_key'])):
                    {'name': f"{agent_id} / {row['driver']} / {row['device_key']}",
                     'key': output_key(DisplayRef(agent_id, row['driver'], row['device_key'])),
                     'backlight': 100, 'orientation': 0, **row}
                    for agent_id, outputs in self.catalog.items() for row in outputs}

    def submit(self, key, pixels, revision, cancelled):
        panel = self.panels().get(key)
        if panel is None or len(pixels) != panel['width'] * panel['height'] * 2:
            raise ValueError('Frame dimensions do not match the negotiated output.')
        with self.condition:
            if key not in self.connected or self.intents.get(key) != revision or cancelled():
                raise OSError('Output is offline or its assignment changed.')
            frame = {'frame_id': str(uuid4()), 'revision': revision, 'pixels': b64encode(pixels).decode(),
                     'written': False, 'error': None}
            previous = self.pending.get(key)
            if previous:
                previous['error'] = 'A newer frame replaced this frame.'
            self.pending[key] = frame
            deadline = time.monotonic() + 8
            try:
                while not frame['written'] and frame['error'] is None:
                    if cancelled() or self.intents.get(key) != revision or time.monotonic() >= deadline:
                        raise OSError('Remote frame delivery expired or was cancelled.')
                    self.condition.wait(.05)
                if frame['error']:
                    raise OSError(frame['error'])
            finally:
                if self.pending.get(key) is frame:
                    self.pending.pop(key)

    def _current(self, agent_id, body):
        key = self._key(agent_id, body)
        frame = self.pending.get(key)
        if (frame is None or key not in self.connected or self.intents.get(key) != frame['revision'] or
                frame['frame_id'] != body.get('frame_id') or frame['revision'] != body.get('revision')):
            raise StudioError(409, 'superseded_frame', 'This frame is no longer current.')
        return key, frame

    @staticmethod
    def _key(agent_id, body):
        if any(not isinstance(body.get(name), str) or not 1 <= len(body[name]) <= 128
               for name in ('driver', 'device_key')):
            raise StudioError(400, 'invalid_output', 'Provide a valid driver and device key.')
        return output_key(DisplayRef(agent_id, body['driver'], body['device_key']))

    def poll(self, agent_id, body):
        key = self._key(agent_id, body)
        with self.condition:
            frame = self.pending.get(key)
            current = frame if frame and not frame['written'] and not frame['error'] and self.intents.get(key) == frame['revision'] else None
            return {'frame': {name: current[name] for name in ('frame_id', 'revision', 'pixels')} if current else None}

    def claim(self, agent_id, body):
        with self.condition:
            self._current(agent_id, body)
            return {'claimed': True}

    def acknowledge(self, agent_id, body):
        with self.condition:
            _, frame = self._current(agent_id, body)
            if type(body.get('written')) is not bool:
                raise StudioError(400, 'invalid_result', 'Specify the driver delivery result.')
            frame['written'] = body['written']
            frame['error'] = None if body['written'] else 'The remote driver could not deliver the frame.'
            self.condition.notify_all()
            return {'acknowledged': True}
