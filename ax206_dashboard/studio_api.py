"""The service-side Studio view and serialized browser commands."""

from collections import OrderedDict, deque
from concurrent.futures import Future, TimeoutError
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from io import BytesIO
from queue import Empty, Full, Queue
from threading import Lock
import time
from uuid import UUID, uuid4

from ax206_dashboard.assignments import valid_display_settings
from ax206_dashboard.canvas_library import CanvasLibrary, canvas_document
from ax206_dashboard.compatibility import SourceRef
from ax206_dashboard.compound import leaf_paths
from ax206_dashboard.live import refresh_widgets
from ax206_dashboard.mosaic import LANDSCAPE_ORIENTATIONS, MosaicArrangement, mosaic_tile_frame
from ax206_dashboard.present import PHYSICAL_HEIGHT, PHYSICAL_WIDTH, dashboard_frame
from ax206_dashboard.remote_output import output_ref
from ax206_dashboard.render import frame_image, layout_image, layout_png, render_dashboard
from ax206_dashboard.screen_overlay import (DRIVER as OVERLAY_DRIVER, overlay_canvas_size, overlay_settings,
                                           valid_overlay_settings)
from ax206_dashboard.sensors import diagnostic_points, source_value
from ax206_dashboard.session import clean_widgets
from ax206_dashboard.studio_library import StudioLibrary, design_id, revision
from ax206_dashboard.studio_mosaic import StudioMosaic


from ax206_dashboard.protocol_error import StudioError


FPS_WINDOW = 5


def _now():
    return datetime.now(timezone.utc).isoformat()


def source_reference(agent_id, plugin_id, source_id):
    try:
        valid = str(UUID(agent_id)) == agent_id and 0 < len(plugin_id) <= 64 and 0 < len(source_id) <= 256
    except ValueError:
        valid = False
    if not valid:
        raise StudioError(400, 'invalid_source', 'Select a source with a valid host, plugin and source ID.')
    return SourceRef(agent_id, plugin_id, source_id)


def source_widgets(widgets, reference, local_agent):
    results = []
    for path in leaf_paths(widgets):
        widget = path[-1]
        bindings = []
        for binding, key in (('primary', 'source'), ('secondary', 'secondary_source')):
            qualified = widget.get(f'{key}_ref')
            if qualified is not None:
                matches = qualified == reference
            else:
                plugin = widget.get('plugin')
                if plugin == 'basic' and widget.get(key) == 'HOST NAME':
                    plugin = 'system-monitor'
                matches = (reference['agent_id'] == local_agent and widget.get(key) == reference['source_id']
                           and (plugin == reference['plugin_id'] or len(path) == 1 and not plugin))
            if matches:
                bindings.append(binding)
        if bindings:
            results.append({'path': [node['label'] or node['id'] for node in path],
                            'kind': widget['kind'], 'bindings': bindings})
    return results


class StudioAPI:
    def __init__(self, assignments, agent, panels, library, sampler, fields, *, plugins=None, state=None,
                 remote_outputs=None):
        self.assignments = assignments
        self.agent = agent
        self.panels = panels
        self.library = library
        self.authoring_library = StudioLibrary(library)
        self.sampler = sampler
        self.initial_fields = fields
        self.plugins = plugins
        self.remote_outputs = remote_outputs
        self.mosaic = StudioMosaic(self, state)
        self.epoch = str(uuid4())
        self.attached = set()
        self.firmware = {}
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

    def update_inventory(self, displays):
        self.attached = {item.sighting.key for item in displays}
        self.firmware = {item.sighting.key: item.sighting.firmware for item in displays if item.sighting.firmware}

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
        agents = [self.agent.status(), *getattr(self.sampler, 'remote_agents', lambda: [])()]
        active = {agent['agent_id'] for agent in agents if agent.get('connected')}
        monitors, candidates = self.remote_outputs.monitor_snapshot() if self.remote_outputs else ({}, ())
        overlays = state.get('screen_overlays', {})
        available_monitors = []
        visible = set()
        cutoff = time.monotonic() - FPS_WINDOW
        for name, saved_panel in self.panels.items():
            panel = self.assignments.output_panel(self.assignments.present_panel(saved_panel))
            key = panel['key']
            if key in candidates and key not in overlays:
                continue
            visible.add(key)
            target = state['targets'].get(name)
            mode = 'dashboard' if target else 'mosaic' if name in mosaic_names else None
            reference = self.agent.display_ref(panel['key'])
            local_ax206 = reference.driver == 'ax206' and reference.agent_id == self.agent.agent_id
            attached = panel['key'] in self.attached
            write = self.writes.get(name, {})
            dimensions = (panel.get('width'), panel.get('height'))
            if reference.driver == 'ax206':
                dimensions = (PHYSICAL_WIDTH, PHYSICAL_HEIGHT)
                if panel['orientation'] in (90, 270):
                    dimensions = dimensions[::-1]
            rows.append({'display_ref': asdict(reference), 'name': name,
                         'attached': attached, 'assignment': mode, 'settings_editable': local_ax206,
                         'mosaic_eligible': attached and reference.driver == 'ax206'
                         and panel['orientation'] in LANDSCAPE_ORIENTATIONS,
                         'identify_available': bool(local_ax206 and attached and write.get('last_write')
                                                    and not write.get('write_error')),
                         'identification': self.assignments.identification(name),
                         'firmware': self.firmware.get(panel['key']),
                         'fps': round(sum(stamp > cutoff for stamp in write.get('frames', ())) / FPS_WINDOW, 1)
                         if attached and mode and write.get('write_error') is None
                         and self.assignments.overlay_enabled(panel['key']) else None,
                         'assignment_revision': target['revision'] if target else mosaic_state['revision'] if mode else None,
                         'width': dimensions[0], 'height': dimensions[1],
                         'backlight': panel['backlight'], 'orientation': panel['orientation'],
                         'last_write': write.get('last_write'), 'write_error': write.get('write_error')})
            if reference.driver == OVERLAY_DRIVER and (key in monitors or key in overlays):
                overlay = overlay_settings(monitors.get(key, {}), overlays.get(key, {}))
                overlay['available'] = key in monitors and reference.agent_id in active
                rows[-1]['overlay'] = overlay
                if size := overlay_canvas_size(overlay):
                    overlay['canvas_size'] = size
                    rows[-1].update(width=size[0], height=size[1])
        for key in monitors.keys() - visible:
            reference = output_ref(key)
            if reference.agent_id in active:
                available_monitors.append(asdict(reference))
        available_monitors.sort(key=lambda ref: (ref['agent_id'], ref['device_key']))
        snapshot = {'epoch': self.epoch, 'revision': state['revision'], 'agent': self.agent.status(), 'panels': rows,
                    'mosaic': self.mosaic.output(mosaic_state), 'overlay_monitors': available_monitors}
        if self.assignments.display_power is not None:
            snapshot['display_power'] = self.assignments.display_power.status()
        snapshot['agents'] = agents
        with self.lock:
            if self.sampler.sequence != self.sample_sequence:
                self.sample_sequence = self.sampler.sequence
                self.sample_time, self.sample_monotonic = _now(), time.monotonic()
            if not self.events or self.events[-1]['status'] != snapshot:
                cursor = self.events[-1]['id'] + 1 if self.events else 1
                self.events.append({'id': cursor, 'status': snapshot})

    def record_write(self, name, error):
        previous = self.writes.get(name, {})
        transfer = previous.get('transfer')
        last_write = previous.get('last_write')
        frames = previous.get('frames')
        if frames is None:
            frames = deque(maxlen=256)
        if error is None:
            panel = self.panels.get(name)
            current = None
            local_transfer = None
            if panel and self.agent.display_ref(panel['key']).agent_id == self.agent.agent_id:
                local_transfer = getattr(self.agent, 'last_display_transfer', None)
                if local_transfer is not None:
                    current = local_transfer(panel['key'])
            if local_transfer is None or (current is not None and current != transfer):
                last_write = _now()
                frames.append(time.monotonic())
            transfer = current
        self.writes[name] = {'last_write': last_write, 'transfer': transfer, 'frames': frames,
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

    def sources(self, diagnostics=None):
        with self.lock:
            observed, stamp = self.sample_time, self.sample_monotonic
        sweep = self.sampler.read()
        fresh = stamp is not None and time.monotonic() - stamp < 4
        rows = []
        detail = None
        for item in self.fields:
            reading = sweep.readings.get(item.field.id)
            state = ('stale' if not fresh else
                     'unavailable' if reading is None or reading.value in ('', '—') else 'fresh')
            reference = SourceRef(self.agent.agent_id, item.plugin_id, item.field.source)
            rows.append({'source_ref': asdict(reference),
                         'label': item.display, 'unit': item.field.unit, 'state': state,
                         'field_id': item.field.id, 'kind': item.field.kind, 'picker': item.picker,
                         'accent': item.field.accent, 'group': item.field.group,
                         'value': source_value(reading, item) if state != 'unavailable' and reading else None})
            if reference == diagnostics:
                times = reading.sample_times if reading else ()
                points = []
                if times and state == 'fresh':
                    # The weather feed timestamps its latest fetch and retains older values for widget history.
                    points = diagnostic_points(zip(times, reading.history[-len(times):]), time.monotonic())
                detail = {'hardware': reading.hardware if reading else None,
                          'path': reading.path if reading else item.field.path,
                          'provider': reading.provider if reading else None, 'points': points}
        rows.extend(getattr(self.sampler, 'remote_sources', lambda: [])())
        result = {'observed_at': observed, 'sources': rows,
                  'catalog': list(self.plugins.catalog) if self.plugins is not None else []}
        if diagnostics is not None:
            if diagnostics.agent_id != self.agent.agent_id:
                detail = getattr(self.sampler, 'remote_diagnostics', lambda _: None)(diagnostics)
            result['diagnostics'] = {**detail, 'source_ref': asdict(diagnostics)} if detail is not None else None
        return result

    def designs(self):
        library = CanvasLibrary(self.library)
        for entry in library.entries():
            try:
                document = library.read(entry)
            except (OSError, ValueError):
                continue
            yield design_id(entry, document), document

    def source_usage(self, agent_id, plugin_id, source_id):
        reference = asdict(source_reference(agent_id, plugin_id, source_id))
        dashboards = []

        def add(kind, name, widgets, outputs=()):
            uses = source_widgets(widgets, reference, self.agent.agent_id)
            if uses:
                dashboards.append({'kind': kind, 'name': name, 'outputs': list(outputs), 'widgets': uses})

        state = self.assignments.state
        for name, target in sorted(state['targets'].items()):
            add('pushed', target.get('canvas_name'), target['widgets'], [name])
        if mosaic := state['mosaic']:
            outputs = [name for name in mosaic['arrangement']['slots']
                       if name in mosaic['panels'] and (name not in mosaic['excluded'] or name in mosaic['results'])]
            if outputs:
                add('mosaic', mosaic['arrangement']['name'], mosaic['widgets'], outputs)
        library = CanvasLibrary(self.library)
        for entry in library.entries():
            try:
                document = library.read(entry)
            except (OSError, ValueError):
                continue
            add('saved', document['name'], document['widgets'])
        return {'dashboards': dashboards}

    def design(self, design_id):
        for key, document in self.designs():
            if key == design_id:
                return document
        raise StudioError(404, 'design_not_found', 'The saved design changed or is unavailable. Refresh the design list.')

    def panel(self, reference):
        if not isinstance(reference, dict) or type(reference.get('version')) is not int:
            raise StudioError(400, 'invalid_target', 'A versioned display reference is required.')
        _, candidates = self.remote_outputs.monitor_snapshot() if self.remote_outputs else ({}, ())
        overlays = self.assignments.state.get('screen_overlays', {})
        for panel in self.panels.copy().values():
            if panel['key'] in candidates and panel['key'] not in overlays:
                continue
            if reference == asdict(self.agent.display_ref(panel['key'])):
                return self.assignments.present_panel(panel)
        raise StudioError(404, 'display_not_found', 'The selected display is not saved on this agent.')

    def preview(self, design_id, key, agent_id=None, driver=None):
        panel = next((panel for panel in self.panels.copy().values()
                      if (self.agent.display_ref(panel['key']).device_key == key and
                          self.agent.display_ref(panel['key']).agent_id == (agent_id or self.agent.agent_id) and
                          (driver is None or self.agent.display_ref(panel['key']).driver == driver))), None)
        if panel is None:
            raise StudioError(404, 'display_not_found', 'Select a saved display to preview.')
        document = self.design(design_id)
        return self.render(document['widgets'], panel=self.assignments.present_panel(panel), canvas_size=document['size'])

    def display_preview(self, key, agent_id, driver):
        row = next((row for row in self.status()['panels'] if row['attached'] and row['assignment']
                    and row['display_ref']['device_key'] == key and row['display_ref']['agent_id'] == agent_id
                    and row['display_ref']['driver'] == driver), None)
        state = self.assignments.state
        if row is not None:
            name = row['name']
            target = state['targets'].get(name)
            mosaic = state['mosaic']
            if row['assignment'] == 'dashboard' and target and target['revision'] == row['assignment_revision']:
                panel = target['panel']
                widgets = deepcopy(target['widgets'])
                refresh_widgets(widgets, self.fields, self.sampler)
                canvas_size = target.get('canvas_size', (480, 320))
                if size := row.get('overlay', {}).get('canvas_size'):
                    image = layout_image(widgets, canvas_size, size)
                else:
                    pixels = self.presented_frame(
                        panel, lambda effective: dashboard_frame(widgets, backlight=effective['backlight'],
                                                                  orientation=effective['orientation'], canvas_size=canvas_size))
                    image = frame_image(pixels, PHYSICAL_WIDTH, PHYSICAL_HEIGHT)
                    if panel['orientation'] in (90, 270):
                        image = image.rotate(panel['orientation'], expand=True)
            elif (row['assignment'] == 'mosaic' and mosaic and mosaic['revision'] == row['assignment_revision']
                  and name in mosaic['panels'] and mosaic['panels'][name]['orientation'] in LANDSCAPE_ORIENTATIONS):
                arrangement = MosaicArrangement.from_record(mosaic['arrangement'])
                widgets = deepcopy(mosaic['widgets'])
                refresh_widgets(widgets, self.fields, self.sampler)
                pixels = render_dashboard(widgets, *arrangement.size)
                tile = self.presented_frame(
                    mosaic['panels'][name], lambda effective: mosaic_tile_frame(
                        arrangement, arrangement.slots.index(name), memoryview(pixels), effective))
                image = frame_image(tile, PHYSICAL_WIDTH, PHYSICAL_HEIGHT)
            else:
                row = None
        if row is None:
            raise StudioError(404, 'display_preview_unavailable', 'This display has no available assignment preview.')
        image.thumbnail((240, 180))
        output = BytesIO()
        image.save(output, format='PNG')
        return output.getvalue()

    def presented_frame(self, panel, render):
        panel = self.assignments.output_panel(panel)
        pixels = self.assignments.power_frame(panel).frame(panel, render)
        if pixels is None:
            last_frame = getattr(self.agent, 'last_display_frame', None)
            pixels = last_frame(panel['key']) if last_frame is not None else None
        return pixels if pixels is not None else render(panel)

    def render(self, widgets, panel=None, size=None, canvas_size=(480, 320)):
        refresh_widgets(widgets, self.fields, self.sampler)
        if panel is None:
            if size is None and tuple(canvas_size) != (480, 320):
                return layout_png(widgets, canvas_size, canvas_size)[0]
            size = size or (480, 320)
            pixels = render_dashboard(widgets, *size)
        else:
            target_size = self.remote_outputs.overlay_size(panel['key']) if self.remote_outputs else None
            if target_size is not None:
                return layout_png(widgets, canvas_size, target_size)[0]
            size = (480, 320)
            panel = self.assignments.output_panel(panel)
            pixels = dashboard_frame(widgets, backlight=panel['backlight'], orientation=panel['orientation'], canvas_size=canvas_size)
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
            if document['size'] != [480, 320]:
                raise StudioError(400, 'invalid_canvas', 'Choose a 480 × 320 canvas for Mosaic.')
            return self.render(document['widgets'], size=self.mosaic.arrangement(data['arrangement']).size)
        return self.render(document['widgets'], panel=self.panel(data['display_ref']) if 'display_ref' in data else None,
                           canvas_size=document['size'])

    def submit(self, action, key, data):
        fields = {'push': {'display_ref', 'design_id'}, 'push-draft': {'display_ref', 'document'},
                  'push-mosaic': {'arrangement', 'document'}, 'retry-slice': {'display_ref'},
                  'configure-display': {'display_ref', 'changes'},
                  'identify-display': {'display_ref'},
                  'remove-display': {'display_ref'}, 'stop': set(), 'add-screen-overlay': {'display_ref'},
                  'configure-screen-overlay': {'display_ref', 'changes'}, 'reconnect-display': {'display_ref'}}
        expected = {'epoch', 'revision'} | fields[action]
        if (set(data) != expected or not isinstance(data['epoch'], str) or
                type(data['revision']) is not int or data['revision'] < 0 or
                action == 'push' and not isinstance(data['design_id'], str)):
            raise StudioError(400, 'invalid_request', 'Provide the current revision and the required command fields.')
        if action == 'configure-display' and not valid_display_settings(data['changes']):
            raise StudioError(400, 'invalid_display_settings', 'Choose backlight from 0 to 100 and a supported orientation.')
        if action == 'configure-screen-overlay' and not valid_overlay_settings(data['changes']):
            raise StudioError(400, 'invalid_overlay_settings', 'Choose valid overlay visibility, position, size, transparency or drawer settings.')
        fingerprint = (action, revision(data))
        with self.lock:
            cached = self.accepted.get(key)
        if cached is not None:
            return self.replay(cached, fingerprint)
        document = self.design(data['design_id']) if action == 'push' else (
            self.canvas(data['document']) if 'document' in data else None)
        arrangement = self.mosaic.arrangement(data['arrangement']) if action == 'push-mosaic' else None
        if arrangement is not None and document['size'] != [480, 320]:
            raise StudioError(400, 'invalid_canvas', 'Choose a 480 × 320 canvas for Mosaic.')
        if arrangement is not None and not arrangement.displays:
            raise StudioError(400, 'invalid_mosaic', 'Assign at least one display before pushing.')
        panel = self.panel(data['display_ref']) if 'display_ref' in data and action != 'add-screen-overlay' else None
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
                        panels = {name: self.assignments.present_panel(self.panels[name]) for name in arrangement.displays}
                        self.assignments.start_mosaic(arrangement.record(document['name']), document['widgets'], panels)
                        for name in panels:
                            self.writes.pop(name, None)
                    elif action == 'retry-slice':
                        try:
                            self.assignments.retry_mosaic(panel['name'], panel)
                        except ValueError as exc:
                            raise StudioError(409, 'slice_not_retryable', str(exc)) from exc
                    elif action == 'add-screen-overlay':
                        reference = data['display_ref']
                        if reference not in self.status()['overlay_monitors']:
                            raise StudioError(409, 'monitor_unavailable', 'Choose an available monitor from the Windows overlay helper.')
                        panel = next(panel for key, panel in self.remote_outputs.panels().items()
                                     if asdict(output_ref(key)) == reference)
                        self.assignments.add_overlay(panel)
                        self.panels[panel['name']] = panel
                    elif action == 'configure-screen-overlay':
                        panel = self.panel(data['display_ref'])
                        current = next((row.get('overlay') for row in self.status()['panels']
                                        if row['name'] == panel['name']), None)
                        if current is None:
                            raise StudioError(409, 'overlay_unavailable', 'Connect the updated Windows overlay helper first.')
                        self.assignments.configure_overlay(panel, data['changes'], enabled=current['enabled'],
                                                           live_depth=current['drawer_depth'])
                        if data['changes'].get('enabled') is False:
                            self.writes.pop(panel['name'], None)
                    elif action == 'configure-display':
                        panel = self.panel(data['display_ref'])
                        reference = self.agent.display_ref(panel['key'])
                        if (reference.driver != 'ax206' or reference.agent_id != self.agent.agent_id
                                or panel['key'] not in self.attached):
                            raise StudioError(409, 'display_settings_unavailable',
                                              'Connect the local AX206 to change its settings.')
                        try:
                            previous_revision = self.assignments.state['revision']
                            self.assignments.configure_display(self.panels[panel['name']], data['changes'])
                        except ValueError as exc:
                            raise StudioError(409, 'mosaic_landscape_required', str(exc)) from exc
                        except OSError as exc:
                            raise StudioError(503, 'display_settings_failed', 'The engine could not save display settings.') from exc
                        if previous_revision != self.assignments.state['revision']:
                            self.writes.pop(panel['name'], None)
                    elif action == 'reconnect-display':
                        panel = self.panel(data['display_ref'])
                        if not self.assignments.overlay_enabled(panel['key']):
                            raise StudioError(409, 'overlay_disabled', 'Turn on Show overlay before reconnecting.')
                        self.update_inventory(self.agent.discover_displays())
                        if panel['key'] not in self.attached:
                            self.publish()
                            raise StudioError(409, 'display_offline', 'The display is still offline. Check its connection and retry.')
                        self.assignments.retry_attached({panel['key']})
                    elif action == 'identify-display':
                        panel = self.panel(data['display_ref'])
                        reference = self.agent.display_ref(panel['key'])
                        write = self.writes.get(panel['name'], {})
                        if (reference.driver != 'ax206' or reference.agent_id != self.agent.agent_id
                                or panel['key'] not in self.attached or not write.get('last_write')
                                or write.get('write_error')):
                            raise StudioError(409, 'identify_unavailable',
                                              'Identify requires a connected local AX206 with a frame to restore.')
                        try:
                            self.assignments.identify(panel)
                        except ValueError as exc:
                            raise StudioError(409, 'identify_busy', str(exc)) from exc
                    elif action == 'remove-display':
                        self.assignments.reconcile(self.panels, remove_key=panel['key'])
                        del self.panels[panel['name']]
                        self.writes.pop(panel['name'], None)
                    elif panel is not None:
                        self.assignments.start(panel, document['widgets'], canvas_size=document['size'],
                                               canvas_name=document['name'])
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
