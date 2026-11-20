"""Portable macOS candidate checks; these do not constitute native launchd evidence."""

from contextlib import contextmanager
import ctypes as ct
import os
from pathlib import Path
import plistlib
import subprocess
import sys
from threading import Event, Thread
import time
from types import SimpleNamespace

import pytest

from ax206_dashboard import macos_installation as managed, macos_metrics as metrics, macos_service
from ax206_dashboard.macos_output import macos_output
from ax206_dashboard.service_data import read_json, stage_import, write_json


class NativeCounters:
    error = False
    page_size = 16384
    capacities = {'hw.memsize': 16384 * 100, 'hw.physicalcpu': 4, 'hw.logicalcpu': 8}

    def host_statistics(self, host, flavor, values, count):
        data = [20, 10, 65, 5] if flavor == 3 else [20, 40, 10, 10]
        for index, value in enumerate(data):
            values[index] = value
        ct.cast(count, ct.POINTER(ct.c_uint32))[0] = len(data)
        return int(self.error)

    def host_page_size(self, host, size):
        ct.cast(size, ct.POINTER(ct.c_size_t))[0] = self.page_size
        return int(self.error)

    def sysctlbyname(self, name, output, length, _new, _size):
        name = name.decode()
        if name == 'kern.boottime':
            class Timeval(ct.Structure):
                _fields_ = [('seconds', ct.c_int64), ('microseconds', ct.c_int32)]
            value = Timeval(1000, 250000)
        else:
            value = (ct.c_uint64 if name == 'hw.memsize' else ct.c_uint32)(self.capacities[name])
        ct.memmove(output, ct.byref(value), ct.sizeof(value))
        ct.cast(length, ct.POINTER(ct.c_size_t))[0] = ct.sizeof(value)
        return int(self.error)


@pytest.fixture
def native(monkeypatch):
    counters = NativeCounters()
    monkeypatch.setattr(metrics, '_native', lambda: (counters, 7))
    metrics._capacity.cache_clear()
    yield counters
    metrics._capacity.cache_clear()


@pytest.mark.parametrize('page_size', [4096, 16384])
def test_mach_accounting_respects_native_page_size_and_speculative_in_free(native, page_size):
    native.page_size = page_size
    assert metrics.cpu_counter() == (65, 100)
    assert metrics.memory_bytes() == (1638400, 1638400 - 30 * page_size)
    assert metrics.logical_count() == 8
    native.error = True
    assert metrics.cpu_counter() is None and metrics.memory_bytes() is None


def test_bad_capacity_and_boot_reads_remain_unavailable(native, monkeypatch):
    monkeypatch.setattr(metrics, 'time', SimpleNamespace(time=lambda: 1060.75))
    assert metrics.uptime_seconds() == 60.5
    native.error = True
    assert metrics.uptime_seconds() is None
    metrics._capacity.cache_clear()
    assert metrics.logical_count() is None
    native.error = False
    monkeypatch.setattr(metrics.time, 'time', lambda: 900)
    assert metrics.uptime_seconds() is None


def test_macos_sources_do_not_masquerade_as_windows_disks_or_sensors(native, monkeypatch):
    from ax206_dashboard import sensors
    monkeypatch.setattr(sensors, 'sys', SimpleNamespace(platform='darwin'))
    monkeypatch.setattr(metrics.shutil, 'disk_usage', lambda _: SimpleNamespace(total=100, used=25))
    probe = sensors.HostProbe()
    values = iter([(65, 100), (130, 200)])
    monkeypatch.setattr(sensors, '_cpu_counter', lambda: next(values, (195, 300)))
    rows = probe.read(hardware=True)
    assert rows['cpu-cores']['number'] == 4 and rows['cpu-threads']['number'] == 8
    assert rows['ram']['number'] == 70
    assert rows['disk']['status'] == 'UNAVAILABLE'
    assert rows['net']['status'] == 'UNAVAILABLE'
    assert rows['cpu-temp']['status'] == 'UNAVAILABLE'
    assert rows['macos-root-volume']['field']['source'] == '/MACOS/VOLUME/ROOT/USED'
    assert rows['macos-root-volume']['number'] == 25
    assert rows['cpu-load']['provider'] == 'MACOS MACH/SYSCTL'


def test_macos_agent_capabilities_exclude_unsupported_gpu_and_network(native, monkeypatch):
    from ax206_dashboard.agent_sampler import AgentSampler
    from ax206_dashboard.sensors import SystemSampler
    import ax206_dashboard.agent_sampler as publisher
    from ax206_dashboard import sensors
    monkeypatch.setattr(sensors, 'sys', SimpleNamespace(platform='darwin'))
    monkeypatch.setattr(publisher, 'sys', SimpleNamespace(platform='darwin'))
    sampler = SystemSampler()
    packet = AgentSampler('test', sampler=sampler).sample()
    sources = {row['source_id'] for row in packet['sources']}
    assert 'CPU PHYSICAL CORES' in sources and '/MACOS/VOLUME/ROOT/USED' in sources
    assert not any('GPU' in source or 'NET' in source or 'DISK C:' in source for source in sources)
    assert len(packet['sources']) <= 128


def test_launchd_is_system_scoped_non_root_and_preserves_paths_with_spaces():
    layout = managed.Installation()
    python = layout.runtime / 'releases' / ('a' * 32) / 'venv/bin/python'
    spec = plistlib.loads(plistlib.dumps(managed.plist_document(layout, python)))
    assert spec['UserName'] == spec['GroupName'] == '_ax206dashboard'
    assert spec['ProgramArguments'][0] == str(python)
    assert spec['ProgramArguments'][-1] == str(layout.data / 'config/service.json')
    assert spec['ProgramArguments'][1:5] == ['-I', '-B', '-m', 'ax206_dashboard.macos_service']
    assert spec['Disabled'] and spec['RunAtLoad'] and spec['Umask'] == 0o077
    assert spec['KeepAlive'] == {'SuccessfulExit': False} and spec['ExitTimeOut'] == 20


def test_untrusted_python_is_rejected_before_creating_an_installation(tmp_path, monkeypatch):
    bundle = tmp_path / 'bundle'
    (bundle / 'ax206_dashboard').mkdir(parents=True)
    (bundle / 'ax206_dashboard/macos_service.py').write_text('candidate')
    layout = managed.Installation(tmp_path / 'new-installation', tmp_path / 'new-job.plist')

    def reject(_):
        raise ValueError('user-writable interpreter')

    monkeypatch.setattr(managed, 'trusted', reject)
    monkeypatch.setattr(managed, '_account', lambda: pytest.fail('Account changed before interpreter preflight'))
    with pytest.raises(ValueError, match='user-writable interpreter'):
        managed.install(bundle, layout, 'engine')
    assert not layout.root.exists() and not layout.plist.exists()


def test_preexisting_privileged_service_account_is_rejected(monkeypatch):
    monkeypatch.setitem(sys.modules, 'pwd', SimpleNamespace(getpwnam=lambda _: SimpleNamespace(
        pw_uid=0, pw_gid=444, pw_shell='/usr/bin/false', pw_dir='/var/empty')))
    monkeypatch.setitem(sys.modules, 'grp', SimpleNamespace(getgrnam=lambda _: SimpleNamespace(gr_gid=444)))
    monkeypatch.setattr(managed, 'command', lambda *_: pytest.fail('Existing account must not be modified'))
    with pytest.raises(ValueError, match='non-login account'):
        managed._account()


@pytest.fixture
def installation(tmp_path, monkeypatch):
    layout = managed.Installation(tmp_path / 'Application Support/SigmaRecon/AX206 Dashboard',
                                  tmp_path / 'LaunchDaemons/com.sigmarecon.ax206-dashboard.plist')
    layout.root.parent.mkdir(parents=True)
    layout.plist.parent.mkdir()
    bundle = tmp_path / 'bundle'
    (bundle / 'ax206_dashboard').mkdir(parents=True)
    (bundle / 'ax206_dashboard/macos_service.py').write_text('candidate')
    monkeypatch.setattr(managed, 'trusted', lambda _: None)
    monkeypatch.setattr(managed, '_supervisor_logs', lambda _: None)
    monkeypatch.setattr(managed, '_account', lambda: (444, 445))
    monkeypatch.setattr(managed.os, 'chown', lambda *_: None, raising=False)
    state = {'loaded': False, 'releases': 0, 'pid': 100, 'commands': [], 'fail_next': False}

    def release(layout, source):
        state['releases'] += 1
        ident = f'{state["releases"]:032x}'
        python = layout.runtime / 'releases' / ident / 'venv/bin/python'
        python.parent.mkdir(parents=True)
        python.write_text('fixture runtime')
        return ident, python

    def command(*args):
        state['commands'].append(args)
        if args[1] == 'bootout':
            state['loaded'] = False
        elif args[1] == 'bootstrap':
            state['loaded'] = True
            if state['fail_next']:
                state['fail_next'] = False
                raise OSError('simulated native activation failure')
            state['pid'] += 1
            write_json(layout.data / 'state/host-status.json', {'platform': 'darwin', 'uid': 444,
                       'pid': state['pid'], 'phase': 'running', 'started_utc': str(state['pid'])})
        return ''

    monkeypatch.setattr(managed, '_release', release)
    monkeypatch.setattr(managed, '_loaded', lambda: state['loaded'])
    monkeypatch.setattr(managed, 'command', command)
    monkeypatch.setattr(managed, 'macos_output', lambda _: _unlocked())
    managed.install(bundle, layout, 'engine')
    return layout, bundle, state


@contextmanager
def _unlocked():
    yield


def test_install_update_preserves_private_state_and_retains_previous_release(installation):
    layout, bundle, state = installation
    secret = layout.data / 'state/pairing/credential.json'
    secret.parent.mkdir()
    secret.write_text('private fixture')
    before = managed._manifest(layout)
    managed.start(layout)
    managed.update(bundle, layout)
    after = managed._manifest(layout)
    assert before['release'] != after['release'] and state['loaded']
    assert secret.read_text() == 'private fixture'
    assert (layout.runtime / 'releases' / before['release']).is_dir()
    assert plistlib.loads(layout.plist.read_bytes())['ProgramArguments'][0].find(after['release']) >= 0
    managed.uninstall(layout)
    assert not layout.plist.exists() and not state['loaded'] and secret.exists()
    assert (layout.root / 'output.lock').exists()


def test_failed_activation_restores_previous_runtime_without_touching_credentials(installation):
    layout, bundle, state = installation
    managed.start(layout)
    previous = managed._manifest(layout)
    config = (layout.data / 'config/service.json').read_bytes()
    state['fail_next'] = True
    with pytest.raises(OSError, match='simulated native activation'):
        managed.update(bundle, layout)
    assert managed._manifest(layout) == previous and state['loaded']
    assert (layout.data / 'config/service.json').read_bytes() == config


def test_metadata_write_failure_restores_job_even_during_partial_switch(installation, monkeypatch):
    layout, bundle, state = installation
    managed.start(layout)
    previous = managed._manifest(layout)
    write = managed.write_json
    failed = []

    def fail_once(path, data):
        if path.name == 'installation.json' and data['release'] != previous['release'] and not failed:
            failed.append(True)
            raise OSError('simulated metadata failure')
        return write(path, data)

    monkeypatch.setattr(managed, 'write_json', fail_once)
    with pytest.raises(OSError, match='metadata failure'):
        managed.update(bundle, layout)
    assert managed._manifest(layout) == previous and state['loaded']


def test_failed_plist_replace_preserves_previous_job_and_cleans_its_temporary_file(installation, monkeypatch):
    layout, _, _ = installation
    previous = layout.plist.read_bytes()
    original = managed.os.replace

    def failed(*_):
        raise OSError('simulated disk failure')

    monkeypatch.setattr(managed.os, 'replace', failed)
    with pytest.raises(OSError, match='disk failure'):
        managed._write_plist(layout, {'Label': 'candidate'})
    assert layout.plist.read_bytes() == previous
    assert not list(layout.plist.parent.glob('*.tmp'))
    monkeypatch.setattr(managed.os, 'replace', original)
    managed._write_plist(layout, plistlib.loads(previous))


def test_start_does_not_accept_a_host_report_from_another_uid(installation, monkeypatch):
    layout, _, state = installation
    original = managed.command

    def wrong_identity(*args):
        result = original(*args)
        if args[1] == 'bootstrap':
            status = layout.data / 'state/host-status.json'
            write_json(status, {**read_json(status), 'uid': 999})
        return result

    clock = iter([0, 0, 31])
    monkeypatch.setattr(managed, 'time', SimpleNamespace(monotonic=lambda: next(clock), sleep=lambda _: None))
    monkeypatch.setattr(managed, 'command', wrong_identity)
    with pytest.raises(TimeoutError, match='did not report'):
        managed.start(layout)


def test_modified_job_cannot_be_uninstalled_as_a_managed_job(installation):
    layout, _, state = installation
    data = plistlib.loads(layout.plist.read_bytes())
    data['UserName'] = 'root'
    layout.plist.write_bytes(plistlib.dumps(data))
    with pytest.raises(ValueError, match='differs'):
        managed.uninstall(layout)
    assert layout.plist.exists() and state['commands'] == []


def test_stop_waits_for_launchd_deregistration_even_if_lock_is_free(installation, monkeypatch):
    layout, _, state = installation
    sequence = iter([True, True, False])
    monkeypatch.setattr(managed, '_loaded', lambda: next(sequence))
    waits = []
    monkeypatch.setattr(managed, 'time', SimpleNamespace(monotonic=time.monotonic, sleep=lambda _: waits.append(True)))
    managed.stop(layout)
    assert len(waits) == 1
    assert state['commands'][0][1] == 'bootout'


def test_updates_do_not_start_previously_unloaded_jobs(installation):
    layout, bundle, state = installation
    managed.update(bundle, layout)
    assert not state['loaded'] and not state['commands']


def test_macos_wrapper_records_failure_and_releases_host_lock(tmp_path, monkeypatch):
    data = tmp_path / 'data'
    stage_import(data, data)
    config = data / 'config/service.json'
    write_json(config, {**read_json(config), 'role': 'engine'})
    held = []

    @contextmanager
    def lock(_):
        held.append(True)
        try:
            yield
        finally:
            held.pop()

    def failed(*args, **kwargs):
        args[2]()
        assert held and read_json(data / 'state/host-status.json')['phase'] == 'running'
        raise ValueError('provider failed')

    monkeypatch.setattr(macos_service, 'macos_output', lock)
    monkeypatch.setattr(macos_service, 'run_host', failed)
    monkeypatch.setattr(macos_service.os, 'getuid', lambda: 444, raising=False)
    with pytest.raises(ValueError, match='provider failed'):
        macos_service.run(config, Event())
    assert held == [] and read_json(data / 'state/host-status.json')['phase'] == 'failed'


def test_zero_panel_macos_wrapper_runs_shared_engine_and_stops_cleanly(tmp_path, monkeypatch):
    import socket
    data = tmp_path / 'data'
    stage_import(data, data)
    config = data / 'config/service.json'
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    write_json(config, {**read_json(config), 'role': 'engine', 'browser_port': port})
    write_json(data / 'state/plugins.json', {'weather': {'enabled': False}})
    monkeypatch.setattr(macos_service, 'macos_output', lambda _: _unlocked())
    monkeypatch.setattr(macos_service.os, 'getuid', lambda: 444, raising=False)
    stopped = Event()
    failures = []

    def run():
        try:
            macos_service.run(config, stopped)
        except BaseException as error:
            failures.append(error)

    thread = Thread(target=run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            state = managed._status_record(managed.Installation(tmp_path, tmp_path / 'job.plist'))
            if state and state['phase'] == 'running' or failures:
                break
            time.sleep(.05)
        assert not failures and state['phase'] == 'running'
        report = read_json(data / 'state/service-verification.json')
        assert report['saved_panels'] == 0 and report['browser']['state'] == 'listening'
    finally:
        stopped.set()
        thread.join(12)
    assert not thread.is_alive() and not failures
    assert read_json(data / 'state/host-status.json')['phase'] == 'stopped'


@pytest.mark.skipif(os.name != 'posix', reason='POSIX flock and O_NOFOLLOW')
def test_mac_lock_rejects_symlink_second_owner_and_releases_after_failure(tmp_path):
    path = tmp_path / 'lock'
    path.touch()
    with pytest.raises(ValueError):
        with macos_output(path):
            with pytest.raises(RuntimeError, match='already belongs'):
                with macos_output(path):
                    pytest.fail('A second output owner acquired the lock')
            raise ValueError('driver failed')
    with macos_output(path):
        pass
    link = tmp_path / 'link'
    link.symlink_to(path)
    with pytest.raises(OSError):
        with macos_output(link):
            pytest.fail('A linked lock was followed')


def test_candidate_bundle_has_assets_and_refuses_false_native_qualification(tmp_path):
    from tools.build_macos_service import build
    output = tmp_path / 'bundle'
    build(output)
    assert (output / 'install.py').is_file() and (output / 'qualify.py').is_file()
    assert (output / 'ax206_dashboard/studio_page.html').is_file()
    assert list((output / 'ax206_dashboard/fonts').glob('*.ttf'))
    assert not list(output.rglob('*.pyc'))
    assert plistlib.loads((output / 'launchd-reference.plist').read_bytes())['UserName'] != 'root'
    if sys.platform != 'darwin':
        result = subprocess.run([sys.executable, str(output / 'qualify.py'), 'running', '--report', str(output / 'report.json')],
                                capture_output=True, text=True)
        assert result.returncode == 2 and 'Native macOS' in result.stderr
        assert not (output / 'report.json').exists()


def test_native_boot_baseline_requires_changed_kernel_session_for_same_installation():
    from tools.qualify_macos_service import require_new_boot
    before = {'phase': 'running', 'agent_id': 'installation', 'host': {'platform': 'darwin'},
              'boot_session': '00000000-0000-0000-0000-000000000001'}
    current = {'agent_id': 'installation', 'boot_session': '00000000-0000-0000-0000-000000000002'}
    require_new_boot(before, current)


@pytest.mark.parametrize('change', [{}, {'boot_session': 'invalid'},
    {'boot_session': '00000000-0000-0000-0000-000000000002'}, {'agent_id': 'other-installation'}])
def test_missing_or_unrelated_boot_evidence_is_not_qualified(change):
    from tools.qualify_macos_service import require_new_boot
    before = {'phase': 'running', 'agent_id': 'installation', 'host': {'platform': 'darwin'},
              'boot_session': '00000000-0000-0000-0000-000000000001'}
    current = {'agent_id': 'installation', 'boot_session': '00000000-0000-0000-0000-000000000002'}
    baseline = {} if change == {} else {**before, **change}
    with pytest.raises(ValueError):
        require_new_boot(baseline, current)
