"""Durable agent enrollment and revocable, short-lived connection sessions.

Only the loopback operator may issue invitations or revoke agents. This module
does not grant an agent access to Studio, assignments, telemetry or USB.
"""

from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
import re
from secrets import compare_digest, token_urlsafe
import subprocess
from threading import RLock
import time
from uuid import UUID

from ax206_dashboard.service_names import SERVICE_NAME
from ax206_dashboard.state_json import read_json, write_json
from ax206_dashboard.protocol_error import StudioError


PROTOCOL = 1
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}\Z')
SESSION_SECONDS = 90


def private_directory(path):
    """Create an owner-only credential directory; fail closed on ACL errors."""
    path = Path(path).absolute()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or path.resolve() != path:
        raise ValueError('Credential directories must not contain links.')
    if os.name == 'nt':
        system = Path(os.environ['SystemRoot']) / 'System32'
        identity = subprocess.run([str(system / 'whoami.exe'), '/user', '/fo', 'csv', '/nh'],
                                  check=True, capture_output=True, text=True, timeout=10)
        sid = re.search(r'S-1-5-[0-9-]+', identity.stdout)
        if sid is None:
            raise ValueError('Cannot identify the credential owner.')
        # Do not widen the service's private state to every LocalService process.
        owner = f'NT SERVICE\\{SERVICE_NAME}' if sid[0] == 'S-1-5-19' else f'*{sid[0]}'
        _windows_private(path, owner)
        for name in ('credential.json', 'agents.json', 'invitation.json', 'outputs.json'):
            child = path / name
            if child.exists():
                if child.is_symlink() or child.resolve() != child:
                    raise ValueError('Credential files must not contain links.')
                _windows_private(child, owner)
    else:
        path.chmod(0o700)
    return path


def _windows_private(path, owner):
    """Replace the DACL, including explicit grants left by an earlier owner."""
    import ctypes as ct
    from ctypes import wintypes as wt

    api = ct.WinDLL('advapi32', use_last_error=True)
    kernel = ct.WinDLL('kernel32', use_last_error=True)
    if owner.startswith('*'):
        sid = owner[1:]
    else:
        size, domain_size, kind = wt.DWORD(), wt.DWORD(), wt.DWORD()
        api.LookupAccountNameW.argtypes = (wt.LPCWSTR, wt.LPCWSTR, wt.LPVOID, ct.POINTER(wt.DWORD),
                                         wt.LPWSTR, ct.POINTER(wt.DWORD), ct.POINTER(wt.DWORD))
        api.LookupAccountNameW(None, owner, None, ct.byref(size), None, ct.byref(domain_size), ct.byref(kind))
        buffer, domain = ct.create_string_buffer(size.value), ct.create_unicode_buffer(domain_size.value)
        if not api.LookupAccountNameW(None, owner, buffer, ct.byref(size), domain,
                                      ct.byref(domain_size), ct.byref(kind)):
            raise ct.WinError(ct.get_last_error())
        text = wt.LPWSTR()
        api.ConvertSidToStringSidW.argtypes = (wt.LPVOID, ct.POINTER(wt.LPWSTR))
        kernel.LocalFree.argtypes = (wt.LPVOID,)
        if not api.ConvertSidToStringSidW(buffer, ct.byref(text)):
            raise ct.WinError(ct.get_last_error())
        try:
            sid = text.value
        finally:
            kernel.LocalFree(ct.cast(text, wt.LPVOID))
    flags = 'OICI' if path.is_dir() else ''
    # LocalService is shared by unrelated services. An OWNER RIGHTS ACE
    # suppresses its implicit WRITE_DAC; the dedicated service SID still has FA.
    sddl = f'D:P(A;{flags};RC;;;OW)' + ''.join(
        f'(A;{flags};FA;;;{value})' for value in dict.fromkeys((sid, 'SY', 'BA')))
    descriptor = wt.LPVOID()
    api.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = (
        wt.LPCWSTR, wt.DWORD, ct.POINTER(wt.LPVOID), ct.POINTER(wt.DWORD))
    api.SetFileSecurityW.argtypes = (wt.LPCWSTR, wt.DWORD, wt.LPVOID)
    kernel.LocalFree.argtypes = (wt.LPVOID,)
    if not api.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ct.byref(descriptor), None):
        raise ct.WinError(ct.get_last_error())
    try:
        if not api.SetFileSecurityW(str(path), 0x80000004, descriptor):
            raise ct.WinError(ct.get_last_error())
    finally:
        kernel.LocalFree(descriptor)


def agent_identity(value):
    try:
        if isinstance(value, str) and str(UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise StudioError(400, 'invalid_identity', 'Use a canonical installation UUID.')


def digest(value):
    return sha256(value.encode()).hexdigest()


def secret(value):
    return isinstance(value, str) and TOKEN.fullmatch(value) is not None


def negotiate(body):
    versions = body.get('versions')
    if (not isinstance(versions, list) or not 1 <= len(versions) <= 8 or
            any(type(item) is not int for item in versions) or PROTOCOL not in versions):
        raise StudioError(409, 'unsupported_protocol', 'Agent protocol version 1 is required.')
    return PROTOCOL


class PairingAuthority:
    def __init__(self, state, engine_id, *, clock=time.monotonic):
        self.directory = private_directory(Path(state) / 'pairing')
        self.path = self.directory / 'agents.json'
        self.engine_id = agent_identity(engine_id)
        self.clock = clock
        self.lock = RLock()
        self.invitations = {}
        self.sessions = {}
        self.closed = False
        self.permissions = {}
        from ax206_dashboard.remote_telemetry import RemoteTelemetry

        self.telemetry = RemoteTelemetry(clock=clock)
        from ax206_dashboard.remote_output import RemoteOutputs

        self.outputs = RemoteOutputs(self.directory)
        try:
            document = read_json(self.path)
        except FileNotFoundError:
            document = {'version': 1, 'agents': {}}
        if (not isinstance(document, dict) or type(document.get('version')) is not int or document['version'] != 1 or
                not isinstance(document.get('agents'), dict) or len(document['agents']) > 256):
            raise ValueError('Invalid paired-agent registry.')
        for key, record in document['agents'].items():
            try:
                agent_identity(key)
            except StudioError as exc:
                raise ValueError('Invalid paired-agent identity in registry.') from exc
            if (not isinstance(record, dict) or not isinstance(record.get('hostname'), str) or
                    type(record.get('revoked')) is not bool or
                    not re.fullmatch(r'[0-9a-f]{64}', str(record.get('credential_hash', '')))):
                raise ValueError('Invalid paired-agent record.')
        self.agents = document['agents']

    def _save(self, agents):
        write_json(self.path, {'version': 1, 'agents': agents})
        self.agents = agents

    def _require_open(self):
        if self.closed:
            raise StudioError(503, 'pairing_unavailable', 'Pairing is stopping.')

    def close(self):
        with self.lock:
            for agent_id in self.agents:
                self.outputs.fence(agent_id)
            self.closed = True
            self.sessions.clear()
            self.invitations.clear()
            self.permissions.clear()

    def invite(self, ttl=300):
        if type(ttl) is not int or not 1 <= ttl <= 600:
            raise StudioError(400, 'invalid_expiry', 'Invitation lifetime must be 1–600 seconds.')
        with self.lock:
            self._require_open()
            now = self.clock()
            self.invitations = {key: expiry for key, expiry in self.invitations.items() if expiry > now}
            if len(self.invitations) >= 32:
                raise StudioError(429, 'invitation_limit', 'Wait for an invitation to expire.')
            invitation = token_urlsafe(32)
            self.invitations[digest(invitation)] = now + ttl
            return {'invitation': invitation, 'expires_in': ttl, 'engine_id': self.engine_id,
                    'versions': [PROTOCOL]}

    def enroll(self, body):
        negotiate(body)
        agent_id = agent_identity(body.get('agent_id'))
        hostname = body.get('hostname')
        credential, invitation = body.get('credential'), body.get('invitation')
        if (agent_id == self.engine_id or not isinstance(hostname, str) or not 1 <= len(hostname) <= 128 or
                any(ord(char) < 32 for char in hostname) or not secret(credential) or not secret(invitation)):
            raise StudioError(400, 'invalid_enrollment', 'Invalid agent enrollment.')
        with self.lock:
            self._require_open()
            key = digest(invitation)
            if self.invitations.get(key, 0) <= self.clock():
                raise StudioError(401, 'invalid_invitation', 'The invitation expired or was already used.')
            if agent_id in self.agents and not self.agents[agent_id]['revoked']:
                raise StudioError(409, 'already_paired', 'Revoke this identity before pairing it again.')
            if agent_id not in self.agents and len(self.agents) >= 256:
                raise StudioError(409, 'agent_limit', 'The paired-agent registry is full.')
            agents = deepcopy(self.agents)
            agents[agent_id] = {'hostname': hostname, 'credential_hash': digest(credential), 'revoked': False}
            self._save(agents)
            del self.invitations[key]
            return {'agent_id': agent_id, 'engine_id': self.engine_id, 'version': PROTOCOL}

    def connect(self, body):
        negotiate(body)
        features = body.get('features', [])
        if not isinstance(features, list) or any(value not in ('telemetry', 'output') for value in features):
            raise StudioError(400, 'invalid_features', 'Unsupported agent features.')
        agent_id = agent_identity(body.get('agent_id'))
        credential = body.get('credential')
        with self.lock:
            self._require_open()
            record = self.agents.get(agent_id)
            if (not record or record['revoked'] or not secret(credential) or
                    not compare_digest(record['credential_hash'], digest(credential))):
                raise StudioError(401, 'agent_unauthorized', 'The agent credential was not accepted.')
            token = token_urlsafe(32)
            self.outputs.fence(agent_id)
            # A new connection fences every older session for this identity.
            self.sessions[agent_id] = (digest(token), self.clock() + SESSION_SECONDS)
            self.permissions[agent_id] = ['connect', *dict.fromkeys(features)]
            return {'agent_id': agent_id, 'engine_id': self.engine_id, 'version': PROTOCOL,
                    'session': token, 'expires_in': SESSION_SECONDS, 'permissions': self.permissions[agent_id]}

    def heartbeat(self, body, token):
        agent_id = agent_identity(body.get('agent_id'))
        with self.lock:
            self._require_open()
            record = self.agents.get(agent_id)
            session, expiry = self.sessions.get(agent_id, ('', 0))
            if (not record or record['revoked'] or expiry <= self.clock() or not secret(token) or
                    not compare_digest(session, digest(token))):
                raise StudioError(401, 'session_expired', 'Reconnect this agent.')
            self.sessions[agent_id] = (session, self.clock() + SESSION_SECONDS)
            return {'agent_id': agent_id, 'version': PROTOCOL, 'expires_in': SESSION_SECONDS}

    def ingest(self, body, token):
        with self.lock:
            self.heartbeat(body, token)
            if 'telemetry' not in self.permissions.get(body['agent_id'], ()):
                raise StudioError(403, 'capability_required', 'Connect with telemetry permission first.')
            return {**self.telemetry.ingest(body['agent_id'], body), 'agent_id': body['agent_id'], 'version': PROTOCOL}

    def remote_sources(self):
        with self.lock:
            active = {key for key, record in self.agents.items() if not record['revoked'] and
                      self.sessions.get(key, ('', 0))[1] > self.clock()}
            return self.telemetry.sources(active)

    def output_request(self, action, body, token):
        with self.lock:
            self.heartbeat(body, token)
            agent_id = body['agent_id']
            if 'output' not in self.permissions.get(agent_id, ()):
                raise StudioError(403, 'capability_required', 'Connect with output permission first.')
            if action == 'outputs':
                try:
                    self.outputs.advertise(agent_id, body.get('outputs'))
                except ValueError as exc:
                    raise StudioError(400, 'invalid_outputs', str(exc)) from exc
                result = {'advertised': True}
            else:
                method = {'frame-poll': self.outputs.poll, 'frame-claim': self.outputs.claim,
                          'frame-result': self.outputs.acknowledge}[action]
                result = method(agent_id, body)
            return {**result, 'agent_id': agent_id, 'version': PROTOCOL}

    def revoke(self, agent_id):
        agent_identity(agent_id)
        with self.lock:
            self._require_open()
            if agent_id not in self.agents:
                raise StudioError(404, 'unknown_agent', 'This agent is not paired.')
            agents = deepcopy(self.agents)
            agents[agent_id]['revoked'] = True
            self._save(agents)
            self.sessions.pop(agent_id, None)
            self.permissions.pop(agent_id, None)
            self.telemetry.forget(agent_id)
            self.outputs.fence(agent_id)
            return {'agent_id': agent_id, 'revoked': True}

    def inventory(self):
        with self.lock:
            return [{'agent_id': key, 'hostname': record['hostname'], 'revoked': record['revoked'],
                     'connected': not record['revoked'] and self.sessions.get(key, ('', 0))[1] > self.clock()}
                    for key, record in self.agents.items()]
