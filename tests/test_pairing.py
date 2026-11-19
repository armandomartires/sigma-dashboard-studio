"""Real TLS and durable enrollment contracts; no physical panels are touched."""

from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
from pathlib import Path
from secrets import token_urlsafe
import shutil
import socket
import ssl
import subprocess
from uuid import uuid4

import pytest

from ax206_dashboard.agent_manage import pair, connect
from ax206_dashboard.agent_transport import AgentClient, AgentServer, PREFIX, service_listener
from ax206_dashboard.compatibility import local_agent_id
from ax206_dashboard.pairing import PairingAuthority
from ax206_dashboard.service_data import read_json, write_json
from ax206_dashboard.studio_api import StudioError
from ax206_dashboard.studio_http import StudioServer


@pytest.fixture(scope='module')
def certificate(tmp_path_factory):
    directory = tmp_path_factory.mktemp('agent-tls')
    openssl = shutil.which('openssl')
    if openssl is None:
        candidate = Path('C:/Program Files/Git/usr/bin/openssl.exe')
        if candidate.is_file():
            openssl = str(candidate)
    if openssl is None:
        pytest.skip('TLS integration tests require openssl to generate temporary certificates.')
    cert, key = directory / 'cert.pem', directory / 'key.pem'
    subprocess.run([openssl, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(key),
                    '-out', str(cert), '-days', '2', '-subj', '/CN=localhost',
                    '-addext', 'subjectAltName=DNS:localhost'],
                   check=True, capture_output=True, timeout=15)
    return cert, key


@pytest.fixture
def authority(tmp_path):
    return PairingAuthority(tmp_path, str(uuid4()))


def enrollment(authority, **overrides):
    return {'agent_id': str(uuid4()), 'hostname': 'same-hostname', 'versions': [1],
            'credential': token_urlsafe(32), 'invitation': authority.invite()['invitation'], **overrides}


def test_same_hostname_restart_revocation_and_session_fencing(authority, tmp_path):
    first, second = enrollment(authority), enrollment(authority)
    for body in (first, second):
        authority.enroll(body)
    assert first['agent_id'] != second['agent_id']
    assert len(authority.inventory()) == 2
    assert [item['hostname'] for item in authority.inventory()] == ['same-hostname'] * 2
    old = authority.connect(first)
    new = authority.connect(first)
    with pytest.raises(StudioError, match='Reconnect'):
        authority.heartbeat(first, old['session'])
    authority.heartbeat(first, new['session'])
    authority.revoke(first['agent_id'])
    with pytest.raises(StudioError):
        authority.heartbeat(first, new['session'])
    with pytest.raises(StudioError):
        authority.connect(first)
    restarted = PairingAuthority(tmp_path, authority.engine_id)
    with pytest.raises(StudioError):
        restarted.connect(first)
    assert restarted.connect(second)['agent_id'] == second['agent_id']
    assert first['credential'] not in restarted.path.read_text()
    assert 'session' not in restarted.path.read_text()


def test_expiry_replay_version_and_atomic_failure(authority, monkeypatch):
    now = [10]
    authority.clock = lambda: now[0]
    expired = enrollment(authority)
    now[0] = 311
    with pytest.raises(StudioError, match='expired'):
        authority.enroll(expired)
    body = enrollment(authority, versions=[99])
    with pytest.raises(StudioError, match='version 1'):
        authority.enroll(body)
    body['versions'] = [1]
    original = authority._save
    monkeypatch.setattr(authority, '_save', lambda _: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError):
        authority.enroll(body)
    assert authority.inventory() == []
    monkeypatch.setattr(authority, '_save', original)
    authority.enroll(body)  # Failed storage did not consume the invitation.
    with pytest.raises(StudioError):
        authority.enroll({**body, 'agent_id': str(uuid4())})
    session = authority.connect(body)
    now[0] += 91
    with pytest.raises(StudioError):
        authority.heartbeat(body, session['session'])


@pytest.mark.parametrize('versions', [None, [], [True], '1', [2], list(range(9))])
def test_negotiation_rejects_unsupported_versions(authority, versions):
    with pytest.raises(StudioError) as error:
        authority.enroll(enrollment(authority, versions=versions))
    assert error.value.code == 'unsupported_protocol'


def test_real_tls_pair_two_agents_and_revoke(authority, certificate, tmp_path):
    cert, key = certificate
    server = AgentServer(authority, '127.0.0.1', 0, cert, key)
    endpoint = f'https://localhost:{server.server_port}'
    clients = []
    idle = socket.create_connection(('127.0.0.1', server.server_port), timeout=3)
    try:
        for index in range(2):
            installation = tmp_path / f'agent-{index}'
            installation.mkdir()
            invitation = tmp_path / f'invitation-{index}.json'
            write_json(invitation, {**authority.invite(), 'endpoint': endpoint, 'ca_pem': cert.read_text()})
            enrolled = pair(installation, invitation)
            assert enrolled['agent_id'] == local_agent_id(installation)
            clients.append((installation, enrolled['agent_id']))
            assert connect(installation, once=True)['permissions'] == ['connect']
        authority.revoke(clients[0][1])
        with pytest.raises(StudioError, match='credential'):
            connect(clients[0][0], once=True)
        connect(clients[1][0], once=True)
        saved = read_json(clients[1][0] / 'pairing' / 'credential.json')
        assert 'invitation' not in saved
        bad_host = AgentClient(f'https://127.0.0.1:{server.server_port}', cert.read_text(), authority.engine_id)
        with pytest.raises(ssl.SSLCertVerificationError):
            bad_host.call('connect', {})
        untrusted = HTTPSConnection('localhost', server.server_port, timeout=3)
        try:
            with pytest.raises(ssl.SSLCertVerificationError):
                untrusted.request('POST', PREFIX + 'connect', '{}')
        finally:
            untrusted.close()
        # Plain HTTP is never an enrollment path.
        plain = HTTPConnection('localhost', server.server_port, timeout=3)
        try:
            with pytest.raises((OSError, HTTPException)):
                plain.request('POST', PREFIX + 'enroll', '{}')
                plain.getresponse()
        finally:
            plain.close()
    finally:
        idle.close()
        server.close()


def test_operator_authority_is_separate(authority, certificate):
    cert, key = certificate
    agent_server = AgentServer(authority, '127.0.0.1', 0, cert, key)
    access = token_urlsafe(32)
    studio = StudioServer(None, access, 0, pairing=authority)
    client = AgentClient(f'https://localhost:{agent_server.server_port}', cert.read_text(), authority.engine_id)

    def operator(resource, body=None, token=None):
        connection = HTTPConnection('127.0.0.1', studio.server_port, timeout=3)
        try:
            headers = {'Content-Type': 'application/json', 'Origin': studio.origin}
            if token:
                headers['Authorization'] = 'Bearer ' + token
            connection.request('POST' if body is not None else 'GET', '/api/v1/' + resource,
                               json.dumps(body) if body is not None else None, headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()
    try:
        assert operator('agent-invitations', {})[0] == 401
        token = operator('session', {'access_code': access})[1]['token']
        status, invite = operator('agent-invitations', {}, token)
        assert status == 201
        body = enrollment(authority, invitation=invite['invitation'])
        client.call('enroll', body)
        session = client.call('connect', body)['session']
        assert operator('agent-invitations', {}, session)[0] == 401
        assert operator('agent-invitations', {}, body['credential'])[0] == 401
        with pytest.raises(StudioError) as error:
            client.call('agent-revoke', {'agent_id': body['agent_id']}, session)
        assert error.value.status == 404
        with pytest.raises(StudioError):
            client.call('connect', {**body, 'credential': access})
        assert operator('agent-revoke', {'agent_id': body['agent_id']}, token)[0] == 200
        with pytest.raises(StudioError):
            client.call('heartbeat', body, session)
        assert operator('agents', token=token)[1]['agents'][0]['revoked']
    finally:
        studio.close()
        agent_server.close()


def test_service_listener_is_opt_in_and_rejects_bad_config(tmp_path):
    assert service_listener(tmp_path, str(uuid4()), None) is None
    with pytest.raises(ValueError):
        service_listener(tmp_path, str(uuid4()), {'host': '0.0.0.0', 'port': 80})


def test_service_startup_wires_pairing_to_operator(tmp_path, certificate):
    import socket
    from types import SimpleNamespace
    from ax206_dashboard.service_data import stage_import
    from ax206_dashboard.service_manage import _pairing_action
    from test_studio_api import service

    output = tmp_path / 'service'
    stage_import(output, output)
    cert, key = certificate
    config = output / 'config' / 'service.json'
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        agent_port = probe.getsockname()[1]
    pairing = {'host': '127.0.0.1', 'port': agent_port, 'certificate': str(cert), 'key': str(key)}
    write_json(config, {**read_json(config), 'browser_port': port, 'pairing': pairing})
    with service((output, config, port)) as (browser, code, _attached, _devices):
        browser.unlock(code)
        invitation_directory = tmp_path / 'invitation-package'
        _pairing_action(SimpleNamespace(action='agent-invite', endpoint=f'https://localhost:{agent_port}',
                                       ca=cert, invitation_directory=invitation_directory), output, config)
        invitation = read_json(invitation_directory / 'invitation.json')
        authority_id = invitation['engine_id']
        client = AgentClient(f'https://localhost:{agent_port}', cert.read_text(), authority_id)
        body = {'agent_id': str(uuid4()), 'hostname': 'service-peer', 'versions': [1],
                'invitation': invitation['invitation'], 'credential': token_urlsafe(32)}
        client.call('enroll', body)
        client.call('connect', body)
        assert browser.get('agents')['agents'][0]['connected']
    # Revocation and enrollment state belong to the service state, not the browser.
    with service((output, config, port)) as (browser, code, _attached, _devices):
        browser.unlock(code)
        assert not browser.get('agents')['agents'][0]['connected']
        client.call('connect', body)
        status, _ = browser.call('/api/v1/agent-revoke', 'POST', {'agent_id': body['agent_id']})
        assert status == 200
        with pytest.raises(StudioError):
            client.call('connect', body)


def test_revocation_storage_failure_keeps_current_authority(authority, monkeypatch):
    body = enrollment(authority)
    authority.enroll(body)
    session = authority.connect(body)
    monkeypatch.setattr(authority, '_save', lambda _: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError):
        authority.revoke(body['agent_id'])
    assert authority.inventory()[0]['revoked'] is False
    authority.heartbeat(body, session['session'])


def test_repair_requires_revocation_and_rotates_credential(authority):
    first = enrollment(authority)
    authority.enroll(first)
    replacement = enrollment(authority, agent_id=first['agent_id'])
    with pytest.raises(StudioError) as error:
        authority.enroll(replacement)
    assert error.value.code == 'already_paired'
    authority.revoke(first['agent_id'])
    authority.enroll(replacement)
    with pytest.raises(StudioError):
        authority.connect(first)
    authority.connect(replacement)


def test_service_credentials_grant_dedicated_sid(tmp_path, monkeypatch):
    import os
    from types import SimpleNamespace
    from ax206_dashboard.pairing import private_directory

    if os.name != 'nt':
        pytest.skip('Windows service ACL contract.')
    commands = []
    permissions = []

    def run(command, **_kwargs):
        commands.append(command)
        return SimpleNamespace(stdout='"nt authority\\local service","S-1-5-19"')

    monkeypatch.setattr(subprocess, 'run', run)
    monkeypatch.setattr('ax206_dashboard.pairing._windows_private',
                        lambda path, owner: permissions.append(owner))
    private_directory(tmp_path / 'private')
    assert permissions == ['NT SERVICE\\AX206DashboardEngine']


def test_closed_authority_rejects_late_enrollment(authority):
    body = enrollment(authority)
    authority.close()
    with pytest.raises(StudioError) as error:
        authority.enroll(body)
    assert error.value.status == 503
    assert authority.inventory() == []


def test_invalid_registry_identity_is_a_configuration_error(tmp_path):
    directory = tmp_path / 'pairing'
    directory.mkdir()
    write_json(directory / 'agents.json', {'version': 1, 'agents': {'broken': {}}})
    with pytest.raises(ValueError, match='identity'):
        PairingAuthority(tmp_path, str(uuid4()))


def test_simultaneous_pair_does_not_overwrite_credentials(authority, certificate, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from ax206_dashboard import agent_manage

    cert, key = certificate
    server = AgentServer(authority, '127.0.0.1', 0, cert, key)
    installation = tmp_path / 'client'
    installation.mkdir()
    invitation = tmp_path / 'invite.json'
    write_json(invitation, {**authority.invite(), 'endpoint': f'https://localhost:{server.server_port}',
                            'ca_pem': cert.read_text()})
    barrier = Barrier(2)
    save = agent_manage._write_new_json

    def simultaneous(path, record):
        barrier.wait(timeout=5)
        return save(path, record)

    monkeypatch.setattr(agent_manage, '_write_new_json', simultaneous)
    try:
        with ThreadPoolExecutor(2) as pool:
            attempts = [pool.submit(pair, installation, invitation) for _ in range(2)]
            results = []
            for attempt in attempts:
                try:
                    results.append(attempt.result())
                except FileExistsError:
                    results.append(None)
        assert sum(result is not None for result in results) == 1
        connect(installation, once=True)
    finally:
        server.close()


def test_private_directory_removes_explicit_everyone_grants(tmp_path):
    import os
    from ax206_dashboard.pairing import private_directory

    if os.name != 'nt':
        pytest.skip('Windows DACL integration.')
    directory = private_directory(tmp_path / 'private')
    credential = directory / 'credential.json'
    credential.write_text('{}')
    system = Path(os.environ['SystemRoot']) / 'System32'
    for path in (directory, credential):
        subprocess.run([str(system / 'icacls.exe'), str(path), '/grant', '*S-1-1-0:R'],
                       check=True, capture_output=True)
    private_directory(directory)
    for path in (directory, credential):
        import ctypes as ct
        from ctypes import wintypes as wt

        api = ct.WinDLL('advapi32', use_last_error=True)
        api.GetFileSecurityW.argtypes = (wt.LPCWSTR, wt.DWORD, wt.LPVOID, wt.DWORD, ct.POINTER(wt.DWORD))
        size = wt.DWORD()
        api.GetFileSecurityW(str(path), 4, None, 0, ct.byref(size))
        buffer = ct.create_string_buffer(size.value)
        assert api.GetFileSecurityW(str(path), 4, buffer, size.value, ct.byref(size))
        text = wt.LPWSTR()
        api.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = (
            wt.LPVOID, wt.DWORD, wt.DWORD, ct.POINTER(wt.LPWSTR), ct.POINTER(wt.DWORD))
        assert api.ConvertSecurityDescriptorToStringSecurityDescriptorW(buffer, 1, 4, ct.byref(text), None)
        try:
            assert ';;;WD)' not in text.value
            assert ';RC;;;OW)' in text.value
        finally:
            kernel = ct.WinDLL('kernel32')
            kernel.LocalFree.argtypes = (wt.LPVOID,)
            kernel.LocalFree(ct.cast(text, wt.LPVOID))
