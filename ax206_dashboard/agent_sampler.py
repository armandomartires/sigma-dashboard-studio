"""Bounded native Windows/Linux/macOS telemetry publisher without USB ownership."""

from datetime import datetime, timezone
import json
from uuid import uuid4
import sys

from ax206_dashboard.plugins import FieldView, system_monitor
from ax206_dashboard.remote_telemetry import DIAGNOSTIC_TEXT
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
        sweep = self.sampler.read(hardware=sys.platform in ('linux', 'darwin'))
        self.sequence += 1
        rows = []
        supported = {'cpu-load', 'ram', 'ram-total', 'ram-used', 'host', 'uptime'}
        fields = tuple(item.field for item in self.fields)
        if sys.platform == 'linux':
            supported.update({'cpu-threads', 'cpu-cores', 'cpu-temp', 'net', 'net-up'})
            fields = sweep.fields
        elif sys.platform == 'darwin':
            supported.update({'cpu-threads', 'cpu-cores'})
            fields = sweep.fields
        selected = [field for field in fields if field.id in supported or
                    sys.platform == 'linux' and field.id.startswith('linux-') or
                    sys.platform == 'darwin' and field.id.startswith('macos-')][:128]
        diagnostics = []
        for field in selected:
            reading = sweep.readings.get(field.id)
            available = reading is not None and reading.value not in ('', '—')
            rows.append({'plugin_id': 'system-monitor', 'source_id': field.source, 'label': field.label,
                         'unit': field.unit, 'available': available,
                         'value': reading.value if available else '',
                         'number': reading.number if available else None})
            diagnostics.append({key: value for key, limit in DIAGNOSTIC_TEXT.items()
                                if (value := getattr(reading, key, '')) not in ('', '—') and len(value) <= limit
                                and all(ord(char) >= 32 for char in value)})
        packet = {'agent_id': self.agent_id, 'boot_id': self.boot_id, 'sequence': self.sequence,
                  'observed_at': datetime.now(timezone.utc).isoformat(), 'sources': rows}
        remaining = 65536 - len(json.dumps(packet))
        for row, metadata in zip(rows, diagnostics):
            extra = len(json.dumps({**row, **metadata})) - len(json.dumps(row))
            if extra <= remaining:
                row.update(metadata)
                remaining -= extra
        return packet
