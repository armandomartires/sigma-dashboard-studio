"""One-second dashboard updates, with at most one outstanding write per panel."""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass
from copy import deepcopy

from ax206_dashboard.sensors import LiveSystemSampler, source_value, secondary_series_data, sparkline_maximum
from ax206_dashboard.network_display import interface_contexts, graph_identity


@dataclass
class _Target:
    widgets: list[dict]
    sampler: object
    busy: bool = False
    due: float = 0


class LiveDashboards:
    def __init__(self, send, sampler_factory=LiveSystemSampler, clock=time.monotonic) -> None:
        self.send = send
        self.sampler_factory = sampler_factory
        self.clock = clock
        self.targets: dict[str, _Target] = {}
        self.results = queue.SimpleQueue()
        self.workers = {}

    def start(self, name: str, widgets: list[dict]) -> None:
        previous = self.targets.get(name)
        if previous:
            previous.widgets = deepcopy(widgets)
            previous.due = 0
        else:
            self.targets[name] = _Target(deepcopy(widgets), self.sampler_factory())

    def stop(self) -> None:
        # An already running USB transaction finishes; no next frame is queued.
        self.targets.clear()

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
        readings, values, numbers, histories = {}, {}, {}, {}
        weather = None
        try:
            if fields:
                sweep = target.sampler.read(hardware=True)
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
            error = self.send(name, widgets)
        except Exception as exc:
            error = str(exc)
        self.results.put((name, target, error, readings, values))
