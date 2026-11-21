"""Offline rollback and candidate integrity regressions; no live service is touched."""

from pathlib import Path
import shutil
import os
import subprocess
import sys

import pytest

from ax206_dashboard.assignments import Assignments, _empty
from ax206_dashboard.canvas_library import canvas_document
from ax206_dashboard.compatibility import local_agent_id
from ax206_dashboard.integrity import inventory, safe_name
from ax206_dashboard.release import check, record
from ax206_dashboard.service_backup import backup, restore
from ax206_dashboard.service_data import ServicePaths, read_json, stage_import, write_json
from ax206_dashboard.session import SessionStore


@pytest.fixture
def data(tmp_path):
    root = tmp_path / 'service'
    stage_import(root, root)
    # Include private trust state, separate draft/intent, and deliberately transient files.
    (root / 'config/tls.key').write_text('private test key')
    (root / 'config/tls.pem').write_text('test certificate')
    config = root / 'config/service.json'
    write_json(config, {**read_json(config), 'pairing': {
        'host': '127.0.0.1', 'port': 18765, 'certificate': str(root / 'config/tls.pem'),
        'key': str(root / 'config/tls.key')}})
    (root / 'library/layouts').mkdir(exist_ok=True)
    write_json(root / 'library/layouts/assignments.json', _empty(local_agent_id(root / 'state')))
    write_json(root / 'state/host-status.json', {'phase': 'stopped'})
    (root / 'logs/engine.log').write_text('not backup data')
    return root


def test_offline_restore_preserves_private_state_and_rebases_only_configuration(data, tmp_path):
    original = inventory(data)
    snapshot = backup(data, tmp_path / 'snapshot', offline=True)
    restored = restore(snapshot, tmp_path / 'restored', offline=True)
    assert inventory(data) == original
    assert local_agent_id(restored / 'state') == local_agent_id(data / 'state')
    assert not (restored / 'state/host-status.json').exists()
    assert not list((restored / 'logs').iterdir())
    paths = ServicePaths.load(restored / 'config/service.json')
    assert paths.state == restored / 'state'
    config = read_json(restored / 'config/service.json')
    assert config['pairing']['key'] == str(restored / 'config/tls.key')
    for tree in ('state', 'library'):
        for name, value in inventory(restored / tree).items():
            assert original[f'{tree}/{name}'] == value
    assert (restored / 'config/tls.key').read_bytes() == (data / 'config/tls.key').read_bytes()


def test_snapshot_requires_offline_and_fresh_destinations(data, tmp_path):
    with pytest.raises(ValueError, match='Stop every'):
        backup(data, tmp_path / 'snapshot')
    snapshot = backup(data, tmp_path / 'snapshot', offline=True)
    with pytest.raises(ValueError, match='never overwritten'):
        backup(data, snapshot, offline=True)
    with pytest.raises(ValueError, match='Stop every'):
        restore(snapshot, tmp_path / 'restored')
    with pytest.raises(ValueError, match='separate directory trees'):
        backup(data, data / 'state/nested-backup', offline=True)
    assert not (data / 'state/nested-backup').exists()
    with pytest.raises(ValueError, match='separate directory trees'):
        restore(snapshot, snapshot / 'nested-restore', offline=True)
    assert not (snapshot / 'nested-restore').exists()


@pytest.mark.parametrize('tamper', ['changed', 'extra', 'missing', 'traversal', 'future', 'other-os'])
def test_damaged_backup_is_rejected_before_creating_destination(data, tmp_path, tamper):
    snapshot = backup(data, tmp_path / 'snapshot', offline=True)
    manifest = read_json(snapshot / 'backup.json')
    if tamper == 'changed':
        (snapshot / 'config/tls.key').write_text('changed')
    elif tamper == 'extra':
        (snapshot / 'unexpected').write_text('extra')
    elif tamper == 'missing':
        (snapshot / 'config/tls.key').unlink()
    elif tamper == 'traversal':
        manifest['files']['../escape'] = next(iter(manifest['files'].values()))
    elif tamper == 'future':
        manifest['version'] = 2
    else:
        manifest['system'] = 'Other OS'
    write_json(snapshot / 'backup.json', manifest)
    with pytest.raises(ValueError):
        restore(snapshot, tmp_path / 'restored', offline=True)
    assert not (tmp_path / 'restored').exists()


def test_backup_rejects_external_tls_and_source_changes(data, tmp_path, monkeypatch):
    config = data / 'config/service.json'
    raw = read_json(config)
    raw['pairing']['key'] = str(tmp_path / 'external.key')
    write_json(config, raw)
    with pytest.raises(ValueError, match='Move listener'):
        backup(data, tmp_path / 'bad', offline=True)
    raw['pairing']['key'] = str(data / 'config/tls.key')
    write_json(config, raw)
    original = shutil.copyfile
    def changing(source, destination):
        result = original(source, destination)
        if Path(source).name == 'tls.key':
            Path(source).write_text('changed while copying')
        return result
    monkeypatch.setattr(shutil, 'copyfile', changing)
    with pytest.raises(ValueError, match='Source changed'):
        backup(data, tmp_path / 'partial', offline=True)
    assert not (tmp_path / 'partial/backup.json').exists()


@pytest.mark.parametrize('name', ['../x', '/absolute', 'a\\b', 'a:stream', 'CON.txt', 'a/../x', 'x.', 'x '])
def test_nonportable_inventory_names_are_rejected(name):
    with pytest.raises(ValueError):
        safe_name(name)


def test_inventory_limits_are_enforced(tmp_path, monkeypatch):
    import ax206_dashboard.integrity as integrity
    (tmp_path / 'payload').write_bytes(b'123456789')
    monkeypatch.setattr(integrity, 'MAX_BYTES', 8)
    with pytest.raises(ValueError, match='size limit'):
        integrity.inventory(tmp_path)


@pytest.mark.skipif(os.name == 'nt', reason='POSIX link and case-sensitive filesystem fixture')
def test_inventory_rejects_links_and_case_collisions(tmp_path):
    (tmp_path / 'one').write_text('first')
    (tmp_path / 'link').symlink_to(tmp_path / 'one')
    with pytest.raises(ValueError, match='Links'):
        inventory(tmp_path)
    (tmp_path / 'link').unlink()
    (tmp_path / 'ONE').write_text('second')
    with pytest.raises(ValueError, match='collision'):
        inventory(tmp_path)


def test_release_manifest_rejects_changed_and_unlisted_files(tmp_path):
    output = tmp_path / 'package'
    output.mkdir()
    (output / 'app.py').write_text('candidate')
    record(output, Path(__file__).resolve().parents[1], 'test-source')
    assert check(output)['contracts']['agent_protocol'] == 1
    (output / 'app.py').write_text('modified')
    with pytest.raises(ValueError, match='mismatch'):
        check(output)
    (output / 'app.py').write_text('candidate')
    (output / 'extra').write_text('extra')
    with pytest.raises(ValueError, match='mismatch'):
        check(output)


def test_candidate_runs_tls_upgrade_and_rollback_in_separate_processes(tmp_path):
    source = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, '-B', str(source / 'tools/verify_compatibility.py'),
                             '--output', str(tmp_path / 'evidence')],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    report = read_json(tmp_path / 'evidence/report.json')
    assert len(report['results']) == 1 and report['results'][0]['result'] == 'passed'
    assert len(report['data_results']) == 2


@pytest.mark.parametrize('version', [True, 1.0, 2, None])
def test_runnable_schema_versions_are_strict_integers(data, version):
    state = _empty(local_agent_id(data / 'state'))
    state['version'] = version
    with pytest.raises(ValueError):
        Assignments(None, state['agent_id'])._validate(state)
    session = SessionStore(data / 'library')
    write_json(session.path, {'version': version, 'widgets': [], 'zoom': 100})
    with pytest.raises(ValueError):
        session.load()
    with pytest.raises(ValueError):
        canvas_document({'format': 'ax206-canvas', 'version': version,
                         'name': 'Valid', 'size': [480, 320], 'widgets': []})
