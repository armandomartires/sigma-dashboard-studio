"""Minimal native Windows/Linux telemetry publisher without USB ownership."""

from datetime import datetime, timezone
from uuid import uuid4

from ax206_dashboard.plugins import FieldView, system_monitor
from ax206_dashboard.sensors import LiveSystemSampler


class AgentSampler:
    def __init__(self, agent_id, *, sampler=None):
        self.agent_id = agent_id
        self.boot_id = str(uuid4())
        self.sequence = -1
        self.sampler = sampler or LiveSystemSampler()
        self.fields = tuple(FieldView(field, field.label, 'OFF', 1000, True, plugin_id='system-monitor')
                            for field in system_monitor().fields)
        self.sampler.configure(self.fields)

    def sample(self):
        sweep = self.sampler.read(hardware=False)
        self.sequence += 1
        rows = []
        # Keep the first provider deliberately small and portable. Hardware
        # inventory extensions can use the same capability envelope later.
        supported = {'cpu-load', 'ram', 'ram-total', 'ram-used', 'host', 'uptime'}
        for field in (item.field for item in self.fields if item.field.id in supported):
            reading = sweep.readings.get(field.id)
            available = reading is not None and reading.value not in ('', '—')
            rows.append({'plugin_id': 'system-monitor', 'source_id': field.source, 'label': field.label,
                         'unit': field.unit, 'available': available,
                         'value': reading.value if available else '',
                         'number': reading.number if available else None})
        return {'agent_id': self.agent_id, 'boot_id': self.boot_id, 'sequence': self.sequence,
                'observed_at': datetime.now(timezone.utc).isoformat(), 'sources': rows}
