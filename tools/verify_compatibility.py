"""Exercise real TLS between recorded builds in isolated Python processes (fake output only)."""

import argparse
from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
from queue import Queue, Empty
from secrets import token_urlsafe
import shutil
import subprocess
import sys
import tarfile
from threading import Thread
from uuid import uuid4


SOURCE = Path(__file__).resolve().parents[1]


def worker(kind, package, directory):
    sys.path.insert(0, str(package))
    from ax206_dashboard.agent_transport import AgentClient, AgentServer
    from ax206_dashboard.compatibility import DisplayRef
    from ax206_dashboard.pairing import PairingAuthority
    from ax206_dashboard.remote_output import output_key
    server = authority = client = None
    pool = ThreadPoolExecutor(2)
    pending = None
    try:
        if kind == 'server':
            authority = PairingAuthority(directory / 'state', str(uuid4()))
            server = AgentServer(authority, '127.0.0.1', 0, directory / 'cert.pem', directory / 'key.pem')
        for line in sys.stdin:
            request = json.loads(line)
            try:
                action = request['action']
                body = request.get('body', {})
                if kind == 'data':
                    from ax206_dashboard.assignments import Assignments
                    from ax206_dashboard.compatibility import local_agent_id, read_legacy_library
                    from ax206_dashboard.service_data import ServicePaths, load_service_data, read_json, write_json
                    from ax206_dashboard.session import SessionStore
                    root = Path(body['root'])
                    paths = ServicePaths.load(root / 'config/service.json')
                    panels, _ = load_service_data(paths.state, paths.library)
                    identity = local_agent_id(paths.state)
                    store = SessionStore(paths.library)
                    document = store.load()
                    owner = Assignments(None, identity)
                    saved = store.path.with_name('assignments.json')
                    if action == 'migrate':
                        if saved.exists():
                            raise ValueError('Migration must not replace explicit assignments.')
                        write_json(saved, owner._legacy(document, panels))
                    if saved.exists():
                        owner._validate(read_json(saved))
                    paired = PairingAuthority(paths.state, identity)
                    try:
                        result = {'identity': identity, 'draft': document['widgets'] if document else None,
                                  'assignments': read_json(saved) if saved.exists() else None,
                                  'agents': paired.inventory(),
                                  'export_version': read_legacy_library(paths.state, paths.library)['version']}
                    finally:
                        paired.close()
                elif kind == 'client':
                    if action == 'initialize':
                        client = AgentClient(body['endpoint'], body['ca_pem'], body['engine_id'])
                        result = {}
                    else:
                        result = client.call(action, body, request.get('session'))
                elif action == 'initialize':
                    result = {**authority.invite(), 'endpoint': f'https://localhost:{server.server_port}',
                              'ca_pem': (directory / 'cert.pem').read_text()}
                elif action == 'sources':
                    result = authority.remote_sources()
                elif action == 'submit':
                    key = output_key(DisplayRef(body['agent_id'], 'fake', 'panel'))
                    authority.outputs.reconcile({key: body['revision']})
                    pending = pool.submit(authority.outputs.submit, key, b'\x12\x34\xab\xcd', body['revision'], lambda: False)
                    result = {}
                elif action == 'result':
                    pending.result(timeout=5)
                    result = {'written': True}
                elif action == 'stop':
                    authority.outputs.reconcile({})
                    try:
                        pending.result(timeout=5)
                    except OSError:
                        pass
                    result = {}
                elif action == 'revoke':
                    result = authority.revoke(body['agent_id'])
                else:
                    raise ValueError('Unknown control action.')
                reply = {'ok': result}
            except Exception as exc:
                reply = {'error': getattr(exc, 'code', type(exc).__name__)}
            print(json.dumps(reply), flush=True)
    finally:
        if authority:
            authority.close()
        if server:
            server.close()
        pool.shutdown(wait=True, cancel_futures=True)


class Process:
    def __init__(self, kind, package, directory):
        self.log = (directory / f'{kind}.log').open('w')
        self.process = subprocess.Popen([sys.executable, '-B', str(Path(__file__).resolve()),
            '--worker', kind, '--package', str(package), '--output', str(directory)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True, cwd=directory)
        self.replies = Queue()
        def read():
            for line in self.process.stdout:
                self.replies.put(line)
            self.replies.put('')
        Thread(target=read, daemon=True).start()

    def call(self, action, body=None, session=None, *, error=None):
        self.process.stdin.write(json.dumps({'action': action, 'body': body or {}, 'session': session}) + '\n')
        self.process.stdin.flush()
        try:
            line = self.replies.get(timeout=20)
        except Empty:
            raise RuntimeError('Compatibility worker timed out.') from None
        if not line:
            raise RuntimeError('Compatibility worker exited; inspect its private log.')
        reply = json.loads(line)
        if error:
            if reply.get('error') != error:
                raise RuntimeError('Expected protocol rejection was not observed.')
            return
        if 'error' in reply:
            raise RuntimeError(f"Compatibility request failed: {reply['error']}")
        return reply['ok']

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        self.process.stdout.close()
        self.log.close()


def exercise(engine, agent, directory, cert, key):
    directory.mkdir()
    shutil.copyfile(cert, directory / 'cert.pem')
    shutil.copyfile(key, directory / 'key.pem')
    server = Process('server', engine, directory)
    client = None
    try:
        invitation = server.call('initialize')
        client = Process('client', agent, directory)
        client.call('initialize', invitation)
        body = {'agent_id': str(uuid4()), 'hostname': 'compatibility-rehearsal', 'versions': [1],
                'credential': token_urlsafe(32), 'invitation': invitation['invitation']}
        client.call('enroll', {**body, 'versions': [99]}, error='unsupported_protocol')
        client.call('enroll', body)
        connected = client.call('connect', body)
        old = connected['session']
        sample = {**body, 'boot_id': str(uuid4()), 'sequence': 0,
                  'observed_at': datetime.now(timezone.utc).isoformat(), 'sources': [
            {'plugin_id': 'system-monitor', 'source_id': 'fixture', 'label': 'Fixture', 'unit': '%',
             'value': '0', 'number': 0, 'available': True}]}
        client.call('samples', sample, old, error='capability_required')
        session = client.call('connect', {**body, 'features': ['telemetry', 'output']})['session']
        client.call('heartbeat', body, old, error='session_expired')
        assert client.call('samples', sample, session)['accepted']
        assert server.call('sources')[0]['state'] == 'fresh'
        sample['sequence'] = 1
        sample['sources'][0]['available'] = False
        client.call('samples', sample, session)
        row = server.call('sources')[0]
        assert row['state'] == 'unavailable' and row['number'] is None and row['history'] == []
        target = {**body, 'driver': 'fake', 'device_key': 'panel'}
        client.call('outputs', {**body, 'outputs': [{'driver': 'fake', 'device_key': 'panel',
            'width': 2, 'height': 1, 'pixel_format': 'rgb565-be'}]}, session)
        import time
        def frame():
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                result = client.call('frame-poll', target, session)['frame']
                if result:
                    return result
                time.sleep(.02)
            raise RuntimeError('No frame arrived.')
        server.call('submit', {**body, 'revision': 1})
        first = frame()
        assert b64decode(first['pixels']) == b'\x12\x34\xab\xcd'
        claim = {**target, 'frame_id': first['frame_id'], 'revision': first['revision']}
        client.call('frame-claim', claim, session)
        client.call('frame-result', {**claim, 'written': True}, session)
        assert server.call('result')['written']
        server.call('submit', {**body, 'revision': 2})
        stale = frame()
        server.call('stop')
        client.call('frame-claim', {**target, 'frame_id': stale['frame_id'], 'revision': stale['revision']},
                    session, error='superseded_frame')
        server.call('revoke', body)
        client.call('connect', body, error='agent_unauthorized')
    finally:
        if client:
            client.close()
        server.close()


def main(output, refs):
    sys.path.insert(0, str(SOURCE))
    from ax206_dashboard.integrity import inventory, safe_name
    from ax206_dashboard.pairing import private_directory
    from ax206_dashboard.state_json import write_json
    if output.exists():
        raise ValueError('Use a fresh evidence directory.')
    private_directory(output)
    openssl = shutil.which('openssl') or 'C:/Program Files/Git/usr/bin/openssl.exe'
    cert, key = output / 'cert.pem', output / 'key.pem'
    subprocess.run([openssl, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(key),
        '-out', str(cert), '-days', '2', '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost'],
        capture_output=True, check=True, timeout=20)
    packages = {}
    for ref in refs:
        commit = subprocess.check_output(['git', '-C', str(SOURCE), 'rev-parse', ref], text=True).strip()
        package = output / commit
        if commit not in packages:
            archive = output / f'{commit}.tar'
            subprocess.run(['git', '-C', str(SOURCE), 'archive', '--output', str(archive), commit,
                            'ax206_dashboard'], check=True)
            with tarfile.open(archive) as stream:
                for member in stream:
                    safe_name(member.name.rstrip('/'))
                    if member.isfile():
                        target = package / member.name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with target.open('wb') as destination:
                            shutil.copyfileobj(stream.extractfile(member), destination)
                    elif not member.isdir():
                        raise ValueError('Unexpected archive link.')
            packages[commit] = package
    packages['working-candidate'] = SOURCE
    report = {'format': 'ax206-build-compatibility', 'version': 1,
              'candidate_files': inventory(SOURCE / 'ax206_dashboard', exclude=()), 'results': []}
    # Source bytecode is irrelevant to the candidate identity.
    report['candidate_files'] = {name: value for name, value in report['candidate_files'].items()
                                 if '__pycache__' not in Path(name).parts}
    for i, (engine, engine_path) in enumerate(packages.items()):
        for j, (agent, agent_path) in enumerate(packages.items()):
            exercise(engine_path, agent_path, output / f'pair-{i}-{j}', cert, key)
            report['results'].append({'engine': engine, 'agent': agent, 'result': 'passed'})
            print(f'Passed engine {engine[:12]} / agent {agent[:12]}', flush=True)
            write_json(output / 'report.json', report)
    from ax206_dashboard.compatibility import local_agent_id
    from ax206_dashboard.pairing import PairingAuthority
    from ax206_dashboard.service_backup import backup, restore
    from ax206_dashboard.service_data import stage_import
    root = output / 'upgrade-data'
    stage_import(root, root)
    fixture = SOURCE / 'tests/fixtures/legacy_studio'
    shutil.copyfile(fixture / 'displays-v1.json', root / 'state/displays.json')
    (root / 'library/layouts').mkdir(exist_ok=True)
    shutil.copyfile(fixture / 'last-session.json', root / 'library/layouts/last-session.json')
    identity = local_agent_id(root / 'state')
    authority = PairingAuthority(root / 'state', identity)
    for revoked in (False, True):
        body = {'agent_id': str(uuid4()), 'hostname': 'retained-agent', 'versions': [1],
                'credential': token_urlsafe(32), 'invitation': authority.invite()['invitation']}
        authority.enroll(body)
        if revoked:
            authority.revoke(body['agent_id'])
    authority.close()
    baseline = inventory(root)
    snapshot = backup(root, output / 'offline-backup', offline=True)
    data_results = []
    for name, package in packages.items():
        worker_directory = output / f'data-{len(data_results)}'
        worker_directory.mkdir()
        process = Process('data', package, worker_directory)
        try:
            before = process.call('inspect', {'root': str(root)})
            if name == 'working-candidate':
                after = process.call('migrate', {'root': str(root)})
                assert after['assignments']['agent_id'] == identity
                assert after['draft'] == before['draft']
                assert after['assignments']['targets']['Right']['widgets'] != after['draft']
            assert before['export_version'] == 2
            assert sorted(row['revoked'] for row in before['agents']) == [False, True]
        finally:
            process.close()
        data_results.append({'build': name, 'legacy_read': 'passed'})
    for name, package in packages.items():
        restored = restore(snapshot, output / f'rollback-{len(data_results)}', offline=True)
        for path, info in baseline.items():
            if not path.startswith('config/'):
                assert inventory(restored)[path] == info
        worker_directory = output / f'data-{len(data_results)}'
        worker_directory.mkdir()
        process = Process('data', package, worker_directory)
        try:
            result = process.call('inspect', {'root': str(restored)})
            assert result['identity'] == identity and result['assignments'] is None
            assert sorted(row['revoked'] for row in result['agents']) == [False, True]
        finally:
            process.close()
        data_results.append({'build': name, 'rollback_read': 'passed'})
    report['data_results'] = data_results
    report['candidate_migration'] = 'legacy pushed session to explicit assignments; draft preserved'
    write_json(output / 'report.json', report)
    print('Passed legacy upgrade, private backup/restore and rollback reads for every build.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ref', action='append', default=[])
    parser.add_argument('--worker', choices=('server', 'client', 'data'))
    parser.add_argument('--package', type=Path)
    args = parser.parse_args()
    if args.worker:
        worker(args.worker, args.package, args.output)
    else:
        main(args.output.absolute(), args.ref)
