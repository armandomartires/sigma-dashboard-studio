"""Linux service roles, headless rendering, telemetry and output exclusion."""

import json
import os
import subprocess
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from ax206_dashboard import linux_service
from ax206_dashboard.linux_inventory import inventory
from ax206_dashboard.service_data import stage_import, write_json, read_json


def test_raster_import_and_draw_without_tk():
    code = '''
import sys
class NoTk:
    def find_spec(self, fullname, *args):
        if fullname == 'tkinter' or fullname.startswith('tkinter.'):
            raise ImportError('Tk is unavailable on an engine-only installation')
sys.meta_path.insert(0, NoTk())
from ax206_dashboard.render import render_dashboard
from ax206_dashboard.dashboard_art import default_widgets
from ax206_dashboard.compound import make_compound
widgets = default_widgets()
widgets[0]['style'] = {'version': 1, 'elements': {'value': {'autofit': False, 'font': {'mode': 'px', 'size': 22}}}}
assert len(render_dashboard(widgets)) == 480 * 320 * 2
nested = make_compound([make_compound(widgets[:2], 'inner')], 'outer')
assert len(render_dashboard([nested])) == 480 * 320 * 2
assert 'tkinter' not in sys.modules
'''
    subprocess.run([sys.executable, '-c', code], check=True, capture_output=True)


@pytest.mark.parametrize('role', ['engine', 'combined', 'agent'])
def test_role_dispatch_isolates_usb_and_agent_settings(tmp_path, monkeypatch, role):
    import ax206_dashboard.service_runtime as runtime
    import ax206_dashboard.agent_manage as manage
    stage_import(tmp_path / 'data', tmp_path / 'data')
    config = tmp_path / 'data/config/service.json'
    write_json(config, {**read_json(config), 'role': role})
    calls = []
    monkeypatch.setattr(runtime, 'run_service', lambda *args, **kwargs: calls.append(('engine', kwargs)))
    monkeypatch.setattr(manage, 'connect', lambda *args, **kwargs: calls.append(('agent', kwargs)))
    monkeypatch.setattr(linux_service, 'notify', lambda _: None)
    monkeypatch.setattr(os, 'getuid', lambda: 123, raising=False)
    if role == 'agent':
        with pytest.raises(ValueError, match='Pair this installation'):
            linux_service.run(config, Event())
        assert calls == []
        credential = tmp_path / 'data/state/pairing/credential.json'
        credential.parent.mkdir()
        write_json(credential, {})
    stopped = Event()
    linux_service.run(config, stopped)
    if role == 'agent':
        assert calls == [('agent', {'telemetry': True, 'output': False, 'stopped': stopped})]
    else:
        assert calls[0][0] == 'engine' and calls[0][1]['enable_browser']
        assert ('agent_factory' in calls[0][1]) == (role == 'engine')


def test_telemetry_only_agent_never_has_usb(tmp_path):
    agent = linux_service.telemetry_agent(tmp_path)
    try:
        assert agent.status() == {'agent_id': agent.agent_id, 'telemetry': True, 'output': False}
        assert agent.discover_displays() == []
        with pytest.raises(RuntimeError, match='does not provide'):
            agent.show(agent.display_ref('port:1:1'), b'')
    finally:
        agent.close()


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux flock')
def test_output_lock_excludes_second_owner_and_releases_after_error(tmp_path):
    from ax206_dashboard.linux_output import linux_output
    path = tmp_path / 'output.lock'
    with pytest.raises(ValueError):
        with linux_output(path):
            with pytest.raises(RuntimeError, match='already belongs'):
                with linux_output(path):
                    pytest.fail('A second owner acquired the lock')
            raise ValueError('driver failure')
    with linux_output(path):
        assert path.exists()


def test_linux_inventory_zero_fans_missing_channels_and_cpu_topology(tmp_path):
    for cpu, core in enumerate((0, 0, 1, 1, -1)):
        topology = tmp_path / f'devices/system/cpu/cpu{cpu}/topology'
        topology.mkdir(parents=True)
        (topology / 'physical_package_id').write_text('0')
        (topology / 'core_id').write_text(str(core))
    chip = tmp_path / 'class/hwmon/hwmon7'
    chip.mkdir(parents=True)
    for name, value in {'name': 'coretemp', 'temp1_input': '42000', 'temp1_label': 'Package',
                        'temp2_input': 'bad', 'fan1_input': '0'}.items():
        (chip / name).write_text(value)
    rows = inventory(tmp_path)
    assert rows['cpu-cores']['number'] == 2
    assert rows['cpu-temp']['number'] == 42
    fan = next(row for row in rows.values() if row.get('field', {}).get('unit') == 'RPM')
    assert fan['number'] == 0
    (chip / 'fan1_input').unlink()
    assert not any(row.get('field', {}).get('unit') == 'RPM' for row in inventory(tmp_path).values())
    (chip / 'temp1_fault').write_text('1')
    assert 'cpu-temp' not in inventory(tmp_path)


@pytest.mark.skipif(sys.platform != 'linux', reason='Native sysfs symlinks')
def test_hwmon_renumbering_preserves_source_identity(tmp_path):
    hardware = tmp_path / 'devices/platform/test/hwmon/hwmon7'
    hardware.mkdir(parents=True)
    (hardware / 'name').write_text('coretemp')
    (hardware / 'temp1_input').write_text('42000')
    catalog = tmp_path / 'class/hwmon'
    catalog.mkdir(parents=True)
    (catalog / 'hwmon7').symlink_to(hardware, target_is_directory=True)
    before = inventory(tmp_path)
    replacement = hardware.with_name('hwmon99')
    hardware.rename(replacement)
    (catalog / 'hwmon7').unlink()
    (catalog / 'hwmon99').symlink_to(replacement, target_is_directory=True)
    assert inventory(tmp_path) == before


def test_linux_publisher_includes_dynamic_inventory_and_caps_sources(monkeypatch):
    from ax206_dashboard.agent_sampler import AgentSampler
    monkeypatch.setattr(sys, 'platform', 'linux')
    fields = [SimpleNamespace(id=f'linux-{index}', source=f'/LINUX/{index}', label=f'Fan {index}', unit='RPM')
              for index in range(140)]
    readings = {field.id: SimpleNamespace(value='0', number=0, hardware='H' * 128,
                                          path='/' + 'p' * 255, provider='P' * 128) for field in fields}
    sampler = SimpleNamespace(configure=lambda _: None,
                              read=lambda **_: SimpleNamespace(fields=fields, readings=readings))
    packet = AgentSampler('test', sampler=sampler).sample()
    assert len(packet['sources']) == 128
    assert all(row['available'] and row['number'] == 0 for row in packet['sources'])
    assert packet['sources'][0]['path'] == '/' + 'p' * 255
    assert 'path' not in packet['sources'][-1]
    assert len(json.dumps(packet).encode()) <= 65536


def test_agent_stop_interrupts_heartbeat_wait(tmp_path, monkeypatch):
    import ax206_dashboard.agent_manage as manage
    from ax206_dashboard.compatibility import local_agent_id
    installation = tmp_path / 'state'
    installation.mkdir()
    agent_id = local_agent_id(installation)
    directory = installation / 'pairing'
    directory.mkdir()
    write_json(directory / 'credential.json', {'version': 1, 'agent_id': agent_id,
               'endpoint': 'https://localhost:8766', 'ca_pem': 'test', 'engine_id': 'test', 'credential': 'test'})
    stopped = Event()

    class Client:
        def __init__(self, *_):
            pass

        def call(self, *_):
            stopped.set()
            return {'session': 'test', 'version': 1}

    monkeypatch.setattr(manage, 'AgentClient', Client)
    manage._connect(installation, stopped=stopped)
    assert stopped.is_set()
