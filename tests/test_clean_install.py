"""Clean-installer probes may run only in the marked disposable environments."""

from pathlib import Path
from xml.etree import ElementTree as ET
import importlib
import os
import stat
import sys

import pytest

from tools.prepare_clean_windows_sandbox import configuration
from tools.verify_clean_linux import guard_guest as linux_guard


def test_clean_probe_accepts_real_browser_session_created_response():
    from secrets import token_urlsafe
    from ax206_dashboard.studio_http import StudioServer
    from tools.verify_clean_linux import browser_call
    code = token_urlsafe(32)
    server = StudioServer(None, code, 0)
    try:
        token = browser_call(server.host, 'session', {'access_code': code})['token']
        server.authorize('Bearer ' + token)
        with pytest.raises(ValueError, match='HTTP 401'):
            browser_call(server.host, 'session', {'access_code': token_urlsafe(32)})
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(sys.platform != 'linux', reason='POSIX runtime ownership and symlinks')
def test_linux_runtime_protects_windows_modes_without_changing_link_targets(tmp_path, monkeypatch):
    from tools.install_linux_service import protect_runtime
    runtime = tmp_path / 'runtime'
    package = runtime / 'site/app'
    package.mkdir(parents=True)
    code = package / 'main.py'
    code.write_text('print("hello")')
    launcher = runtime / 'launcher'
    launcher.write_text('#!/bin/sh\n')
    launcher.chmod(0o777)
    resource = package / 'resource.json'
    resource.write_text('{}')
    resource.chmod(0o666)
    for path in (runtime, runtime / 'site', package, code):
        path.chmod(0o777)
    external = tmp_path / 'system-python'
    external.write_text('untouched')
    external.chmod(0o711)
    (runtime / 'python').symlink_to(external)
    (runtime / 'lib64').symlink_to('site', target_is_directory=True)
    owners = []
    monkeypatch.setattr(os, 'chown', lambda path, uid, gid, **kw: owners.append((path, uid, gid, kw)))
    protect_runtime(runtime)
    assert all(stat.S_IMODE(path.stat().st_mode) == 0o755 for path in (runtime, package, code, launcher))
    assert stat.S_IMODE(resource.stat().st_mode) == 0o644
    assert external.read_text() == 'untouched' and stat.S_IMODE(external.stat().st_mode) == 0o711
    assert (runtime / 'python').is_symlink() and (runtime / 'lib64').is_symlink()
    assert len(owners) == 8 and all(row[1:] == (0, 0, {'follow_symlinks': False}) for row in owners)


def test_sandbox_maps_only_explicit_input_and_output_with_network_and_sharing_disabled(tmp_path):
    root = ET.fromstring(configuration(tmp_path / 'input & assets', tmp_path / 'output'))
    assert root.findtext('Networking') == 'Disable'
    assert root.findtext('vGPU') == 'Disable'
    for name in ('AudioInput', 'VideoInput', 'PrinterRedirection', 'ClipboardRedirection'):
        assert root.findtext(name) == 'Disable'
    folders = root.findall('MappedFolders/MappedFolder')
    assert len(folders) == 2
    assert folders[0].findtext('ReadOnly') == 'true' and folders[1].findtext('ReadOnly') == 'false'
    assert folders[0].findtext('HostFolder') == str((tmp_path / 'input & assets').absolute())
    assert root.findtext('LogonCommand/Command') == r'cmd.exe /c C:\S006Input\start.cmd'


@pytest.mark.parametrize('change', ['host', 'wrong-container', 'existing-installation', 'missing-marker'])
def test_linux_guard_refuses_host_or_existing_installation(change):
    marker = {'purpose': 'ax206-s006-clean-nspawn', 'nonce': 'test', 'machine': 'clean-guest', 'host_name': 'host'}
    hostname, virtualization, installed = 'clean-guest', 'systemd-nspawn', False
    if change == 'host': hostname = 'host'
    if change == 'wrong-container': virtualization = 'wsl'
    if change == 'existing-installation': installed = True
    if change == 'missing-marker': marker['purpose'] = ''
    with pytest.raises(ValueError, match='host installation refused'):
        linux_guard(marker, hostname, virtualization, installed=installed)


@pytest.mark.parametrize('change', ['host', 'wrong-user', 'not-admin', 'registered', 'payload', 'data'])
def test_windows_guard_refuses_workstation_and_existing_installations(tmp_path, monkeypatch, change):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'tools'))
    guard = importlib.import_module('verify_clean_windows').guard_guest
    marker = {'purpose': 'ax206-s006-clean-sandbox', 'nonce': 'test', 'host_name': 'host'}
    hostname, username = 'guest', 'WDAGUtilityAccount'
    flags = {'administrator': True, 'registered': False, 'payload_exists': False, 'data_exists': False}
    if change == 'host': hostname = 'host'
    if change == 'wrong-user': username = 'developer'
    if change == 'not-admin': flags['administrator'] = False
    if change == 'registered': flags['registered'] = True
    if change == 'payload': flags['payload_exists'] = True
    if change == 'data': flags['data_exists'] = True
    with pytest.raises(ValueError, match='host installation refused'):
        guard(marker, hostname, username, **flags)


def test_marked_empty_guests_pass_guards(monkeypatch):
    linux_guard({'purpose': 'ax206-s006-clean-nspawn', 'nonce': 'test', 'machine': 'guest', 'host_name': 'host'},
                'guest', 'systemd-nspawn', installed=False)
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'tools'))
    importlib.import_module('verify_clean_windows').guard_guest(
        {'purpose': 'ax206-s006-clean-sandbox', 'nonce': 'test', 'host_name': 'host'},
        'guest', 'WDAGUtilityAccount', administrator=True, registered=False, payload_exists=False, data_exists=False)
