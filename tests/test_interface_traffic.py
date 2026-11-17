"""Adapter identity, 64-bit native counters and independent rate baselines."""

import ctypes as ct
import os
import uuid
from types import SimpleNamespace

import pytest

from ax206_dashboard.hardware import network_interface_rows, token
from ax206_dashboard.interface_traffic import InterfaceTraffic, _Guid, _IfRow, _IfTable, read_interface_counters
from ax206_dashboard.sensors import HostProbe, SystemSampler


def test_native_table_uses_guid_and_64_bit_values_and_always_frees(monkeypatch):
    if os.name != 'nt':
        pytest.skip('Windows API loader')
    class Buffer(ct.Structure):
        _fields_ = [('count', ct.c_uint32), ('rows', _IfRow * 2)]
    buffer = Buffer()
    buffer.count = 2
    ids = [uuid.UUID(int=1), uuid.UUID(int=2)]
    for index, ident in enumerate(ids):
        row = buffer.rows[index]
        row.guid = _Guid.from_buffer_copy(ident.bytes_le)
        row.received, row.sent, row.luid, row.oper_status = 2**40 + index, 2**41 + index, index + 10, 1
    def get_table(pointer):
        ct.cast(pointer, ct.POINTER(ct.POINTER(_IfTable)))[0] = ct.cast(ct.pointer(buffer), ct.POINTER(_IfTable))
        return 0
    freed = []
    api = SimpleNamespace(GetIfTable2=get_table, FreeMibTable=lambda pointer: freed.append(True))
    monkeypatch.setattr(ct.windll, 'iphlpapi', api)
    rows = read_interface_counters()
    assert rows[token(str(ids[0]))]['received'] == 2**40
    assert rows[token(str(ids[1]))]['sent'] == 2**41 + 1
    assert freed == [True]
    # A malformed count must be rejected before indexing the OS buffer.
    buffer.count = 10001
    assert read_interface_counters() is None
    assert freed == [True, True]


def test_rate_baselines_are_independent_and_reset_safely():
    now = [0]
    rows = {
        'a': {'received': 2**40, 'sent': 2**41, 'up': True, 'luid': 1},
        'b': {'received': 100, 'sent': 200, 'up': True, 'luid': 2},
    }
    sampler = InterfaceTraffic(reader=lambda: rows, clock=lambda: now[0])
    assert sampler.sample() == {}
    now[0] = 2
    rows['a']['received'] += 2_000_000
    rows['a']['sent'] += 4_000_000
    rows['b']['received'] += 6_000_000
    assert sampler.sample() == {'a': (1, 2), 'b': (3, 0)}
    now[0] = 3
    assert sampler.sample() == {'a': (0, 0), 'b': (0, 0)}
    now[0] = 4
    rows['a']['received'] = 1
    rows['b']['up'] = False
    assert sampler.sample() == {}
    now[0] = 5
    rows['a']['received'] += 1_000_000
    rows['b'].update(up=True, received=999_000_000)
    assert sampler.sample() == {'a': (1, 0)}
    now[0] = 6
    rows['a']['luid'] = 3
    rows['b']['received'] += 2_000_000
    assert sampler.sample() == {'b': (2, 0)}
    rows = None
    now[0] = 7
    assert sampler.sample() == {}
    rows = {'a': {'received': 999_000_000, 'sent': 999_000_000, 'up': True, 'luid': 3}}
    now[0] = 8
    assert sampler.sample() == {}


def test_interface_traffic_produces_real_histories_and_unavailable_on_removal():
    now = [0]
    interfaces = [{'Id': 'nic-a', 'Name': 'LAN', 'Status': 'Up', 'Addresses': ['192.0.2.10']}]
    tag = token('nic-a')
    counters = {tag: {'received': 100, 'sent': 200, 'up': True, 'luid': 1}}
    probe = HostProbe()
    probe._interface_traffic = InterfaceTraffic(reader=lambda: counters, clock=lambda: now[0])
    def read(**kwargs):
        rows = network_interface_rows(interfaces)
        rows.update(probe._interface_net(rows))
        return rows
    sampler = SystemSampler(SimpleNamespace(read=read, agent_cpu=lambda: None))
    first = sampler.read()
    ident = f'interface-{tag}-in'
    assert first.readings[ident].status == 'UNAVAILABLE'
    assert first.readings[ident].history == ()
    now[0] = 1
    counters[tag].update(received=1_000_100, sent=2_000_200)
    sweep = sampler.read()
    assert sweep.readings[ident].value == '1.000'
    assert sweep.readings[f'interface-{tag}-out'].value == '2.000'
    assert sweep.readings[ident].history == (1,)
    interfaces[0]['Name'] = 'Renamed LAN'
    now[0] = 2
    sweep = sampler.read()
    assert sweep.readings[ident].value == '0.000'
    assert sweep.readings[ident].history == (1, 0)
    interfaces.clear()
    counters.clear()
    now[0] = 3
    missing = sampler.read().readings[ident]
    assert missing.status == 'UNAVAILABLE' and missing.history == ()
    assert probe._interface_traffic.previous == {}
