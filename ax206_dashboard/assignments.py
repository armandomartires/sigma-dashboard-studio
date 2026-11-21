"""Engine-owned output intent and the live scheduler for the current agent."""

from contextlib import suppress
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from ax206_dashboard.live import LiveDashboards
from ax206_dashboard.mosaic import LANDSCAPE_ORIENTATIONS, MosaicArrangement
from ax206_dashboard.present import dashboard_frame
from ax206_dashboard.session import SessionStore, clean_widgets


def _empty(agent_id):
    return {'version': 1, 'agent_id': agent_id, 'revision': 0, 'targets': {}, 'mosaic': None}


def _mosaic_names(mosaic):
    return {name for name, panel in mosaic['panels'].items()
            if name in mosaic['arrangement']['slots'] and name not in mosaic['excluded']
            and panel['orientation'] in LANDSCAPE_ORIENTATIONS}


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

    def attach(self, folder, *, restore, panels):
        path = SessionStore(folder).path.with_name('assignments.json')
        if restore and path.exists():
            state = json.loads(path.read_text(encoding='utf-8'))
            self._validate(state)
        elif restore:
            state = self._legacy(SessionStore(folder).load(), panels)
        else:
            state = _empty(self.agent_id)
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
        try:
            for name, target in state['targets'].items():
                if target['panel']['name'] != name or not target['panel']['key']:
                    raise ValueError('Invalid saved panel assignment.')
                target['widgets'] = clean_widgets(target['widgets'])
                if type(target['revision']) is not int:
                    raise ValueError('Invalid saved assignment revision.')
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
        targets = {}
        for name, target in state['targets'].items():
            panel = panels.get(name)
            if panel is not None and panel['key'] == target['panel']['key']:
                targets[name] = {**target, 'panel': panel}
        mosaic = state['mosaic']
        if mosaic is not None:
            kept = {name: panel for name, panel in mosaic['panels'].items()
                    if name in panels and panels[name]['key'] == panel['key']}
            removed = mosaic['panels'].keys() - kept.keys()
            if removed:
                mosaic = {**mosaic, 'panels': kept, 'excluded': sorted(set(mosaic['excluded']) | removed),
                          'pending': sorted(set(mosaic['pending']) - removed),
                          'results': {**mosaic['results'], **dict.fromkeys(removed, 'Display is no longer saved.')}}
        return {**state, 'targets': targets, 'mosaic': mosaic}

    def reconcile(self, panels):
        state = self._reconciled(self.state, panels)
        if state == self.state:
            return self.view()
        before = self.state
        revision = before['revision'] + 1
        for name, target in state['targets'].items():
            if target != before['targets'][name]:
                target['revision'] = revision
        self._change(targets=state['targets'], mosaic=state['mosaic'])
        if self.live is not None:
            self.live.stop_targets(before['targets'].keys() - state['targets'].keys())
            for name, target in state['targets'].items():
                if target != before['targets'][name]:
                    self.live.start(name, target['widgets'])
            if before['mosaic'] != state['mosaic']:
                self._start_mosaic()
        return self.view()

    def start(self, panel, widgets):
        name = panel['name']
        widgets = clean_widgets(widgets)
        revision = self.state['revision'] + 1
        targets = {**self.state['targets'], name: {'panel': panel, 'widgets': widgets, 'revision': revision}}
        mosaic = self.state['mosaic']
        if mosaic is not None and (name in _mosaic_names(mosaic) or name in mosaic['pending']
                                   or name in mosaic['results']):
            mosaic = {**mosaic, 'excluded': sorted(set(mosaic['excluded']) | {name}),
                      'pending': [item for item in mosaic['pending'] if item != name],
                      'results': {key: value for key, value in mosaic['results'].items() if key != name}}
        self._change(targets=targets, mosaic=mosaic)
        if self.live is not None:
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

        def show(key, pixels):
            agent.show(agent.display_ref(key), pixels)

        def guarded_mosaic(key, pixels, revision, cancelled):
            reference = agent.display_ref(key)
            if hasattr(agent, 'show_assignment'):
                agent.show_assignment(reference, pixels, revision, cancelled=cancelled)
            elif not cancelled():
                agent.show(reference, pixels, cancelled=cancelled)

        def send(name, widgets, cancelled):
            target = self.state['targets'].get(name)
            if target is None or cancelled.is_set():
                return
            panel = target['panel']
            pixels = dashboard_frame(widgets, backlight=panel['backlight'], orientation=panel['orientation'])
            if not cancelled.is_set() and self.state['targets'].get(name) is target:
                if hasattr(agent, 'show_assignment'):
                    agent.show_assignment(agent.display_ref(panel['key']), pixels, target['revision'],
                                          cancelled=cancelled.is_set)
                else:
                    agent.show(agent.display_ref(panel['key']), pixels, cancelled=cancelled.is_set)

        self.live = LiveDashboards(None, sampler_factory=lambda: self.sampler, show_mosaic=show, guarded_send=send,
                                   guarded_mosaic=guarded_mosaic)
        self._last_mosaic = None
        for name, target in self.state['targets'].items():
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
            if name not in self.live.targets and target['panel']['key'] in keys:
                self.live.start(name, target['widgets'])
        mosaic = self.state['mosaic']
        if mosaic is not None:
            for name, error in tuple(mosaic['results'].items()):
                panel = mosaic['panels'].get(name)
                if error and panel is not None and name not in mosaic['pending'] and panel['key'] in keys:
                    self.retry_mosaic(name, panel)

    def tick(self, fields):
        if self.live is None:
            return [], None
        frames = self.live.tick(fields)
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
