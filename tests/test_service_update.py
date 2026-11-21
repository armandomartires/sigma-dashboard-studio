"""Update failures must restore the previous runtime and exact private state."""

from pathlib import Path
import subprocess
import sys

import pytest

from ax206_dashboard.service_backup import _files
from ax206_dashboard.service_data import read_json, stage_import, write_json
from ax206_dashboard.service_update import Update, maintenance_lock


class Backend:
    platform = 'fixture'

    def __init__(self, root, *, running=True, failure=None):
        self.data = root / 'data'
        stage_import(self.data, self.data)
        self.runtime = root / 'runtime'
        self.runtime.mkdir()
        (self.runtime / 'build').write_text('previous')
        self.history, self.runtime_history = root / 'history', root / 'runtime-history'
        self.active, self.failure, self.stops = running, failure, 0

    def guard(self, **kwargs):
        pass

    def secure(self, path, *, new=False):
        path.mkdir(parents=True, exist_ok=not new)

    def running(self):
        return self.active

    def fail(self, phase):
        if self.failure == phase:
            self.failure = None
            (self.data / 'state/introduced.json').write_text('{}')
            (self.data / 'state/plugins.json').write_text('{"changed":true}')
            raise ValueError('injected ' + phase)

    def stop(self):
        self.stops += 1
        if self.failure == 'stop':
            raise ValueError('stop refused')
        self.active = False

    def start(self):
        self.active = True
        self.fail('start')

    def ready(self, identity):
        assert read_json(self.data / 'state/agent-identity.json') == identity
        self.fail('ready')

    def permissions(self):
        self.fail('permissions')

    def prepare(self, package, workspace, wheelhouse):
        if self.failure == 'prepare':
            raise ValueError('invalid candidate')
        (workspace / 'candidate').mkdir()
        (workspace / 'candidate/build').write_text('candidate')
        return {'source_commit': 'fixture'}

    def promote(self, workspace):
        self.runtime.rename(workspace / 'previous')
        self.fail('promote')
        (workspace / 'candidate').rename(self.runtime)

    def restore_runtime(self, workspace):
        if (workspace / 'previous').exists():
            if self.runtime.exists():
                self.runtime.rename(workspace / 'failed')
            (workspace / 'previous').rename(self.runtime)


@pytest.mark.parametrize('running', [True, False])
def test_upgrade_and_explicit_rollback_retain_identity_data_and_running_policy(tmp_path, running):
    backend = Backend(tmp_path, running=running)
    baseline = _files(backend.data)
    update = Update(backend)
    update.upgrade(tmp_path / 'package')
    assert update.record['phase'] == 'committed' and backend.active == running
    assert (backend.runtime / 'build').read_text() == 'candidate'
    assert (update.runtime / 'previous/build').read_text() == 'previous'
    assert _files(backend.data) == baseline
    with pytest.raises(ValueError, match='--restore-snapshot'):
        Update(backend, update.identifier).rollback()
    Update(backend, update.identifier).rollback(restore_snapshot=True)
    assert (backend.runtime / 'build').read_text() == 'previous'
    assert _files(backend.data) == baseline and backend.active == running
    stops = backend.stops
    Update(backend, update.identifier).rollback()
    assert backend.stops == stops  # Repeating a completed recovery is harmless.


@pytest.mark.parametrize('phase', ['promote', 'permissions', 'start', 'ready'])
def test_failure_restores_runtime_and_removes_introduced_private_state(tmp_path, phase):
    backend = Backend(tmp_path, failure=phase)
    baseline = _files(backend.data)
    update = Update(backend)
    with pytest.raises(ValueError, match='injected'):
        update.upgrade(tmp_path / 'package')
    assert update.record['phase'] == 'rolled-back' and backend.active
    assert (backend.runtime / 'build').read_text() == 'previous'
    assert _files(backend.data) == baseline
    assert not (backend.data / 'state/introduced.json').exists()


@pytest.mark.parametrize('phase', ['prepare', 'stop'])
def test_preparation_or_stop_refusal_never_replaces_runtime(tmp_path, phase):
    backend = Backend(tmp_path, failure=phase)
    baseline = _files(backend.data)
    update = Update(backend)
    with pytest.raises(ValueError):
        update.upgrade(tmp_path / 'package')
    assert update.record['phase'] == 'refused'
    assert backend.active and _files(backend.data) == baseline
    assert (backend.runtime / 'build').read_text() == 'previous'
    assert not (update.runtime / 'previous').exists()


def test_corrupt_snapshot_is_refused_before_stopping_committed_service(tmp_path):
    backend = Backend(tmp_path)
    update = Update(backend)
    update.upgrade(tmp_path)
    (update.directory / 'snapshot/state/plugins.json').write_text('corrupt')
    stops = backend.stops
    with pytest.raises(ValueError, match='inventory mismatch'):
        Update(backend, update.identifier).rollback(restore_snapshot=True)
    assert backend.active and backend.stops == stops
    assert (backend.runtime / 'build').read_text() == 'candidate'


def test_pending_foreign_and_stale_transactions_are_refused(tmp_path):
    backend = Backend(tmp_path)
    first = Update(backend)
    first.upgrade(tmp_path)
    second = Update(backend)
    second.upgrade(tmp_path)
    with pytest.raises(ValueError, match='newer transaction'):
        Update(backend, first.identifier).rollback(restore_snapshot=True)
    write_json(second.journal, {**second.record, 'phase': 'recovery-required'})
    with pytest.raises(ValueError, match='pending transaction'):
        Update(backend).upgrade(tmp_path)
    write_json(second.journal, {**second.record, 'data': str(tmp_path / 'foreign')})
    with pytest.raises(ValueError, match='managed installation'):
        Update(backend, second.identifier).rollback(restore_snapshot=True)


def test_snapshot_failure_restarts_original_without_moving_runtime(tmp_path, monkeypatch):
    import ax206_dashboard.service_update as module
    backend = Backend(tmp_path)
    monkeypatch.setattr(module, 'backup', lambda *a, **k: (_ for _ in ()).throw(OSError('snapshot failed')))
    update = Update(backend)
    with pytest.raises(OSError, match='snapshot failed'):
        update.upgrade(tmp_path)
    assert backend.active and update.record['phase'] == 'rolled-back'
    assert (backend.runtime / 'build').read_text() == 'previous'


def test_recovery_retries_after_interrupted_data_directory_swap(tmp_path, monkeypatch):
    backend = Backend(tmp_path, failure='ready')
    baseline = _files(backend.data)
    update = Update(backend)
    rename = Path.rename
    failed = False
    def interrupt(path, target):
        nonlocal failed
        if not failed and 'restore-' in str(path) and path.name == 'state':
            failed = True
            raise OSError('interrupted restore')
        return rename(path, target)
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'rename', interrupt)
        with pytest.raises(RuntimeError, match='recovery required'):
            update.upgrade(tmp_path)
    assert update.record['phase'] == 'recovery-required' and not backend.active
    Update(backend, update.identifier).rollback()
    assert backend.active and _files(backend.data) == baseline
    assert (backend.runtime / 'build').read_text() == 'previous'


def test_maintenance_lock_excludes_another_update(tmp_path):
    with maintenance_lock(tmp_path / 'maintenance.lock'):
        with pytest.raises(OSError):
            with maintenance_lock(tmp_path / 'maintenance.lock'):
                pytest.fail('Concurrent update acquired the maintenance lock')


@pytest.mark.parametrize('change', ['host', 'container', 'registered', 'marker'])
def test_extended_role_probe_refuses_existing_host_registration(change):
    from tools.verify_linux_update_roles import guard_guest
    record = {'purpose': 'ax206-s006-clean-nspawn', 'nonce': 'test', 'machine': 'guest', 'host_name': 'host'}
    hostname, container, registered = 'guest', 'systemd-nspawn', False
    if change == 'host': hostname = 'host'
    if change == 'container': container = 'wsl'
    if change == 'registered': registered = True
    if change == 'marker': record['nonce'] = ''
    with pytest.raises(ValueError, match='marked retained disposable guest'):
        guard_guest(record, hostname, container, registered=registered)


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux systemd management')
@pytest.mark.parametrize('loaded,active,allowed', [('loaded', 'inactive', True),
                                                  ('not-found', 'inactive', False),
                                                  ('loaded', 'failed', False)])
def test_linux_start_handles_collected_inactive_unit_but_keeps_reset_failures(monkeypatch, loaded, active, allowed):
    import ax206_dashboard.linux_update as module
    backend = module.LinuxUpdate()
    monkeypatch.setattr(backend, 'field', lambda name: {'LoadState': loaded, 'ActiveState': active}[name])
    reset = subprocess.CompletedProcess(['systemctl', 'reset-failed'], 1, '', 'unit not loaded')
    calls = []
    def run(arguments, **kwargs):
        calls.append(arguments)
        result = reset if arguments[1] == 'reset-failed' else subprocess.CompletedProcess(arguments, 0, '', '')
        if kwargs.get('check'):
            result.check_returncode()
        return result
    monkeypatch.setattr(module.subprocess, 'run', run)
    if allowed:
        backend.start()
        assert calls[-1] == ['systemctl', 'start', 'ax206-dashboard']
    else:
        with pytest.raises(subprocess.CalledProcessError):
            backend.start()
        assert ['systemctl', 'start', 'ax206-dashboard'] not in calls
