"""Extend retained disposable Linux guest evidence to combined and paired-agent updates."""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from uuid import uuid4


def guard_guest(record, hostname, container, *, registered):
    if (record.get('purpose') != 'ax206-s006-clean-nspawn' or not record.get('nonce')
            or hostname != record.get('machine') or hostname == record.get('host_name')
            or container != 'systemd-nspawn' or registered):
        raise ValueError('Only the marked retained disposable guest without a registered service is allowed.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != 'linux' or os.geteuid() != 0 or args.output.exists():
        parser.error('Use guest root and a new private output path.')
    record = json.loads((args.input / 'guard.json').read_text())
    unit = Path('/etc/systemd/system/ax206-dashboard.service')
    marker = Path('/run/systemd/container')
    guard_guest(record, socket.gethostname(), marker.read_text().strip() if marker.exists() else '', registered=unit.exists())
    sys.path.insert(0, str(args.input / 'candidate'))
    sys.path.insert(0, str(args.input))
    from ax206_dashboard.linux_update import LinuxUpdate, command
    from ax206_dashboard.service_data import read_json
    from ax206_dashboard.agent_transport import AgentServer
    from ax206_dashboard.agent_manage import pair
    from ax206_dashboard.compatibility import local_agent_id
    from ax206_dashboard.pairing import PairingAuthority
    from package_update_probe import exercise
    backend = LinuxUpdate()
    data, config = backend.data, backend.data / 'config/service.json'
    report = {'result': 'failed', 'environment': 'retained marked nspawn guest under WSL2', 'roles': {}}
    peer = None
    created = []
    try:
        for name, target in (('ax206-dashboard.service', unit),
                             ('70-ax206-dashboard.rules', Path('/etc/udev/rules.d/70-ax206-dashboard.rules')),
                             ('ax206-dashboard.conf', Path('/etc/tmpfiles.d/ax206-dashboard.conf'))):
            if target.exists():
                raise ValueError('Refusing to replace existing registration files.')
            target.write_bytes((args.input / 'bundle/systemd' / name).read_bytes())
            target.chmod(0o644)
            created.append(target)
        command('systemctl', 'daemon-reload')
        command('systemd-tmpfiles', '--create', '/etc/tmpfiles.d/ax206-dashboard.conf')
        backend.guard()
        identity = read_json(data / 'state/agent-identity.json')
        pids = set()
        def observe(role, authority=None):
            backend.ready(identity)
            pid = int(backend.field('MainPID'))
            if pid in pids:
                raise ValueError('A fresh service process was not observed.')
            pids.add(pid)
            result = {'role': role, 'pid': pid, 'unprivileged': True}
            if authority is not None:
                authority.telemetry.forget(identity['agent_id'])
                deadline = time.monotonic() + 12
                while time.monotonic() < deadline:
                    fresh = [row for row in authority.remote_sources() if row['state'] == 'fresh' and row['number'] is not None]
                    if fresh and any(row['connected'] for row in authority.inventory()):
                        result['fresh_tls_telemetry_sources'] = len(fresh)
                        break
                    time.sleep(.1)
                else:
                    raise ValueError('The updated paired agent did not publish fresh numeric TLS samples.')
            return result
        raw = read_json(config)
        config.write_text(json.dumps({**raw, 'role': 'combined'}))
        backend.start()
        report['combined_baseline'] = observe('combined')
        report['roles']['combined'] = exercise(backend, args.input / 'candidate',
                lambda: observe('combined'), wheelhouse=args.input / 'wheels')
        backend.stop()
        peer_root = args.output.parent / ('private-peer-' + uuid4().hex)
        peer_root.mkdir(mode=0o700)
        cert, key = peer_root / 'cert.pem', peer_root / 'key.pem'
        command('openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', key,
                '-out', cert, '-days', '2', '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost')
        authority = PairingAuthority(peer_root / 'state', str(uuid4()))
        peer = AgentServer(authority, '127.0.0.1', 0, cert, key)
        invitation = peer_root / 'invitation.json'
        invitation.write_text(json.dumps({**authority.invite(), 'endpoint': f'https://localhost:{peer.server_port}',
                                          'ca_pem': cert.read_text()}))
        pair(data / 'state', invitation)
        for output in (False, True):
            role = 'agent-output' if output else 'agent-telemetry'
            config.write_text(json.dumps({**raw, 'role': 'agent', 'agent_output': output}))
            backend.permissions()
            backend.start()
            report[role + '_baseline'] = observe(role, authority)
            report['roles'][role] = exercise(backend, args.input / 'candidate',
                    lambda: observe(role, authority), wheelhouse=args.input / 'wheels')
            backend.stop()
        report['result'] = 'passed'
        report['physical_usb'] = 'not exposed; no direct USB qualification'
    except BaseException as exc:
        report['error_type'] = type(exc).__name__
        raise
    finally:
        if created:
            command('systemctl', 'disable', '--now', 'ax206-dashboard')
            for target in created:
                target.unlink()
            command('systemctl', 'daemon-reload')
        if peer:
            peer.close()
        args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
