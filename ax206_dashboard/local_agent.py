"""Local native telemetry and display I/O, addressed by installation-qualified references."""

from dataclasses import dataclass
from pathlib import Path
from threading import Event
from uuid import uuid4

from ax206_dashboard.compatibility import DisplayRef, SourceRef, local_agent_id
from ax206_dashboard.panels import PanelSighting
from ax206_dashboard.sensors import LiveSystemSampler, Reading, Sweep, _hardware_sensors


@dataclass(frozen=True)
class NativeSample:
    sweep: Sweep
    sources: dict[SourceRef, Reading]


@dataclass(frozen=True)
class DiscoveredDisplay:
    sighting: PanelSighting
    reference: DisplayRef | None


class LocalAgent:
    """Own independently available native sampling and display capabilities."""

    def __init__(self, agent_id, *, sampler=None, sessions=None, scan=None, monitor=None):
        self.agent_id = agent_id
        self._sampler = sampler
        self._sessions = sessions
        self._scan = scan
        self._monitor = monitor
        self._closed = Event()

    @classmethod
    def for_installation(cls, installation: Path):
        from ax206_dashboard.ax206 import AX206Display, list_attached_panels
        from ax206_dashboard.driver import DisplaySessions
        from ax206_dashboard.hardware import MonitorReader

        agent_id = local_agent_id(installation)
        monitor = MonitorReader()
        sampler = LiveSystemSampler(hardware_poll=lambda: _hardware_sensors(monitor))
        return cls(agent_id, sampler=sampler, sessions=DisplaySessions(lambda key: AX206Display(key=key)),
                   scan=list_attached_panels, monitor=monitor)

    @classmethod
    def fake(cls, agent_id=None):
        from ax206_dashboard.driver import DisplaySessions
        from ax206_dashboard.fake import FakeDisplay

        return cls(agent_id or str(uuid4()), sampler=LiveSystemSampler(), sessions=DisplaySessions(FakeDisplay))

    def status(self):
        return {'agent_id': self.agent_id, 'telemetry': self._sampler is not None, 'output': self._sessions is not None}

    def configure(self, fields):
        if self._sampler is not None:
            self._sampler.configure(fields)

    def inject_hardware(self, rows):
        if self._monitor is not None:
            self._monitor.inject(rows)

    def set_service_hardware_feed(self, read):
        if self._monitor is not None:
            self._monitor.service_feed = read

    def set_display_preferences(self, *, changed_frames_only, log_usb_traffic):
        if self._sessions is not None:
            self._sessions.changed_frames_only = changed_frames_only
            self._sessions.log_usb_traffic = log_usb_traffic

    def last_display_transfer(self, key):
        if self._sessions is not None:
            return self._sessions.last_transfer.get(key)

    def last_display_frame(self, key):
        if self._sessions is not None:
            return self._sessions.frames.get(key)

    def sample(self, *, hardware=False) -> NativeSample:
        if self._sampler is None:
            return NativeSample(Sweep({}, '—', 'Local telemetry is unavailable.', 0), {})
        sweep = self._sampler.read(hardware=hardware)
        sources = {
            SourceRef(self.agent_id, 'system-monitor', field.source): sweep.readings[field.id]
            for field in sweep.fields if field.id in sweep.readings
        }
        return NativeSample(sweep, sources)

    def read(self, hardware=False) -> Sweep:
        """Project the native sample into the existing Studio telemetry format."""
        return self.sample(hardware=hardware).sweep

    def display_ref(self, key: str) -> DisplayRef:
        return DisplayRef(self.agent_id, 'ax206', key)

    def discover_displays(self) -> list[DiscoveredDisplay]:
        return [DiscoveredDisplay(row, self.display_ref(row.key) if row.key else None)
                for row in self._scan()] if self._scan is not None else []

    def show(self, target: DisplayRef, pixels: bytes, *, cancelled=None) -> None:
        self._require_output(target)
        self._sessions.show(target.device_key, pixels,
                            cancelled=lambda: self._closed.is_set() or (cancelled is not None and cancelled()))

    def paint(self, target: DisplayRef, rgb) -> None:
        self._require_output(target)
        self._sessions.fill(target.device_key, rgb)

    def flash(self, target: DisplayRef, pixels: bytes, on_flash, hold, *, cancelled) -> None:
        self._require_output(target)
        self._sessions.flash(target.device_key, pixels, on_flash, hold,
                             cancelled=lambda: self._closed.is_set() or cancelled())

    def release(self, target: DisplayRef) -> None:
        self._require_output(target)
        self._sessions.release(target.device_key)

    def _require_output(self, target):
        if target != self.display_ref(target.device_key) or not target.device_key:
            raise ValueError('Display reference is not a routable output of this agent.')
        if self._sessions is None:
            raise RuntimeError('Local agent does not provide display output.')

    def close(self):
        self._closed.set()
        try:
            if self._sessions is not None:
                self._sessions.close()
        finally:
            if self._monitor is not None:
                self._monitor.close()
