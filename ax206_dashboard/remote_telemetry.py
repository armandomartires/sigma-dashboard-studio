"""Bounded, agent-qualified samples with sequence gaps and receiver freshness."""

from dataclasses import asdict
from datetime import datetime, timezone
import math
from threading import RLock
import time

from ax206_dashboard.compatibility import SourceRef
from ax206_dashboard.protocol_error import StudioError
from ax206_dashboard.sensors import diagnostic_points


STALE_SECONDS = 4
MAX_SOURCES = 128
DIAGNOSTIC_TEXT = {'hardware': 128, 'path': 256, 'provider': 128}


def _text(value, maximum, *, empty=False):
    return (isinstance(value, str) and (empty or bool(value)) and len(value) <= maximum and
            all(ord(char) >= 32 for char in value))


class RemoteTelemetry:
    def __init__(self, *, clock=time.monotonic, wall=time.time):
        self.clock, self.wall = clock, wall
        self.lock = RLock()
        self.agents = {}

    def ingest(self, agent_id, body):
        from ax206_dashboard.pairing import agent_identity

        boot = agent_identity(body.get('boot_id'))
        sequence, observed = body.get('sequence'), body.get('observed_at')
        rows = body.get('sources')
        if (type(sequence) is not int or not 0 <= sequence < 2**63 or
                not isinstance(observed, str) or len(observed) > 40 or
                not isinstance(rows, list) or len(rows) > MAX_SOURCES):
            raise StudioError(400, 'invalid_sample', 'Invalid sample envelope.')
        try:
            stamp = datetime.fromisoformat(observed)
            if stamp.tzinfo is None or not -30 <= self.wall() - stamp.timestamp() <= 10:
                raise ValueError('clock')
        except (ValueError, OverflowError):
            raise StudioError(400, 'invalid_sample_time', 'Sample time is stale or outside the clock tolerance.') from None
        parsed = {}
        for row in rows:
            if not isinstance(row, dict):
                raise StudioError(400, 'invalid_source', 'Invalid source capability.')
            plugin, source = row.get('plugin_id'), row.get('source_id')
            number, available = row.get('number'), row.get('available')
            if (not _text(plugin, 64) or not _text(source, 256) or
                    not _text(row.get('label'), 128) or not _text(row.get('unit'), 32, empty=True) or
                    not _text(row.get('value'), 128, empty=True) or type(available) is not bool or
                    any(key in row and not _text(row[key], limit) for key, limit in DIAGNOSTIC_TEXT.items()) or
                    number is not None and (type(number) not in (int, float) or abs(number) > 1e18 or
                                            not math.isfinite(number))):
                raise StudioError(400, 'invalid_source', 'Invalid source capability or value.')
            key = SourceRef(agent_id, plugin, source)
            if key in parsed:
                raise StudioError(400, 'duplicate_source', 'Source identities must be unique within a sample.')
            parsed[key] = {**row, 'number': number if available else None,
                           'value': row['value'] if available else None}
        with self.lock:
            previous = self.agents.get(agent_id)
            if previous and previous['boot_id'] == boot and sequence <= previous['sequence']:
                return {'accepted': False, 'sequence': previous['sequence']}
            received = self.clock()
            continuous = (previous is not None and previous['boot_id'] == boot and
                          sequence == previous['sequence'] + 1 and received - previous['received'] < STALE_SECONDS)
            for key, row in parsed.items():
                old = previous['sources'].get(key) if continuous else None
                compatible = old and old['unit'] == row['unit'] and old['available']
                history = old['history'] if compatible else []
                row['history'] = (history + [(received, row['number'])])[-60:] if row['number'] is not None else []
            self.agents[agent_id] = {'boot_id': boot, 'sequence': sequence, 'observed_at': observed,
                                     'reported_at': datetime.fromtimestamp(self.wall(), timezone.utc).isoformat(),
                                     'received': received, 'sources': parsed}
            return {'accepted': True, 'sequence': sequence}

    def last_reports(self):
        with self.lock:
            return {agent_id: state['reported_at'] for agent_id, state in self.agents.items()}

    def forget(self, agent_id):
        with self.lock:
            self.agents.pop(agent_id, None)

    def diagnostics(self, reference, connected):
        with self.lock:
            state = self.agents.get(reference.agent_id)
            source = state['sources'].get(reference) if state else None
            if source is None:
                return None
            now = self.clock()
            fresh = connected and now - state['received'] < STALE_SECONDS
            return {**{key: source.get(key) for key in DIAGNOSTIC_TEXT},
                    'points': diagnostic_points(source['history'], now) if fresh else []}

    def sources(self, active):
        rows = []
        with self.lock:
            for agent_id, state in self.agents.items():
                fresh = agent_id in active and self.clock() - state['received'] < STALE_SECONDS
                for reference, source in state['sources'].items():
                    valid = fresh and source['available']
                    rows.append({'source_ref': asdict(reference), 'label': source['label'], 'unit': source['unit'],
                                 'state': 'stale' if not fresh else 'fresh' if valid else 'unavailable',
                                 'value': source['value'] if valid else None,
                                 'number': source['number'] if valid else None,
                                 'history': [number for _, number in source['history']] if valid else [],
                                 'observed_at': state['observed_at'], 'sequence': state['sequence']})
        return rows


def apply_remote_bindings(widgets, rows, local_id, local=None):
    """Apply qualified leaves after the legacy feed; absent peers never borrow local values."""
    from ax206_dashboard.compound import leaves

    index = {(row['source_ref']['agent_id'], row['source_ref']['plugin_id'], row['source_ref']['source_id']): row
             for row in rows}
    for widget in leaves(widgets):
        for field, value_key, history_key in (('source_ref', 'value', 'history'),
                                               ('secondary_source_ref', 'secondary_value', 'secondary_history')):
            reference = widget.get(field)
            if not reference:
                continue
            if reference['agent_id'] == local_id:
                reading = (local or {}).get(reference['plugin_id'], {}).get(reference['source_id'])
                row = {**reading, 'state': 'fresh', 'unit': widget.get('unit', '')} if reading is not None else None
            else:
                row = index.get((reference['agent_id'], reference['plugin_id'], reference['source_id']))
            widget[value_key] = row['value'] if row and row['state'] == 'fresh' else '—'
            widget[history_key] = list(row['history']) if row else []
            # Local network/weather context and automatic ranges cannot cross host ownership.
            if field == 'source_ref' and reference['agent_id'] != local_id:
                for key in ('history_max', 'network_name', 'network_address'):
                    widget.pop(key, None)
                if row and row['unit'] == '%':
                    widget['history_max'] = 100
                elif row and reference['agent_id'] != local_id:
                    from ax206_dashboard.sensors import sparkline_maximum

                    numbers = {key[2]: source['number'] for key, source in index.items()
                               if key[:2] == (reference['agent_id'], reference['plugin_id'])}
                    maximum = sparkline_maximum(reference['source_id'], numbers)
                    if maximum is not None:
                        widget['history_max'] = maximum
