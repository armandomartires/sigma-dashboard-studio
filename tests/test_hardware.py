"""Device discovery never collapses same-named sensors or invents readings."""

from ax206_dashboard.hardware import GIB, inventory_rows, libre_rows, mounted_volume_rows, network_interface_rows, nvidia_rows
from ax206_dashboard.plugins import PluginLibrary
from ax206_dashboard.sensors import SystemSampler


def test_all_fans_keep_stable_identities_and_zero_rpm_is_valid():
    rows = [
        {'Name': 'Fan #1', 'SensorType': 'Fan', 'Identifier': '/board/fan/0', 'Hardware': 'BOARD', 'Value': 0},
        {'Name': 'Fan #1', 'SensorType': 'Fan', 'Identifier': '/gpu/fan/0', 'Hardware': 'GPU', 'Value': 1200},
        {'Name': 'Core (Tctl/Tdie)', 'SensorType': 'Temperature', 'Identifier': '/cpu/temp', 'HardwareType': 'Cpu', 'Value': 0},
    ]
    found = libre_rows(rows)
    fans = {key: value for key, value in found.items() if key.startswith('fan-')}
    assert len(fans) == 2
    assert sorted(item['number'] for item in fans.values()) == [0, 1200]
    assert set(fans) == {key for key in libre_rows(list(reversed(rows))) if key.startswith('fan-')}
    assert 'cpu-temp' not in found
    memory = libre_rows([
        {'Name': name, 'SensorType': 'SmallData', 'HardwareType': 'GpuNvidia',
         'Parent': '/gpu/0', 'Value': value}
        for name, value in (('GPU Memory Total', 16380), ('GPU Memory Used', 4211))
    ])
    assert all(row['decimals'] == 0 for key, row in memory.items() if key.endswith('total'))
    assert all(row['decimals'] == 2 for key, row in memory.items() if key.endswith('used'))


def test_nvidia_parses_each_gpu_capacity_and_unavailable_core_count():
    text = '"GPU, one", GPU-A, 12, 54, 16384, 4096\nGPU two, GPU-B, N/A, N/A, 8192, 0'
    rows = nvidia_rows(text, cores=lambda uuid: 4352 if uuid == 'GPU-A' else None)
    assert rows['gpu-cores']['number'] == 4352
    assert rows['vram-total']['number'] == 16
    assert rows['vram-used']['number'] == 4
    assert rows['gpu-load']['hardware'] == 'GPU, one'
    assert sum(key.endswith('-memory-total') for key in rows) == 2
    second = [row for row in rows.values() if row['path'] == '/gpu/GPU-B/cores']
    assert second[0]['number'] is None
    # Formatting rounds capacity while retaining full precision for histories
    # and fractional memory-used readings, including discovered GPU sources.
    from types import SimpleNamespace
    rows = nvidia_rows('GPU one, GPU-A, 12, 54, 16380, 4211', cores=lambda uuid: None)
    sweep = SystemSampler(SimpleNamespace(read=lambda **kwargs: rows, agent_cpu=lambda: None)).read()
    for key, row in rows.items():
        if row['path'].endswith('/memory-total'):
            assert sweep.readings[key].value == '16'
            assert sweep.readings[key].number == 16380 / 1024
        elif row['path'].endswith('/memory-used'):
            assert sweep.readings[key].value == '4.11'


def test_all_physical_drives_include_unmounted_and_ambiguous_volumes():
    payload = {
        'Cpu': [{'NumberOfCores': 6}],
        'Disks': [{'Index': i, 'Model': f'DISK {i}', 'SerialNumber': f'unit-{i}', 'Size': GIB * 100} for i in range(3)],
        'Links': [{'Disk': r'\\.\PHYSICALDRIVE0', 'Partition': 'Disk #0, Partition #0'}],
        'Mounts': [{'Partition': 'Disk #0, Partition #0', 'Volume': 'C:'}],
        'Volumes': [{'DeviceID': 'C:', 'Size': GIB * 90, 'FreeSpace': GIB * 30}],
        'Perf': [{'Name': '0 C:', 'DiskReadBytesPersec': 2_000_000, 'DiskWriteBytesPersec': 0}],
    }
    rows = inventory_rows(payload)
    assert rows['cpu-cores']['number'] == 6
    assert sum(key.endswith('-total') for key in rows) == 3
    by_path = {row['field']['label']: row for row in rows.values()}
    assert by_path['DISK 0 VOLUME DATA USED']['number'] == 60
    assert by_path['DISK 0 READ']['number'] == 2
    assert by_path['DISK 1 VOLUME DATA USED']['number'] is None
    identities = {key for key in rows if key.startswith('drive-')}
    payload['Disks'][0]['Index'] = 8
    assert identities == {key for key in inventory_rows(payload) if key.startswith('drive-')}
    payload['Disks'][0]['Index'] = 0
    payload['Links'].append({'Disk': r'\\.\PHYSICALDRIVE1', 'Partition': 'Disk #1, Partition #0'})
    payload['Mounts'].append({'Partition': 'Disk #1, Partition #0', 'Volume': 'C:'})
    assert next(row for row in inventory_rows(payload).values() if row['field']['label'] == 'DISK 0 VOLUME DATA USED')['number'] is None


def test_discovered_readings_keep_history_and_become_unavailable_when_removed():
    class Probe:
        rows = libre_rows([{'Name': 'CASE', 'Hardware': 'BOARD', 'Identifier': '/board/fan/2', 'SensorType': 'Fan', 'Value': 900}])
        def read(self, hardware=False):
            return self.rows
        def agent_cpu(self):
            return None
    probe = Probe()
    sampler = SystemSampler(probe)
    first = sampler.read()
    ident = next(key for key in first.readings if key.startswith('fan-'))
    assert first.readings[ident].history == (900,)
    second = sampler.read()
    assert second.readings[ident].history == (900, 900)
    library = PluginLibrary(None, None)
    assert library.discover(first.fields)
    assert any(field.field.id == ident for field in library.view('system-monitor').fields)
    assert not library.discover(second.fields)
    probe.rows = {}
    missing = sampler.read().readings[ident]
    assert missing.status == 'UNAVAILABLE'
    assert missing.history == ()


def test_nonfinite_readings_never_enter_graph_history():
    class Probe:
        def read(self, hardware=False):
            return {'cpu-load': {'number': float('nan'), 'status': 'READING'}}
        def agent_cpu(self):
            return None
    reading = SystemSampler(Probe()).read().readings['cpu-load']
    assert reading.status == 'UNAVAILABLE'
    assert not reading.history


def test_sensor_interval_controls_history_without_losing_instant_invalidations(monkeypatch):
    from ax206_dashboard import sensors
    now = [0]
    monkeypatch.setattr(sensors.time, 'monotonic', lambda: now[0])
    class Probe:
        value = 25
        def read(self, hardware=False):
            return {'cpu-load': {'number': self.value}}
        def agent_cpu(self):
            return None
    probe = Probe()
    sampler = SystemSampler(probe)
    sampler.intervals = {'cpu-load': 2000}
    assert sampler.read().readings['cpu-load'].history == (25,)
    now[0] = 1
    probe.value = 50
    assert sampler.read().readings['cpu-load'].history == (25,)
    now[0] = 2
    assert sampler.read().readings['cpu-load'].history == (25, 50)
    now[0] = 2.1
    probe.value = None
    assert sampler.read().readings['cpu-load'].status == 'UNAVAILABLE'


def test_slow_drive_inventory_does_not_block_fast_hardware_poll(monkeypatch):
    from threading import Event
    from ax206_dashboard import hardware

    started, release = Event(), Event()
    def query(*args, **kwargs):
        started.set()
        assert release.wait(3)
        return '{}'
    monkeypatch.setattr(hardware.monitor, 'read', lambda: [])
    monkeypatch.setattr(hardware.shutil, 'which', lambda name: None)
    monkeypatch.setattr(hardware, 'command', query)
    monkeypatch.setattr(hardware, '_inventory_thread', None)
    monkeypatch.setattr(hardware, '_inventory_at', -100)
    monkeypatch.setattr(hardware, '_inventory_cache', {})
    monkeypatch.setattr(hardware, '_network_at', float('inf'))
    monkeypatch.setattr(hardware, '_network_cache', {})
    if hardware.os.name != 'nt':
        return
    try:
        assert hardware.poll_hardware() == {}
        assert started.wait(3)
        assert hardware._inventory_thread.is_alive()
    finally:
        release.set()
        hardware._inventory_thread.join(3)


def test_mounted_volumes_include_network_and_folder_mounts_without_hidden_partitions():
    payload = {
        'Volumes': [
            {'DeviceID': 'C:', 'Size': 100, 'FreeSpace': 25},
            {'DeviceID': 'd:', 'VolumeName': 'DATA', 'Size': 200, 'FreeSpace': 50},
            {'DeviceID': 'L:', 'VolumeName': 'NETWORK', 'DriveType': 4, 'Size': 300, 'FreeSpace': 300},
            {'DeviceID': 'A:', 'Size': None, 'FreeSpace': None},
            {'DeviceID': 'Z:', 'Size': 100, 'FreeSpace': 0},
        ],
        'MountedVolumes': [
            {'DeviceID': 'folder-volume', 'Label': 'ARCHIVE', 'Capacity': 400, 'FreeSpace': 200},
            {'DeviceID': 'hidden-system-volume', 'Capacity': 100, 'FreeSpace': 50},
        ],
        'VolumeMounts': [{'Path': 'C:\\Archive\\', 'Volume': 'folder-volume'}],
    }
    rows = mounted_volume_rows(payload)
    assert len(rows) == 5  # C: keeps its existing built-in source.
    assert rows['disk-d']['number'] == 75
    assert rows['disk-l']['number'] == 0
    assert rows['disk-z']['number'] == 100
    assert rows['disk-a']['number'] is None
    folder = next(row for row in rows.values() if row['hardware'] == 'C:\\Archive · ARCHIVE')
    assert folder['number'] == 50
    assert folder['field']['kind'] == 'METER'
    assert all(row['field']['unit'] == '%' for row in rows.values())
    assert not any('hidden-system' in str(row) for row in rows.values())
    payload['Volumes'].reverse()
    assert set(rows) == set(mounted_volume_rows(payload))


def test_mounted_drive_catalog_tracks_attachments_and_preserves_c_meter_defaults():
    from ax206_dashboard.plugins import system_monitor
    class Probe:
        volumes = [{'DeviceID': 'D:', 'Size': 200, 'FreeSpace': 50}]
        def read(self, hardware=False):
            return mounted_volume_rows({'Volumes': self.volumes})
        def agent_cpu(self):
            return None
    probe = Probe()
    sampler = SystemSampler(probe)
    initial = sampler.read()
    field = next(field for field in initial.fields if field.id == 'disk-d')
    legacy = next(field for field in system_monitor().fields if field.id == 'disk')
    for key in ('kind', 'unit', 'accent', 'refresh', 'caution', 'critical'):
        assert getattr(field, key) == getattr(legacy, key)
    assert initial.readings['disk-d'].value == '75'
    probe.volumes.append({'DeviceID': 'X:', 'Size': 300, 'FreeSpace': 300})
    attached = sampler.read()
    assert {'disk-d', 'disk-x'} <= {field.id for field in attached.fields}
    assert attached.readings['disk-x'].value == '0'
    probe.volumes.pop(0)
    detached = sampler.read()
    assert detached.readings['disk-d'].status == 'UNAVAILABLE'
    assert detached.readings['disk-d'].history == ()
    assert field in detached.fields
    probe.volumes.append({'DeviceID': 'D:', 'Size': 200, 'FreeSpace': 100})
    assert sampler.read().readings['disk-d'].value == '50'


def test_interface_ip_sources_keep_identity_across_ip_and_name_changes():
    rows = [
        {'Id': '{NIC-A}', 'Name': 'Ethernet', 'Status': 'Up',
         'Addresses': ['2001:db8::1', '192.0.2.10', '192.0.2.10', 'invalid', 'fe80::1%7']},
        {'Id': '{NIC-B}', 'Name': 'VPN', 'Status': 'Down', 'Addresses': []},
    ]
    first = network_interface_rows(rows)
    ident = next(key for key, item in first.items() if item.get('field', {}).get('label') == 'Ethernet IP')
    item = first[ident]
    assert item['text'] == '192.0.2.10\n2001:db8::1\nfe80::1%7'
    assert item['field']['kind'] == 'TEXT'
    assert 'Ethernet [UP]: 192.0.2.10' in first['network-interfaces']['text']
    assert 'VPN [DOWN]: NO IP ADDRESS' in first['network-interfaces']['text']
    rows[0].update(Id='nic-a', Name='Renamed LAN', Addresses=['192.0.2.20'])
    changed = network_interface_rows(list(reversed(rows)))
    assert set(first) == set(changed)
    assert changed[ident]['field']['source'] == item['field']['source']
    assert changed[ident]['text'] == '192.0.2.20'
    assert network_interface_rows([])['network-interfaces']['text'] == 'NO NETWORK INTERFACES'


def test_interface_ip_readings_follow_reconfiguration_and_disconnection():
    from types import SimpleNamespace
    interfaces = [{'Id': 'nic-a', 'Name': 'LAN', 'Status': 'Up', 'Addresses': ['192.0.2.10']}]
    sampler = SystemSampler(SimpleNamespace(read=lambda **kwargs: network_interface_rows(interfaces), agent_cpu=lambda: None))
    first = sampler.read()
    field = next(field for field in first.fields if field.id.startswith('interface-'))
    assert first.readings[field.id].value == '192.0.2.10'
    assert first.readings[field.id].history == ()
    interfaces[0]['Addresses'] = ['192.0.2.20']
    assert sampler.read().readings[field.id].value == '192.0.2.20'
    interfaces.clear()
    missing = sampler.read().readings[field.id]
    assert missing.status == 'UNAVAILABLE' and missing.value == '—'
    interfaces.append({'Id': 'nic-b', 'Name': 'LAN', 'Status': 'Down', 'Addresses': []})
    sweep = sampler.read()
    assert sweep.readings[field.id].status == 'UNAVAILABLE'
    new_field = next(item for item in sweep.fields if item.id.startswith('interface-') and item.id != field.id)
    assert 'NO IP ADDRESS' in sweep.readings[new_field.id].value
    assert sweep.readings[new_field.id].status == 'UNAVAILABLE'


def test_slow_interface_discovery_does_not_block_sampling(monkeypatch):
    from threading import Event
    from ax206_dashboard import hardware
    started, release = Event(), Event()
    def query(*args, **kwargs):
        started.set()
        assert release.wait(3)
        return '[]'
    monkeypatch.setattr(hardware.monitor, 'read', lambda: [])
    monkeypatch.setattr(hardware.shutil, 'which', lambda name: None)
    monkeypatch.setattr(hardware, 'command', query)
    monkeypatch.setattr(hardware, '_inventory_at', float('inf'))
    monkeypatch.setattr(hardware, '_inventory_cache', {})
    monkeypatch.setattr(hardware, '_network_at', -100)
    monkeypatch.setattr(hardware, '_network_cache', {})
    monkeypatch.setattr(hardware, '_network_thread', None)
    if hardware.os.name != 'nt':
        return
    try:
        assert hardware.poll_hardware() == {}
        assert started.wait(3)
        assert hardware._network_thread.is_alive()
    finally:
        release.set()
        hardware._network_thread.join(3)
