"""Scheduled dashboard updates, with at most one outstanding write per panel."""

from __future__ import annotations

import queue
import logging
import threading
import time
from dataclasses import dataclass, field, replace
from copy import deepcopy
from datetime import datetime, timezone

from ax206_dashboard.sensors import LiveSystemSampler, source_value, secondary_series_data, sparkline_maximum
from ax206_dashboard.network_display import interface_contexts, graph_identity
from ax206_dashboard.mosaic import LANDSCAPE_ORIENTATIONS, MosaicArrangement, push_mosaic

log = logging.getLogger(__name__)

@dataclass
class _Target:
    widgets: list[dict]
    sampler: object
    busy: bool = False
    due: float = 0
    cancelled: threading.Event = field(default_factory=threading.Event)


@dataclass
class _MosaicTarget:
    arrangement: MosaicArrangement
    widgets: list[dict]
    panels: dict
    revision: int
    sampler: object
    inflight: tuple
    excluded: set
    results: dict = field(default_factory=dict)
    pending: set = field(default_factory=set)
    cancelled: threading.Event = field(default_factory=threading.Event)
    due: float = 0

    def names(self):
        return {name for name in self.arrangement.displays
                if name not in self.excluded and name in self.panels
                and self.panels[name]['orientation'] in LANDSCAPE_ORIENTATIONS}


@dataclass
class _Identification:
    send: object
    status: dict = field(default_factory=lambda: {'phase': 'queued'})
    cancelled: threading.Event = field(default_factory=threading.Event)
    worker: threading.Thread | None = None


class LiveDashboards:
    def __init__(self, send, sampler_factory=LiveSystemSampler, clock=time.monotonic, *, show_mosaic=None,
                 guarded_send=None, guarded_mosaic=None) -> None:
        self.send = send
        self.guarded_send = guarded_send
        self.sampler_factory = sampler_factory
        self.clock = clock
        self.targets: dict[str, _Target] = {}
        self.results = queue.SimpleQueue()
        self.workers = {}
        self.show_mosaic = show_mosaic
        self.guarded_mosaic = guarded_mosaic
        self.mosaic_update = None
        self._mosaic = None
        self._mosaic_worker = None
        self._mosaic_busy = set()
        self._mosaic_results = queue.SimpleQueue()
        self._retry_workers = {}
        self._retry_results = queue.SimpleQueue()
        self._identifications = {}
        self.frame_interval = 1.0

    def identify(self, name, send):
        previous = self._identifications.get(name)
        if previous is not None and (previous.status['phase'] == 'queued' or
                                     previous.worker is not None and previous.worker.is_alive()):
            raise ValueError('Identify is already running on that display.')
        self._identifications[name] = _Identification(send)

    def identification(self, name):
        job = self._identifications.get(name)
        return job.status if job else None

    def cancel_identify(self, name):
        job = self._identifications.get(name)
        if job is not None:
            job.cancelled.set()
            if job.worker is None and job.status['phase'] == 'queued':
                job.status = {'phase': 'cancelled'}

    def _tick_identify(self):
        blocked = set()
        for name, job in self._identifications.items():
            if job.status['phase'] == 'queued' and job.worker is None:
                blocked.add(name)
                if name not in self.workers and name not in self._mosaic_busy and name not in self._retry_workers:
                    job.worker = threading.Thread(target=self._send_identification, args=(name, job), daemon=True)
                    job.worker.start()
            elif job.worker is not None and job.worker.is_alive():
                blocked.add(name)
        return blocked

    @staticmethod
    def _send_identification(name, job):
        def flashed():
            job.status = {'phase': 'flashing', 'flashed_at': datetime.now(timezone.utc).isoformat()}

        try:
            job.send(flashed, job.cancelled)
        except Exception:
            log.exception('Identify failed for %s', name)
            job.status = {**job.status, 'phase': 'failed'}
        else:
            job.status = ({**job.status, 'phase': 'restored', 'restored_at': datetime.now(timezone.utc).isoformat()}
                          if 'flashed_at' in job.status else {'phase': 'cancelled'})

    def start(self, name: str, widgets: list[dict]) -> None:
        self.cancel_identify(name)
        mosaic = self._mosaic
        if mosaic is not None and (name in mosaic.names() or name in mosaic.pending or name in mosaic.results):
            mosaic.excluded.add(name)
            mosaic.pending.discard(name)
            mosaic.results.pop(name, None)
            self._publish_mosaic(mosaic)
        previous = self.targets.get(name)
        if previous:
            previous.cancelled.set()
        sampler = previous.sampler if previous else self.sampler_factory()
        self.targets[name] = _Target(deepcopy(widgets), sampler)

    def stop(self) -> None:
        # An already running USB transaction finishes; no next frame is queued.
        self.stop_targets(tuple(self.targets))
        self._cancel_mosaic()
        self.mosaic_update = None
        for name in self._identifications:
            self.cancel_identify(name)

    def start_mosaic(self, arrangement, widgets, panels, revision, excluded=(), retrying=(), *, results=None) -> None:
        self._cancel_mosaic()
        mosaic = _MosaicTarget(arrangement, deepcopy(widgets), deepcopy(panels), revision,
                               self.sampler_factory(), (), set(excluded))
        for name in mosaic.names():
            self.cancel_identify(name)
        mosaic.inflight = self.stop_targets(mosaic.names())
        mosaic.pending.update(mosaic.excluded.intersection(retrying))
        mosaic.results.update(results or {})
        self._mosaic = mosaic
        self.mosaic_update = None

    def retry_mosaic(self, name, panel, revision):
        mosaic = self._mosaic
        if mosaic is None or name not in mosaic.arrangement.displays or name not in mosaic.excluded:
            raise ValueError('This Mosaic slice is no longer available to retry.')
        if name in self.targets:
            raise ValueError('This panel has a Designer stream. Push Mosaic to take it back.')
        if name in mosaic.pending or panel['orientation'] not in LANDSCAPE_ORIENTATIONS:
            raise ValueError('Retry requires a failed Mosaic slice with a landscape orientation.')
        mosaic.revision = revision
        mosaic.panels[name] = deepcopy(panel)
        mosaic.results.pop(name, None)
        mosaic.pending.add(name)
        self._publish_mosaic(mosaic)
        return self.mosaic_update

    def mosaic_session(self):
        mosaic = self._mosaic
        if mosaic is None or not mosaic.names():
            return None
        return {'widgets': mosaic.widgets, 'excluded': sorted(mosaic.excluded)}

    def _cancel_mosaic(self):
        if self._mosaic is not None:
            self._mosaic.cancelled.set()
            self._mosaic = None

    def _publish_mosaic(self, mosaic):
        names = mosaic.names()
        self.mosaic_update = {'revision': mosaic.revision, 'active': sorted(names - self._retry_workers.keys()),
                              'results': dict(mosaic.results), 'excluded': sorted(mosaic.excluded),
                              'pending': sorted(mosaic.pending)}
        if not names:
            mosaic.due = float('inf')

    def _tick_retries(self, fields, blocked):
        while not self._retry_results.empty():
            mosaic, name, error = self._retry_results.get_nowait()
            self._retry_workers.pop(name)
            if mosaic is self._mosaic and name in mosaic.pending:
                mosaic.pending.remove(name)
                mosaic.results[name] = error
                if error is None:
                    if not mosaic.names():
                        mosaic.due = self.clock() + self.frame_interval
                    mosaic.excluded.remove(name)
                self.mosaic_writes[name] = error
                self._publish_mosaic(mosaic)
        mosaic = self._mosaic
        if mosaic is None:
            return
        for name in mosaic.pending - self._retry_workers.keys() - self._mosaic_busy - blocked:
            arrangement = replace(mosaic.arrangement, slots=tuple(
                slot if slot == name else '' for slot in mosaic.arrangement.slots
            ))
            inflight = (self.workers[name],) if name in self.workers else ()
            worker = threading.Thread(target=self._send_retry,
                args=(mosaic, name, arrangement, mosaic.panels[name], tuple(fields), inflight),
                daemon=True,
            )
            self._retry_workers[name] = worker
            worker.start()

    def _send_retry(self, mosaic, name, arrangement, panel, fields, inflight):
        results = self._render_mosaic(mosaic, arrangement, {name: panel}, fields, inflight, retry=True)
        self._retry_results.put((mosaic, name, results.get(name, 'Retry cancelled.')))

    def _tick_mosaic(self, fields, now, blocked):
        if self._mosaic_worker is not None:
            if self._mosaic_worker.is_alive():
                return
            self._mosaic_worker = None
            self._mosaic_busy.clear()
            mosaic, revision, results = self._mosaic_results.get_nowait()
            if mosaic is self._mosaic and mosaic.revision == revision:
                for name, error in results.items():
                    if name not in mosaic.excluded:
                        self.mosaic_writes[name] = error
                        mosaic.results[name] = error
                        if error is not None:
                            mosaic.excluded.add(name)
                self._publish_mosaic(mosaic)
        mosaic = self._mosaic
        if mosaic is None or now < mosaic.due:
            return
        available = mosaic.names() - self._retry_workers.keys()
        if available and available <= blocked:
            return
        mosaic.due = now + self.frame_interval
        omitted = mosaic.excluded | self._retry_workers.keys() | blocked
        slots = tuple('' if name in omitted else name for name in mosaic.arrangement.slots)
        arrangement = replace(mosaic.arrangement, slots=slots)
        self._mosaic_busy = available - blocked
        self._mosaic_worker = threading.Thread(
            target=self._send_mosaic, args=(mosaic, arrangement, tuple(fields), mosaic.inflight), daemon=True,
        )
        mosaic.inflight = ()
        self._mosaic_worker.start()

    def _send_mosaic(self, mosaic, arrangement, fields, inflight):
        revision = mosaic.revision
        results = self._render_mosaic(mosaic, arrangement, mosaic.panels, fields, inflight, mosaic.sampler)
        self._mosaic_results.put((mosaic, revision, results))

    def _render_mosaic(self, mosaic, arrangement, panels, fields, inflight, sampler=None, *, retry=False):
        try:
            revision = mosaic.revision
            widgets = deepcopy(mosaic.widgets)
            if sampler is None:
                sampler = self.sampler_factory()
            refresh_widgets(widgets, fields, sampler)
            output = None if self.guarded_mosaic is None else (
                lambda panel, render: self.guarded_mosaic(panel, render, revision, mosaic.cancelled.is_set))
            return push_mosaic(arrangement, widgets, panels, self.show_mosaic, output=output,
                               inflight=inflight, cancelled=mosaic.cancelled,
                               skip=lambda name: name not in mosaic.pending if retry else name in mosaic.excluded)
        except Exception as exc:
            return dict.fromkeys(arrangement.displays, str(exc) or type(exc).__name__)

    def stop_targets(self, names) -> tuple[threading.Thread, ...]:
        """Stop scheduling these streams and return writes still in flight."""
        workers = []
        for name in names:
            target = self.targets.pop(name, None)
            if target is not None:
                target.cancelled.set()
            if name in self.workers:
                workers.append(self.workers[name])
        return tuple(workers)

    def close(self, timeout=5) -> None:
        self.stop()
        deadline = time.monotonic() + timeout
        for worker in self.workers.values():
            worker.join(max(0, deadline - time.monotonic()))
        if self._mosaic_worker is not None:
            self._mosaic_worker.join(max(0, deadline - time.monotonic()))
        for worker in self._retry_workers.values():
            worker.join(max(0, deadline - time.monotonic()))
        for job in self._identifications.values():
            if job.worker is not None:
                job.worker.join(max(0, deadline - time.monotonic()))

    def refresh_now(self):
        for target in self.targets.values():
            target.due = 0
        if self._mosaic is not None:
            self._mosaic.due = 0

    def tick(self, fields, *, blocked=(), frame_rate_cap=1) -> list[tuple]:
        """Called on the UI thread. Workers never access Tk or the plugin library."""
        interval = 1 / frame_rate_cap
        if interval != self.frame_interval:
            delta = interval - self.frame_interval
            for target in self.targets.values():
                if target.due:
                    target.due += delta
            if self._mosaic is not None and self._mosaic.due:
                self._mosaic.due += delta
            self.frame_interval = interval
        updates = []
        self.mosaic_writes = {}
        while not self.results.empty():
            name, target, error, readings, values = self.results.get()
            if self.targets.get(name) is not target:
                continue
            # A published result means the driver is finished even if its thread is unwinding.
            self.workers.pop(name, None)
            target.busy = False
            if error:
                del self.targets[name]
            updates.append((name, error, readings, values))
        now = self.clock()
        identifying = self._tick_identify()
        self._tick_retries(fields, identifying)
        self._tick_mosaic(fields, now, identifying)
        mosaic_names = self._mosaic.names() if self._mosaic is not None else set()
        blocked = set(blocked) | identifying | mosaic_names | self._mosaic_busy | self._retry_workers.keys()
        self.workers = {name: worker for name, worker in self.workers.items() if worker.is_alive()}
        for name, target in list(self.targets.items()):
            if name in blocked or name in self.workers or target.busy or now < target.due:
                continue
            target.busy = True
            target.due = now + self.frame_interval
            widgets = deepcopy(target.widgets)
            worker = threading.Thread(target=self._send, args=(name, target, widgets, tuple(fields)), daemon=True)
            self.workers[name] = worker
            worker.start()
        return updates

    def _send(self, name, target, widgets, fields) -> None:
        readings, values = {}, {}
        try:
            readings, values = refresh_widgets(widgets, fields, target.sampler)
            if self.guarded_send is not None:
                error = self.guarded_send(name, widgets, target.cancelled)
            elif not target.cancelled.is_set():
                error = self.send(name, widgets)
            else:
                return
        except Exception as exc:
            error = str(exc)
        self.results.put((name, target, error, readings, values))


def refresh_widgets(widgets, fields, sampler):
    readings, values, numbers, histories = {}, {}, {}, {}
    weather = None
    if fields:
        sweep = sampler.read(hardware=True)
        readings = sweep.readings
        weather = getattr(sweep, 'weather', None)
        for item in fields:
            reading = readings.get(item.field.id)
            if reading is not None:
                values[item.field.source] = source_value(reading, item)
                numbers[item.field.source] = reading.number
                histories[item.field.source] = getattr(reading, 'history', ())
    network = interface_contexts(fields, values)
    for widget in widgets:
        widget.update(graph_identity(widget, values, network))
        widget.update(secondary_series_data(widget, values, histories))
        if widget.get("source") in values:
            widget["value"] = values[widget["source"]]
            item = next(item for item in fields if item.field.source == widget['source'])
            widget['history'] = list(getattr(readings[item.field.id], 'history', ()))
            if widget.get('kind') == 'SPARKLINE':
                maximum = sparkline_maximum(widget['source'], numbers)
                if maximum is None:
                    widget.pop('history_max', None)
                else:
                    widget['history_max'] = maximum
        elif str(widget.get('source', '')).startswith('/NET/INTERFACE/'):
            widget.update(value='—', history=[])
        from ax206_dashboard.weather import widget_weather
        widget.update(widget_weather(widget, weather))
    from ax206_dashboard.compound import refresh_compounds, qualified_sweep
    qualified = qualified_sweep(fields, readings)
    refresh_compounds(widgets, values, histories, numbers,
                     qualified=qualified, network=network, weather=weather)
    from ax206_dashboard.remote_telemetry import apply_remote_bindings

    apply_remote_bindings(widgets, getattr(sampler, 'remote_sources', lambda: [])(),
                          getattr(sampler, 'local_agent_id', None), qualified)
    return readings, values
