"""Rehearse migration and rollback using the S002.T001 fixture files."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import UUID

import pytest

from ax206_dashboard.canvas_library import CanvasLibrary
from ax206_dashboard.catalog import DisplayStore
from ax206_dashboard.compatibility import AGENT_IDENTITY_FILE, export_legacy_library, local_agent_id
from ax206_dashboard.compound import WidgetLibrary
from ax206_dashboard.mosaic import MosaicArrangement
from ax206_dashboard.session import SessionStore
from ax206_dashboard.settings import AppSettings


@pytest.fixture
def legacy_copy(tmp_path):
    fixtures = Path(__file__).with_name('fixtures') / 'legacy_studio'
    install = tmp_path / 'install'
    install.mkdir()
    library = tmp_path / 'library'
    store = SessionStore(library)
    store.path.parent.mkdir(parents=True)
    shutil.copyfile(fixtures / 'displays-v1.json', install / 'displays.json')
    shutil.copyfile(fixtures / 'last-session.json', store.path)
    return install, library, store


def test_cli_reopens_baseline_twice_and_preserves_legacy_files(legacy_copy, tmp_path):
    install, library, store = legacy_copy
    initial = store.load()
    original_files = [install / 'displays.json', store.path]
    originals = {path: path.read_bytes() for path in original_files}
    snapshots = []
    for index in range(2):
        output = tmp_path / f'migrated-{index}.json'
        run = subprocess.run(
            [sys.executable, '-m', 'ax206_dashboard', 'migrate-library',
             '--installation', str(install), '--library', str(library), '--output', str(output)],
            capture_output=True, text=True, check=False,
        )
        assert run.returncode == 0, run.stderr
        snapshots.append(json.loads(output.read_text(encoding='utf-8')))

    first, second = snapshots
    assert first == second
    assert (first['format'], first['version']) == ('ax206-agent-library', 2)
    agent_id = first['local_agent_id']
    assert UUID(agent_id).version == 4
    assert local_agent_id(install) == agent_id
    left, right = [panel['display_ref'] for panel in first['displays']]
    assert left == dict(version=1, agent_id=agent_id, driver='ax206', device_key='port:2:8.1')
    assert right == {**left, 'device_key': 'port:2:8.4'}

    session = first['session']
    assert session['target'] == {'name': 'Right', 'display_ref': right}
    assert session['widgets'][0]['label'] == 'SYSTEM B'
    pushed, = session['active']
    assert pushed['display']['display_ref'] == right
    assert pushed['widgets'][0]['label'] == 'SYSTEM A'
    mosaic = session['mosaic']
    assert mosaic['active']['widgets'][0]['label'] == 'SYSTEM A'
    assert mosaic['arrangement']['bezel_gap'] == 102
    assert [slot['display_ref'] for slot in mosaic['arrangement']['slots']] == [left, right]
    assert mosaic['active']['excluded'] == [{'name': 'Right', 'display_ref': right}]

    expected_source = dict(version=1, agent_id=agent_id, plugin_id='system-monitor', source_id='CPU LOAD %')
    for layout in (session['widgets'], pushed['widgets'], mosaic['active']['widgets']):
        compound, graph = layout
        cpu, status = compound['compound']['children']
        host, = status['compound']['children']
        assert cpu['source_ref'] == expected_source
        assert host['source_ref'] == {**expected_source, 'source_id': 'HOST NAME', 'plugin_id': 'basic'}
        assert graph['source_ref'] == {**expected_source, 'source_id': 'NET DOWN'}
        assert graph['secondary_source_ref'] == {**expected_source, 'source_id': 'NET UP'}

    assert {path: path.read_bytes() for path in original_files} == originals
    assert store.load() == initial
    assert [panel.key for panel in DisplayStore(install / 'displays.json').displays] == ['port:2:8.1', 'port:2:8.4']


def test_named_library_assets_preserve_legacy_unknowns_and_empty_mosaic_slots(legacy_copy, tmp_path):
    install, library, store = legacy_copy
    widgets = store.load()['widgets']
    widgets[1]['plugin'] = ''
    canvases = CanvasLibrary(library)
    canvas = canvases.save({'format': 'ax206-canvas', 'version': 1, 'name': 'Draft',
                            'size': [480, 320], 'widgets': widgets})
    compounds = WidgetLibrary(library)
    compound = compounds.save('System', widgets[0])
    settings_path = install / 'settings.json'
    arrangement = MosaicArrangement('3x1', ('Left', '', 'Removed'), bezel_gap=102)
    assert AppSettings(settings_path).save_mosaics([arrangement.record('Spare slot')]) is None

    paths = [canvas.path, compound.path, settings_path]
    originals = {path: path.read_bytes() for path in paths}
    output = tmp_path / 'snapshot.json'
    export_legacy_library(install, library, output)
    snapshot = json.loads(output.read_text(encoding='utf-8'))

    migrated_graph = snapshot['canvases'][canvas.path.name]['widgets'][1]
    assert migrated_graph['source_ref']['plugin_id'] is None
    assert migrated_graph['secondary_source_ref']['source_id'] == 'NET UP'
    saved_widget = snapshot['widgets'][compound.path.name]
    assert saved_widget['widget']['compound']['children'][0]['source_ref']['source_id'] == 'CPU LOAD %'
    slots = snapshot['mosaics'][0]['slots']
    assert slots[0]['display_ref']['device_key'] == 'port:2:8.1'
    assert slots[1] is None
    assert slots[2] == {'name': 'Removed', 'display_ref': None}
    assert {path: path.read_bytes() for path in paths} == originals


def test_concurrent_identity_initialization_and_invalid_state(tmp_path):
    with ThreadPoolExecutor(max_workers=4) as pool:
        identities = list(pool.map(local_agent_id, [tmp_path] * 8))
    assert len(set(identities)) == 1
    other = tmp_path / 'another-install'
    other.mkdir()
    assert local_agent_id(other) != identities[0]
    identity = tmp_path / AGENT_IDENTITY_FILE
    identity.write_text('{"version": 1, "agent_id": "wrong"}', encoding='utf-8')
    original = identity.read_bytes()
    with pytest.raises(ValueError, match='Invalid local agent identity'):
        local_agent_id(tmp_path)
    assert identity.read_bytes() == original


def test_export_preserves_existing_destination_and_rejects_ambiguous_catalog(legacy_copy, tmp_path):
    install, library, _store = legacy_copy
    output = tmp_path / 'snapshot.json'
    output.write_bytes(b'previous snapshot')
    with pytest.raises(FileExistsError):
        export_legacy_library(install, library, output)
    assert output.read_bytes() == b'previous snapshot'
    assert not list(tmp_path.glob('*.json.tmp'))

    catalog = install / 'displays.json'
    displays = json.loads(catalog.read_text(encoding='utf-8'))
    displays['displays'][1]['key'] = displays['displays'][0]['key']
    catalog.write_text(json.dumps(displays), encoding='utf-8')
    with pytest.raises(ValueError, match='duplicate names or device keys'):
        export_legacy_library(install, library, tmp_path / 'ambiguous.json')
    assert not (tmp_path / 'ambiguous.json').exists()
