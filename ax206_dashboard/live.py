"""One-second dashboard updates, with at most one outstanding write per panel."""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field, replace
from copy import deepcopy

from ax206_dashboard.sensors import LiveSystemSampler, source_value, secondary_series_data, sparkline_maximum
from ax206_dashboard.network_display import interface_contexts, graph_identity
from ax206_dashboard.mosaic import LANDSCAPE_ORIENTATIONS, MosaicArrangement, push_mosaic


@dataclass
class _Target:
    widgets: list[dict]
    sampler: object
    busy: bool = False
    due: float = 0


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
    cancelled: threading.Event = field(default_factory=threading.Event)
    due: float = 0

    def names(self):
        return {name for name in self.arrangement.displays
                if name not in self.excluded and name in self.panels
                and self.panels[name]['orientation'] in LANDSCAPE_ORIENTATIONS}


class LiveDashboards:
    def __init__(self, send, sampler_factory=LiveSystemSampler, clock=time.monotonic, *, show_mosaic=None) -> None:
        self.send = send
        self.sampler_factory = sampler_factory
        self.clock = clock
        self.targets: dict[str, _Target] = {}
        self.results = queue.SimpleQueue()
        self.workers = {}
        self.show_mosaic = show_mosaic
        self.mosaic_update = None
        self._mosaic = None
        self._mosaic_worker = None
        self._mosaic_busy = set()
        self._mosaic_results = queue.SimpleQueue()

    def start(self, name: str, widgets: list[dict]) -> None:
        mosaic = self._mosaic
        if mosaic is not None and name in mosaic.names():
            mosaic.excluded.add(name)
            mosaic.results.pop(name, None)
            self._publish_mosaic(mosaic)
        previous = self.targets.get(name)
        if previous:
            previous.widgets = deepcopy(widgets)
            previous.due = 0
        else:
            self.targets[name] = _Target(deepcopy(widgets), self.sampler_factory())

    def stop(self) -> None:
        # An already running USB transaction finishes; no next frame is queued.
        self.targets.clear()
        self._cancel_mosaic()
        self.mosaic_update = None

    def start_mosaic(self, arrangement, widgets, panels, revision, excluded=()) -> None:
        self._cancel_mosaic()
        mosaic = _MosaicTarget(arrangement, deepcopy(widgets), deepcopy(panels), revision,
                               self.sampler_factory(), (), set(excluded))
        mosaic.inflight = self.stop_targets(mosaic.names())
        self._mosaic = mosaic
        self.mosaic_update = None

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
        self.mosaic_update = {'revision': mosaic.revision, 'active': sorted(names),
                              'results': dict(mosaic.results), 'excluded': sorted(mosaic.excluded)}
        if not names:
            self._cancel_mosaic()

    def _tick_mosaic(self, fields, now):
        if self._mosaic_worker is not None:
            if self._mosaic_worker.is_alive():
                return
            self._mosaic_worker = None
            self._mosaic_busy.clear()
            mosaic, results = self._mosaic_results.get_nowait()
            if mosaic is self._mosaic:
                for name, error in results.items():
                    if name not in mosaic.excluded:
                        mosaic.results[name] = error
                        if error is not None:
                            mosaic.excluded.add(name)
                self._publish_mosaic(mosaic)
        mosaic = self._mosaic
        if mosaic is None or now < mosaic.due:
            return
        mosaic.due = now + 1
        slots = tuple('' if name in mosaic.excluded else name for name in mosaic.arrangement.slots)
        arrangement = replace(mosaic.arrangement, slots=slots)
        self._mosaic_busy = mosaic.names()
        self._mosaic_worker = threading.Thread(
            target=self._send_mosaic, args=(mosaic, arrangement, tuple(fields), mosaic.inflight), daemon=True,
        )
        mosaic.inflight = ()
        self._mosaic_worker.start()

    def _send_mosaic(self, mosaic, arrangement, fields, inflight):
        try:
            widgets = deepcopy(mosaic.widgets)
            refresh_widgets(widgets, fields, mosaic.sampler)
            results = push_mosaic(arrangement, widgets, mosaic.panels, self.show_mosaic,
                                  inflight=inflight, cancelled=mosaic.cancelled)
        except Exception as exc:
            results = dict.fromkeys(arrangement.displays, str(exc) or type(exc).__name__)
        self._mosaic_results.put((mosaic, results))

    def stop_targets(self, names) -> tuple[threading.Thread, ...]:
        """Stop scheduling these streams and return writes still in flight."""
        workers = []
        for name in names:
            self.targets.pop(name, None)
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

    def tick(self, fields, *, blocked=()) -> list[tuple]:
        """Called on the UI thread. Workers never access Tk or the plugin library."""
        updates = []
        while not self.results.empty():
            name, target, error, readings, values = self.results.get()
            if self.targets.get(name) is not target:
                continue
            target.busy = False
            if error:
                del self.targets[name]
            updates.append((name, error, readings, values))
        now = self.clock()
        self._tick_mosaic(fields, now)
        mosaic_names = self._mosaic.names() if self._mosaic is not None else set()
        blocked = set(blocked) | mosaic_names | self._mosaic_busy
        self.workers = {name: worker for name, worker in self.workers.items() if worker.is_alive()}
        for name, target in list(self.targets.items()):
            if name in blocked or name in self.workers or target.busy or now < target.due:
                continue
            target.busy = True
            target.due = now + 1
            widgets = deepcopy(target.widgets)
            worker = threading.Thread(target=self._send, args=(name, target, widgets, tuple(fields)), daemon=True)
            self.workers[name] = worker
            worker.start()
        return updates

    def _send(self, name, target, widgets, fields) -> None:
        readings, values = {}, {}
        try:
            readings, values = refresh_widgets(widgets, fields, target.sampler)
            error = self.send(name, widgets)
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
    refresh_compounds(widgets, values, histories, numbers,
                     qualified=qualified_sweep(fields, readings), network=network, weather=weather)
    return readings, values
