"""Remote source ownership, sequence ordering, gaps and mixed widget refresh."""

from dataclasses import asdict
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from ax206_dashboard.compatibility import SourceRef
from ax206_dashboard.live import refresh_widgets
from ax206_dashboard.pairing import PairingAuthority
from ax206_dashboard.remote_telemetry import RemoteTelemetry
from ax206_dashboard.session import clean_widgets
from ax206_dashboard.studio_api import StudioError


def packet(agent_id, *, boot=None, sequence=0, number=12, available=True):
    return {'agent_id': agent_id, 'boot_id': boot or str(uuid4()), 'sequence': sequence,
            'observed_at': datetime.now(timezone.utc).isoformat(),
            'sources': [{'plugin_id': 'system-monitor', 'source_id': 'CPU LOAD', 'label': 'CPU', 'unit': '%',
                         'value': str(number), 'number': number, 'available': available}]}


def test_two_identical_source_names_keep_ownership_and_clear_gaps():
    now = [0]
    store = RemoteTelemetry(clock=lambda: now[0])
    first, second = str(uuid4()), str(uuid4())
    a, b = packet(first, number=0), packet(second, number=90)
    store.ingest(first, a)
    store.ingest(second, b)
    assert [row['number'] for row in store.sources({first, second})] == [0, 90]
    assert not store.ingest(first, {**a, 'sources': []})['accepted']
    store.ingest(first, {**a, 'sequence': 1})
    assert store.sources({first, second})[0]['history'] == [0, 0]
    store.ingest(first, {**a, 'sequence': 3})
    assert store.sources({first, second})[0]['history'] == [0]
    assert not store.ingest(first, {**a, 'sequence': 2})['accepted']
    now[0] = 5
    assert all(row['state'] == 'stale' and row['history'] == [] for row in store.sources({first, second}))
    store.ingest(first, {**a, 'sequence': 4})
    assert store.sources({first, second})[0]['history'] == [0]
    restarted = packet(first, number=7)
    store.ingest(first, restarted)
    assert store.sources({first, second})[0]['history'] == [7]
    unavailable = packet(first, boot=restarted['boot_id'], sequence=1, available=False)
    store.ingest(first, unavailable)
    assert store.sources({first})[0]['state'] == 'unavailable'
    assert store.sources({first})[0]['history'] == []


def test_remote_diagnostics_use_recent_samples_and_optional_metadata():
    now = [0]
    store = RemoteTelemetry(clock=lambda: now[0])
    agent = str(uuid4())
    sample = packet(agent)
    ref = SourceRef(agent, 'system-monitor', 'CPU LOAD')
    expected = {'hardware': 'Test CPU', 'path': '/test/load', 'provider': 'OS counters'}
    metadata = {**sample['sources'][0], **expected}
    for sequence in range(32):
        now[0] = sequence * 2
        store.ingest(agent, {**sample, 'sequence': sequence, 'sources': [metadata]})
    result = store.diagnostics(ref, True)
    assert {key: result[key] for key in expected} == expected
    assert len(result['points']) == 31
    assert result['points'][0] == (60, 12)
    assert result['points'][-1] == (0, 12)
    assert store.diagnostics(ref, False)['points'] == []
    assert store.diagnostics(SourceRef(str(uuid4()), 'system-monitor', 'CPU LOAD'), True) is None


@pytest.mark.parametrize('change', [
    {'sequence': True}, {'sequence': -1}, {'boot_id': 'bad'}, {'observed_at': '1999-01-01T00:00:00Z'},
    {'sources': [{'plugin_id': 'system-monitor'}]},
])
def test_invalid_sample_leaves_last_good_data_unchanged(change):
    store = RemoteTelemetry()
    agent = str(uuid4())
    good = packet(agent)
    store.ingest(agent, good)
    with pytest.raises(StudioError):
        store.ingest(agent, {**good, 'sequence': 1, **change})
    assert store.sources({agent})[0]['sequence'] == 0


def test_qualified_nested_and_secondary_bindings_survive_saves_and_refresh():
    local_id, remote_id = str(uuid4()), str(uuid4())
    reference = asdict(SourceRef(remote_id, 'system-monitor', 'CPU LOAD'))
    leaf = {'id': 'remote', 'kind': 'SPARKLINE', 'label': 'CPU', 'value': 'old', 'unit': '%',
            'x': 0, 'y': 0, 'w': 100, 'h': 50, 'source_ref': reference,
            'secondary_source_ref': reference}
    parent = {'id': 'parent', 'kind': 'COMPOUND', 'x': 0, 'y': 0, 'w': 100, 'h': 50,
              'compound': {'version': 1, 'size': [100, 50], 'children': [leaf]}}
    widgets = clean_widgets([leaf, parent])
    store = RemoteTelemetry()
    store.ingest(remote_id, packet(remote_id, number=54))
    sampler = SimpleNamespace(local_agent_id=local_id, remote_sources=lambda: store.sources({remote_id}))
    refresh_widgets(widgets, (), sampler)
    for widget in (widgets[0], widgets[1]['compound']['children'][0]):
        assert widget['value'] == '54'
        assert widget['history'] == [54]
        assert widget['secondary_history'] == [54]
        assert widget['history_max'] == 100
    saved = clean_widgets(widgets)
    assert saved[0]['source_ref'] == reference
    sampler.remote_sources = lambda: store.sources(set())
    refresh_widgets(saved, (), sampler)
    assert saved[0]['value'] == '—' and saved[0]['history'] == []


def test_telemetry_requires_current_session_and_negotiated_permission(tmp_path):
    from secrets import token_urlsafe

    authority = PairingAuthority(tmp_path, str(uuid4()))
    body = {'agent_id': str(uuid4()), 'hostname': 'peer', 'versions': [1],
            'invitation': authority.invite()['invitation'], 'credential': token_urlsafe(32)}
    authority.enroll(body)
    connected = authority.connect(body)
    with pytest.raises(StudioError) as error:
        authority.ingest(packet(body['agent_id']), connected['session'])
    assert error.value.status == 403
    allowed = authority.connect({**body, 'features': ['telemetry']})
    sample = packet(body['agent_id'])
    assert authority.ingest(sample, allowed['session'])['accepted']
    assert authority.remote_sources()[0]['source_ref']['agent_id'] == body['agent_id']
    with pytest.raises(StudioError):
        authority.ingest(sample, connected['session'])
    authority.revoke(body['agent_id'])
    assert authority.remote_sources() == []
    with pytest.raises(StudioError):
        authority.ingest(sample, allowed['session'])


def test_agent_inventory_separates_connection_from_last_telemetry(tmp_path):
    from secrets import token_urlsafe

    elapsed = [0]
    wall = [1_800_000_000.0]
    authority = PairingAuthority(tmp_path, str(uuid4()), clock=lambda: elapsed[0])
    authority.telemetry.wall = lambda: wall[0]
    body = {'agent_id': str(uuid4()), 'hostname': 'peer', 'versions': [1], 'features': ['telemetry'],
            'invitation': authority.invite()['invitation'], 'credential': token_urlsafe(32)}
    authority.enroll(body)
    session = authority.connect(body)['session']
    assert authority.inventory()[0]['last_telemetry_at'] is None
    assert authority.inventory()[0]['connected']

    stamp = datetime.fromtimestamp(wall[0], timezone.utc)
    sample = {**packet(body['agent_id']), 'observed_at': datetime.fromtimestamp(wall[0] - 2, timezone.utc).isoformat()}
    assert authority.ingest(sample, session)['accepted']
    assert authority.inventory()[0]['last_telemetry_at'] == stamp.isoformat()
    elapsed[0] += 5
    wall[0] += 5
    assert not authority.ingest(sample, session)['accepted']
    authority.heartbeat(body, session)
    assert authority.inventory()[0]['last_telemetry_at'] == stamp.isoformat()
    elapsed[0] += 91
    expired = authority.inventory()[0]
    assert not expired['connected']
    assert expired['last_telemetry_at'] == stamp.isoformat()
    restarted = PairingAuthority(tmp_path, authority.engine_id)
    assert restarted.inventory()[0]['last_telemetry_at'] is None


@pytest.mark.parametrize('number', [float('nan'), float('inf'), True, 10**400])
def test_nonfinite_and_oversized_numbers_are_request_errors(number):
    store = RemoteTelemetry()
    agent = str(uuid4())
    with pytest.raises(StudioError) as error:
        store.ingest(agent, packet(agent, number=number))
    assert error.value.status == 400


def test_qualified_local_source_cannot_borrow_another_plugin():
    from ax206_dashboard.remote_telemetry import apply_remote_bindings

    local_id = str(uuid4())
    widget = {'id': 'bound', 'kind': 'READOUT', 'value': 'wrong local value',
              'source_ref': asdict(SourceRef(local_id, 'other-plugin', 'CPU LOAD'))}
    apply_remote_bindings([widget], [], local_id, {'system-monitor': {
        'CPU LOAD': {'value': '45', 'number': 45, 'history': [45]}}})
    assert widget['value'] == '—' and widget['history'] == []
