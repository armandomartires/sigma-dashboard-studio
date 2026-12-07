"""Engine-owned output intent and the live scheduler for the current agent."""

from contextlib import suppress
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from ax206_dashboard.display_power import PowerFrame
from ax206_dashboard.live import LiveDashboards
from ax206_dashboard.mosaic import LANDSCAPE_ORIENTATIONS, MosaicArrangement
from ax206_dashboard.packets import solid_rgb565
from ax206_dashboard.present import PHYSICAL_HEIGHT, PHYSICAL_WIDTH, dashboard_frame
from ax206_dashboard.screen_overlay import saved_overlays, valid_canvas_size, valid_overlay_settings
from ax206_dashboard.session import SessionStore, clean_widgets
from ax206_dashboard.settings import PER_DISPLAY_BACKLIGHT


def _empty(agent_id):
    return {'version': 1, 'agent_id': agent_id, 'revision': 0, 'targets': {}, 'mosaic': None}


def _mosaic_names(mosaic):
    return {name for name, panel in mosaic['panels'].items()
            if name in mosaic['arrangement']['slots'] and name not in mosaic['excluded']
            and panel['orientation'] in LANDSCAPE_ORIENTATIONS}


def valid_display_settings(changes):
    return (isinstance(changes, dict) and bool(changes) and changes.keys() <= {'backlight', 'orientation'}
            and all(type(value) is int for value in changes.values())
            and 0 <= changes.get('backlight', 0) <= 100
            and changes.get('orientation', 0) in (0, 90, 180, 270, 360))


def _saved_display_settings(value):
    if not isinstance(value, dict) or any(not key or not valid_display_settings(changes)
                                          for key, changes in value.items()):
        raise ValueError('Invalid saved display settings.')
    return value


def _present_panel(panel, settings):
    return {**panel, **settings[panel['key']]} if panel['key'] in settings else panel


class Assignments:
    def __init__(self, sampler, agent_id):
        self.sampler = sampler
        self.agent_id = agent_id
        self.path = None
        self.state = _empty(agent_id)
        self.agent = None
        self.live = None
        self.generation = 0
        self._last_mosaic = None
        self.display_power = None
        self.default_backlight = PER_DISPLAY_BACKLIGHT

    def local_display_power(self, reference):
        if reference.agent_id == self.agent_id and reference.driver == 'ax206':
            return self.display_power

    def power_frame(self, panel):
        if self.display_power is not None:
            power = self.local_display_power(self.agent.display_ref(panel['key']))
            if power is not None:
                return power.state
        return PowerFrame()

    def _save(self, state, path):
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, suffix='.json.tmp',
                                    delete=False) as output:
                temporary = Path(output.name)
                json.dump(state, output, indent=2, allow_nan=False)
                output.write('\n')
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def _commit(self, state):
        self._save(state, self.path)
        self.state = state
        if self.agent is not None:
            getattr(self.agent, 'reconcile_assignments', lambda state: None)(state)

    def _change(self, **updates):
        self._commit({**self.state, 'revision': self.state['revision'] + 1, **updates})

    def view(self):
        return {**self.state, 'generation': self.generation, 'connected': self.agent is not None}

    @property
    def removed_displays(self):
        return frozenset(self.state.get('removed_displays', ()))

    def present_panel(self, panel):
        return _present_panel(panel, self.state.get('display_settings', {}))

    def output_panel(self, panel):
        if self.default_backlight != PER_DISPLAY_BACKLIGHT:
            key = panel['key']
            ref = self.agent.display_ref(key)
            overrides = self.state.get('display_settings', {}).get(key, {})
            if ref.agent_id == self.agent_id and ref.driver == 'ax206' and 'backlight' not in overrides:
                return {**panel, 'backlight': self.default_backlight}
        return panel

    def overlay_enabled(self, key):
        return self.state.get('screen_overlays', {}).get(key, {}).get('enabled', True)

    def add_overlay(self, panel):
        key = panel['key']
        overlays = self.state.get('screen_overlays', {})
        if key in overlays:
            raise ValueError('This monitor already has a screen overlay.')
        self._change(screen_overlays={**overlays, key: {'enabled': True}},
                     removed_displays=sorted(self.removed_displays - {key}))

    def configure_overlay(self, panel, changes, *, enabled, live_depth=None):
        if not valid_overlay_settings(changes):
            raise ValueError('Invalid screen overlay settings.')
        key, name = panel['key'], panel['name']
        overlays = self.state.get('screen_overlays', {})
        previous = overlays.get(key, {'enabled': enabled})
        settings = {**previous, **changes}
        if settings['enabled'] and not previous['enabled']:
            settings['show_token'] = self.state['revision'] + 1
        if 'drawer_depth' in changes and (changes['drawer_depth'] != previous.get('drawer_depth')
                                          or changes['drawer_depth'] != live_depth):
            settings['resize_token'] = self.state['revision'] + 1
        if settings.get('drawer_depth') is None:
            settings.pop('drawer_depth', None)
        if settings == overlays.get(key):
            return
        self._change(screen_overlays={**overlays, key: settings})
        target = self.state['targets'].get(name)
        if self.live is not None and target is not None:
            if not settings['enabled']:
                self.live.stop_targets((name,))
            elif name not in self.live.targets:
                self.live.start(name, target['widgets'])

    def identify(self, panel):
        if self.live is None or self.agent is None:
            raise ValueError('The display engine is unavailable.')
        agent = self.agent
        reference = agent.display_ref(panel['key'])
        pixels = solid_rgb565(PHYSICAL_WIDTH, PHYSICAL_HEIGHT, 255, 255, 255)

        def send(on_flash, cancelled):
            agent.flash(reference, pixels, on_flash, lambda: cancelled.wait(1.2), cancelled=cancelled.is_set)

        self.live.identify(panel['name'], send)

    def identification(self, name):
        return self.live.identification(name) if self.live is not None else None

    def mosaic_owns(self, name):
        mosaic = self.state['mosaic']
        return bool(mosaic and name not in self.state['targets'] and name in mosaic['arrangement']['slots']
                    and name in mosaic['panels'] and (name not in mosaic['excluded']
                        or name in mosaic['pending'] or mosaic['results'].get(name)))

    def attach(self, folder, *, restore, panels):
        path = SessionStore(folder).path.with_name('assignments.json')
        saved = None
        if path.exists():
            if restore:
                saved = json.loads(path.read_text(encoding='utf-8'))
            else:
                with suppress(OSError, ValueError):
                    saved = json.loads(path.read_text(encoding='utf-8'))
        if restore and path.exists():
            state = saved
            self._validate(state)
        elif restore:
            state = self._legacy(SessionStore(folder).load(), panels)
        else:
            state = _empty(self.agent_id)
            if isinstance(saved, dict) and saved.get('agent_id') == self.agent_id:
                removed = saved.get('removed_displays')
                if isinstance(removed, list) and all(isinstance(key, str) and key for key in removed):
                    state['removed_displays'] = removed
                if 'display_settings' in saved:
                    with suppress(ValueError):
                        state['display_settings'] = _saved_display_settings(saved['display_settings'])
                if 'screen_overlays' in saved:
                    with suppress(ValueError):
                        state['screen_overlays'] = saved_overlays(saved['screen_overlays'])
        state = self._reconciled(state, panels)
        self._save(state, path)
        self.path = path
        self.state = state
        self._replay()
        return self.view()

    def _validate(self, state):
        if (not isinstance(state, dict) or type(state.get('version')) is not int
                or state['version'] != 1 or type(state.get('revision')) is not int):
            raise ValueError('Unsupported engine assignment file.')
        if state.get('agent_id') != self.agent_id:
            raise ValueError('Saved assignments belong to a different installation.')
        removed = state.get('removed_displays', [])
        if not isinstance(removed, list) or any(not isinstance(key, str) or not key for key in removed):
            raise ValueError('Invalid removed display identities.')
        _saved_display_settings(state.get('display_settings', {}))
        saved_overlays(state.get('screen_overlays', {}))
        try:
            for name, target in state['targets'].items():
                if target['panel']['name'] != name or not target['panel']['key']:
                    raise ValueError('Invalid saved panel assignment.')
                target['widgets'] = clean_widgets(target['widgets'])
                if type(target['revision']) is not int:
                    raise ValueError('Invalid saved assignment revision.')
                if 'canvas_size' in target and not valid_canvas_size(target['canvas_size']):
                    raise ValueError('Invalid assigned canvas dimensions.')
                if 'canvas_name' in target and (not isinstance(target['canvas_name'], str)
                                                  or not target['canvas_name'].strip()
                                                  or len(target['canvas_name']) > 120):
                    raise ValueError('Invalid assigned canvas name.')
            mosaic = state['mosaic']
            if mosaic is not None:
                MosaicArrangement.from_record(mosaic['arrangement'])
                mosaic['widgets'] = clean_widgets(mosaic['widgets'])
                if type(mosaic['revision']) is not int or not isinstance(mosaic['results'], dict):
                    raise ValueError('Invalid saved Mosaic revision or results.')
                for key in ('pending', 'excluded'):
                    if not isinstance(mosaic[key], list):
                        raise ValueError('Invalid saved Mosaic state.')
                _mosaic_names(mosaic)
        except (AttributeError, KeyError, TypeError) as exc:
            raise ValueError('Invalid engine assignment file.') from exc

    def _legacy(self, document, panels):
        state = _empty(self.agent_id)
        if document is None:
            return state
        state['targets'] = {name: {'panel': panels[name], 'widgets': widgets, 'revision': 0}
                            for name, widgets in document['active'].items() if name in panels}
        mosaic = document.get('mosaic')
        if mosaic is not None and mosaic['active'] is not None:
            slots = mosaic['arrangement']['slots']
            state['mosaic'] = {'arrangement': mosaic['arrangement'], 'widgets': mosaic['active']['widgets'],
                               'panels': {name: panels[name] for name in slots if name in panels},
                               'revision': 0, 'excluded': mosaic['active']['excluded'], 'pending': [], 'results': {}}
        return state

    def switch_library(self, folder):
        path = SessionStore(folder).path.with_name('assignments.json')
        self._save(self.state, path)
        self.path = path
        return self.view()

    @staticmethod
    def _reconciled(state, panels):
        removed_keys = set(state.get('removed_displays', ()))
        settings = state.get('display_settings', {})
        panels = {name: _present_panel(panel, settings) for name, panel in panels.items()
                  if panel['key'] not in removed_keys}
        targets = {}
        for name, target in state['targets'].items():
            panel = panels.get(name)
            if panel is not None and panel['key'] == target['panel']['key']:
                targets[name] = {**target, 'panel': panel}
        mosaic = state['mosaic']
        if mosaic is not None:
            kept = {name: _present_panel(panel, settings) for name, panel in mosaic['panels'].items()
                    if name in panels and panels[name]['key'] == panel['key']}
            removed = mosaic['panels'].keys() - kept.keys()
            if kept != mosaic['panels']:
                mosaic = {**mosaic, 'panels': kept}
            if removed:
                mosaic = {**mosaic, 'excluded': sorted(set(mosaic['excluded']) | removed),
                          'pending': sorted(set(mosaic['pending']) - removed),
                          'results': {**mosaic['results'], **dict.fromkeys(removed, 'Display is no longer saved.')}}
        return {**state, 'targets': targets, 'mosaic': mosaic}

    def reconcile(self, panels, *, remove_key=None):
        state = self.state
        if remove_key is not None:
            state = {**state, 'removed_displays': sorted(self.removed_displays | {remove_key})}
            if remove_key in state.get('screen_overlays', {}):
                state['screen_overlays'] = {key: value for key, value in state['screen_overlays'].items() if key != remove_key}
        result = self._apply_reconciled(self._reconciled(state, panels))
        if remove_key is not None and self.live is not None:
            for name, panel in panels.items():
                if panel['key'] == remove_key:
                    self.live.cancel_identify(name)
                    break
        return result

    def configure_display(self, panel, changes):
        if not valid_display_settings(changes):
            raise ValueError('Invalid display settings.')
        current = self.present_panel(panel)
        updated = {**current, **changes}
        effective = self.output_panel(current)
        if all(effective[field] == value for field, value in changes.items()):
            return self.view()

        key, name = panel['key'], panel['name']
        state = self.state.copy()
        settings = state.get('display_settings', {}).copy()
        overrides = {field: updated[field] for field in ('backlight', 'orientation')
                     if updated[field] != panel[field]}
        if ('backlight' in settings.get(key, {}) and 'backlight' not in changes
                or 'backlight' in changes and self.default_backlight != PER_DISPLAY_BACKLIGHT):
            overrides['backlight'] = updated['backlight']
        if overrides:
            settings[key] = overrides
        else:
            settings.pop(key, None)
        if settings:
            state['display_settings'] = settings
        else:
            state.pop('display_settings', None)
        target = state['targets'].get(name)
        if target is not None:
            state['targets'] = {**state['targets'], name: {**target, 'panel': updated}}
        mosaic = state['mosaic']
        if mosaic is not None and name in mosaic['panels']:
            owns = self.mosaic_owns(name)
            if owns and updated['orientation'] not in LANDSCAPE_ORIENTATIONS:
                raise ValueError('This Mosaic display requires a landscape orientation.')
            state['mosaic'] = {**mosaic, 'panels': {**mosaic['panels'], name: updated},
                               'revision': state['revision'] + 1 if owns else mosaic['revision']}
        return self._apply_reconciled(state, changed_display=name)

    def _apply_reconciled(self, state, *, changed_display=None):
        if state == self.state:
            return self.view()
        before = self.state
        revision = before['revision'] + 1
        for name, target in state['targets'].items():
            if target != before['targets'][name]:
                target['revision'] = revision
        self._commit({**state, 'revision': revision})
        if self.live is not None:
            self.live.stop_targets(before['targets'].keys() - state['targets'].keys())
            for name, target in state['targets'].items():
                if target != before['targets'][name] and self.overlay_enabled(target['panel']['key']):
                    self.live.start(name, target['widgets'])
            if before['mosaic'] != state['mosaic'] and (changed_display is None or self.mosaic_owns(changed_display)):
                self._start_mosaic()
        return self.view()

    def start(self, panel, widgets, *, canvas_size=(480, 320), canvas_name=None):
        name = panel['name']
        widgets = clean_widgets(widgets)
        revision = self.state['revision'] + 1
        target = {'panel': panel, 'widgets': widgets, 'revision': revision}
        if canvas_name is not None:
            target['canvas_name'] = canvas_name
        if tuple(canvas_size) != (480, 320):
            target['canvas_size'] = list(canvas_size)
        targets = {**self.state['targets'], name: target}
        mosaic = self.state['mosaic']
        if mosaic is not None and (name in _mosaic_names(mosaic) or name in mosaic['pending']
                                   or name in mosaic['results']):
            mosaic = {**mosaic, 'excluded': sorted(set(mosaic['excluded']) | {name}),
                      'pending': [item for item in mosaic['pending'] if item != name],
                      'results': {key: value for key, value in mosaic['results'].items() if key != name}}
        self._change(targets=targets, mosaic=mosaic)
        if self.live is not None and self.overlay_enabled(panel['key']):
            self.live.start(name, widgets)
        return self.view()

    def stop(self, name=None):
        if name is not None:
            targets = self.state['targets'].copy()
            targets.pop(name, None)
            self._change(targets=targets)
            if self.live is not None:
                self.live.stop_targets((name,))
        else:
            self._change(targets={}, mosaic=None)
            if self.live is not None:
                self.live.stop()
        return self.view()

    def start_mosaic(self, arrangement, widgets, panels, excluded=()):
        MosaicArrangement.from_record(arrangement)
        mosaic = {'arrangement': arrangement, 'widgets': clean_widgets(widgets), 'panels': panels,
                  'revision': self.state['revision'] + 1, 'excluded': sorted(set(excluded)),
                  'pending': [], 'results': {}}
        names = _mosaic_names(mosaic)
        self._change(targets={name: target for name, target in self.state['targets'].items() if name not in names},
                     mosaic=mosaic)
        if self.live is not None:
            self._start_mosaic()
        return self.view()

    def retry_mosaic(self, name, panel):
        mosaic = self.state['mosaic']
        if mosaic is None or name not in mosaic['excluded'] or not mosaic['results'].get(name):
            raise ValueError('This Mosaic slice is no longer available to retry.')
        if name in self.state['targets'] or panel['orientation'] not in LANDSCAPE_ORIENTATIONS:
            raise ValueError('Retry requires an unassigned landscape display.')
        previous = mosaic['panels'].get(name)
        if previous is not None and previous['key'] != panel['key']:
            raise ValueError('Push Mosaic again to assign a different panel.')
        revision = self.state['revision'] + 1
        mosaic = {**mosaic, 'revision': revision, 'panels': {**mosaic['panels'], name: panel},
                  'pending': sorted(set(mosaic['pending']) | {name}),
                  'results': {key: value for key, value in mosaic['results'].items() if key != name}}
        self._change(mosaic=mosaic)
        if self.live is not None:
            self.live.retry_mosaic(name, panel, revision)
        return self.view()

    def _start_mosaic(self):
        mosaic = self.state['mosaic']
        if mosaic is not None:
            self.live.start_mosaic(MosaicArrangement.from_record(mosaic['arrangement']), mosaic['widgets'],
                                   mosaic['panels'], mosaic['revision'], mosaic['excluded'],
                                   mosaic['pending'], results=mosaic['results'])

    def _replay(self):
        if self.agent is None:
            return
        self._close_live()
        agent = self.agent
        getattr(agent, 'reconcile_assignments', lambda state: None)(self.state)

        def send_frame(panel, render, revision, cancelled):
            key = panel['key']
            reference = agent.display_ref(key)
            power = self.local_display_power(reference)
            policy = power.state if power is not None else PowerFrame()

            def expired():
                return cancelled() or (power is not None and not power.should_send(key, policy))

            if expired():
                return
            pixels = policy.frame(self.output_panel(panel), render)
            if pixels is None or expired():
                return
            if hasattr(agent, 'show_assignment'):
                agent.show_assignment(reference, pixels, revision, cancelled=expired)
            else:
                agent.show(reference, pixels, cancelled=expired)
            if power is not None and not expired():
                power.acknowledge(key, policy)

        def send(name, widgets, cancelled):
            target = self.state['targets'].get(name)
            if target is None or cancelled.is_set():
                return
            def expired():
                return cancelled.is_set() or self.state['targets'].get(name) is not target

            key = target['panel']['key']
            canvas_size = target.get('canvas_size', (480, 320))
            size = getattr(agent, 'overlay_size', lambda key: None)(key)
            if size is not None:
                from ax206_dashboard.render import layout_png

                png, raster = layout_png(widgets, canvas_size, size)
                if not expired() and agent.overlay_size(key) == size:
                    agent.show_overlay_assignment(key, png, raster, target['revision'], expired)
                return
            send_frame(target['panel'],
                       lambda panel: dashboard_frame(widgets, backlight=panel['backlight'], orientation=panel['orientation'],
                                                     canvas_size=canvas_size),
                       target['revision'],
                       expired)

        self.live = LiveDashboards(None, sampler_factory=lambda: self.sampler, guarded_send=send,
                                   guarded_mosaic=send_frame)
        self._last_mosaic = None
        for name, target in self.state['targets'].items():
            if self.overlay_enabled(target['panel']['key']):
                self.live.start(name, target['widgets'])
        self._start_mosaic()

    def connect(self, agent):
        self.agent = agent
        self.generation += 1
        self._replay()
        return self.view()

    def _close_live(self):
        if self.live is not None:
            self.live.close()
            self.live = None

    def disconnect(self):
        self._close_live()
        self.agent = None
        self.generation += 1
        return self.view()

    def retry_attached(self, keys):
        if self.live is None:
            return
        for name, target in self.state['targets'].items():
            if (name not in self.live.targets and target['panel']['key'] in keys
                    and self.overlay_enabled(target['panel']['key'])):
                self.live.start(name, target['widgets'])
        mosaic = self.state['mosaic']
        if mosaic is not None:
            for name, error in tuple(mosaic['results'].items()):
                panel = mosaic['panels'].get(name)
                if error and panel is not None and name not in mosaic['pending'] and panel['key'] in keys:
                    self.retry_mosaic(name, panel)

    def tick(self, fields, *, frame_rate_cap=1):
        if self.live is None:
            return [], None
        frames = self.live.tick(fields, frame_rate_cap=frame_rate_cap)
        update = self.live.mosaic_update
        if update is self._last_mosaic or update is None or self.state['mosaic'] is None:
            return frames, None
        mosaic = self.state['mosaic']
        updated = {**mosaic, **{key: update[key] for key in ('excluded', 'pending', 'results')}}
        if updated != mosaic:
            # Keep the result retryable if a brief filesystem failure interrupts publication.
            with suppress(OSError):
                self._commit({**self.state, 'mosaic': updated})
        if self.state['mosaic'] != updated:
            return frames, None
        self._last_mosaic = update
        return frames, {**update, 'writes': self.live.mosaic_writes,
                        'assignment_revision': self.state['revision'], 'generation': self.generation}
