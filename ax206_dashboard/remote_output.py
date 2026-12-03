"""Newest-only per-output delivery, revision fencing and driver acknowledgements."""

from base64 import b64encode
from copy import deepcopy
from threading import Condition
import time
from urllib.parse import quote, unquote
from uuid import uuid4

from ax206_dashboard.compatibility import DisplayRef
from ax206_dashboard.screen_overlay import (DRIVER as OVERLAY_DRIVER, MAX_OVERLAY_PNG, overlay_canvas_size,
                                           overlay_settings, valid_overlay_inventory, valid_overlay_raster)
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
        self.overlay_inventory = {}
        self.overlays = {}
        self.removed_overlays = frozenset()
        self.monitor_path = directory / 'overlay-monitors.json'
        try:
            candidates = read_json(self.monitor_path)
        except FileNotFoundError:
            candidates = []
        if not isinstance(candidates, list) or not all(isinstance(key, str) for key in candidates):
            raise ValueError('Invalid screen monitor catalog.')
        self.overlay_candidates = frozenset(candidates)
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

    def advertise(self, agent_id, outputs, monitors=None, *, overlay_version=1):
        self._validate(agent_id, outputs)
        advertised = {(row['driver'], row['device_key']) for row in outputs}
        if monitors is not None:
            if not isinstance(monitors, dict) or len(monitors) > 16 or any(
                    not valid_overlay_inventory(settings) for settings in monitors.values()):
                raise ValueError('Invalid screen monitor inventory.')
            screen_rows = [{'driver': OVERLAY_DRIVER, 'device_key': key, 'width': 480, 'height': 320,
                            'pixel_format': 'rgb565-be'} for key in monitors]
            physical = [row for row in outputs if row['driver'] != OVERLAY_DRIVER]
            outputs = [*physical, *screen_rows]
            self._validate(agent_id, outputs)
        with self.condition:
            known = {(row['driver'], row['device_key']): row for row in self.catalog.get(agent_id, ())}
            candidates = set(self.overlay_candidates)
            for row in outputs:
                identity = (row['driver'], row['device_key'])
                if identity in known and known[identity] != row:
                    raise ValueError('Output capabilities changed; use an explicitly rebound device key.')
                if monitors is not None and row['driver'] == OVERLAY_DRIVER and identity not in known:
                    candidates.add(output_key(DisplayRef(agent_id, *identity)))
                known[identity] = deepcopy(row)
            if len(known) > 16:
                raise ValueError('The retained output catalog is full for this agent.')
            catalog = {**self.catalog, agent_id: list(known.values())}
            if candidates != self.overlay_candidates:
                write_json(self.monitor_path, sorted(candidates))
                self.overlay_candidates = frozenset(candidates)
            if catalog != self.catalog:
                write_json(self.path, catalog)
            self.catalog = catalog
            self.connected = {key for key in self.connected if output_ref(key).agent_id != agent_id}
            policies = {key: self._overlay_policy(output_key(DisplayRef(agent_id, OVERLAY_DRIVER, key)))
                        for key in monitors} if monitors is not None else {}
            for row in outputs:
                identity = (row['driver'], row['device_key'])
                policy = policies.get(row['device_key']) if row['driver'] == OVERLAY_DRIVER else None
                if (policy['enabled'] if policy is not None else identity in advertised):
                    self.connected.add(output_key(DisplayRef(agent_id, *identity)))
            self.overlay_inventory.pop(agent_id, None)
            if monitors is not None:
                self.overlay_inventory[agent_id] = {key: {**values, 'controls_version': overlay_version}
                                                    for key, values in monitors.items()}
            self.condition.notify_all()
            if monitors is not None:
                return policies

    def _overlay_policy(self, key):
        if key in self.removed_overlays:
            return {'enabled': False}
        if key in self.overlays:
            return self.overlays[key].copy()
        return {'enabled': False} if key in self.overlay_candidates else None

    def monitor_snapshot(self):
        with self.condition:
            inventory = {output_key(DisplayRef(agent, OVERLAY_DRIVER, key)): settings.copy()
                         for agent, rows in self.overlay_inventory.items() for key, settings in rows.items()}
            return inventory, self.overlay_candidates

    def fence(self, agent_id):
        with self.condition:
            self.overlay_inventory.pop(agent_id, None)
            self.connected = {key for key in self.connected if output_ref(key).agent_id != agent_id}
            for key, frame in list(self.pending.items()):
                if output_ref(key).agent_id == agent_id:
                    frame['error'] = 'Agent session changed.'
                    del self.pending[key]
            self.condition.notify_all()

    def reconcile(self, intents, *, overlays=None, removed=()):
        with self.condition:
            self.intents = dict(intents)
            self.overlays = overlays or {}
            self.removed_overlays = frozenset(removed)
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

    def overlay_size(self, key):
        reference = output_ref(key)
        if reference is None or reference.driver != OVERLAY_DRIVER:
            return None
        with self.condition:
            monitor = self.overlay_inventory.get(reference.agent_id, {}).get(reference.device_key, {})
            return overlay_canvas_size(overlay_settings(monitor, self.overlays.get(key, {})))

    def submit(self, key, pixels, revision, cancelled, *, image_size=None):
        panel = self.panels().get(key)
        if panel is None or (image_size is None and len(pixels) != panel['width'] * panel['height'] * 2):
            raise ValueError('Frame dimensions do not match the negotiated output.')
        with self.condition:
            if key not in self.connected or self.intents.get(key) != revision or cancelled():
                raise OSError('Output is offline or its assignment changed.')
            if image_size is not None:
                reference = output_ref(key)
                monitor = self.overlay_inventory.get(reference.agent_id, {}).get(reference.device_key, {})
                if reference.driver != OVERLAY_DRIVER or monitor.get('controls_version', 0) < 5:
                    raise OSError('The overlay session changed before image delivery.')
                if not valid_overlay_raster(image_size) or not 1 <= len(pixels) <= MAX_OVERLAY_PNG:
                    raise ValueError('Invalid overlay image dimensions or payload size.')
            frame = {'frame_id': str(uuid4()), 'revision': revision, 'pixels': b64encode(pixels).decode(),
                     'written': False, 'error': None}
            if image_size is not None:
                frame['image_size'] = image_size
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
            return {'frame': {name: current[name] for name in ('frame_id', 'revision', 'pixels', 'image_size')
                              if name in current} if current else None}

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
