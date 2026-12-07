"""Two paired identities through the real service/TLS/renderer using fake USB."""

from contextlib import ExitStack
from dataclasses import asdict
from datetime import datetime, timezone
from errno import EADDRNOTAVAIL
from pathlib import Path
from secrets import token_urlsafe
import socket
from threading import Event
import time
from urllib.parse import urlencode
from uuid import uuid4

from ax206_dashboard import agent_transport, service_runtime
from ax206_dashboard.agent_output import AgentOutput
from ax206_dashboard.agent_transport import AgentClient
from ax206_dashboard.compatibility import SourceRef
from ax206_dashboard.driver import DisplaySessions
from ax206_dashboard.fake import FakeDisplay
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.panels import PanelSighting
from ax206_dashboard.service_data import read_json, write_json
from test_pairing import certificate
from test_studio_api import KEYS, eventually, service, stage, write_count


def test_listener_retries_after_address_becomes_available(stage, certificate, monkeypatch):
    output, config, _ = stage
    cert, key = certificate
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    write_json(config, {**read_json(config), 'pairing': {
        'host': '127.0.0.1', 'port': port, 'certificate': str(cert), 'key': str(key)}})
    network_ready = Event()
    authorities = []
    real_server = agent_transport.AgentServer

    def open_server(authority, *args):
        authorities.append(authority)
        if not network_ready.is_set():
            raise OSError(EADDRNOTAVAIL, 'Configured address is still starting')
        return real_server(authority, *args)

    monkeypatch.setattr(agent_transport, 'AgentServer', open_server)
    monkeypatch.setattr(service_runtime, 'PAIRING_RETRY_SECONDS', .1)
    with service(stage) as (browser, code, _, devices):
        browser.unlock(code)
        report_path = output / 'state/service-verification.json'
        original = read_json(report_path)
        assert original['pairing']['state'] == 'retrying'
        assert browser.call('/api/v1/agent-invitations', 'POST', {})[0] == 503
        for panel in browser.get('status')['panels']:
            current = browser.get('status')
            result = browser.call('/api/v1/push', 'POST', {
                'epoch': current['epoch'], 'revision': current['revision'], 'display_ref': panel['display_ref'],
                'design_id': browser.get('designs')['designs'][0]['id']}, {'Idempotency-Key': str(uuid4())})
            assert result[0] == 200
        eventually(lambda: all(write_count(devices, key) > 0 for key in KEYS))
        state = browser.get('status')
        network_ready.set()
        eventually(lambda: read_json(report_path)['pairing']['state'] == 'listening')
        recovered = read_json(report_path)
        assert recovered['started_utc'] == original['started_utc']
        assert recovered['pairing']['retry_count'] >= 1
        assert len(set(authorities)) == 1
        code, invitation = browser.call('/api/v1/agent-invitations', 'POST', {})
        assert code == 201
        peer = AgentClient(f'https://localhost:{port}', cert.read_text(), invitation['engine_id'])
        body = {'agent_id': str(uuid4()), 'hostname': 'Overlay recovery test', 'versions': [1],
                'credential': token_urlsafe(32), 'invitation': invitation['invitation'], 'features': ['output']}
        peer.call('enroll', body)
        session = peer.call('connect', body)['session']
        peer.call('outputs', {'agent_id': body['agent_id'], 'outputs': [], 'overlay_monitors': {
            'Display 1 [recovery]': {'enabled': False, 'corner': 'Top right', 'size': 100, 'transparency': 0}}}, session)
        monitor = eventually(lambda: browser.get('status')['overlay_monitors'])
        assert monitor[0]['device_key'] == 'Display 1 [recovery]'
        after = browser.get('status')
        assert (after['epoch'], after['revision']) == (state['epoch'], state['revision'])
        eventually(lambda: all(write_count(devices, key) >= 2 for key in KEYS))


def test_mixed_sources_remote_panels_slow_driver_and_offline_stop(stage, certificate):
    output, config, browser_port = stage
    cert, key = certificate
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    write_json(config, {**read_json(config), 'pairing': {
        'host': '127.0.0.1', 'port': port, 'certificate': str(cert), 'key': str(key)}})
    sink = {}
    block = Event()

    class Sink(FakeDisplay):
        def __init__(self, label):
            super().__init__(label)
            self.times = []

        def show_frame(self, pixels):
            if self.label == KEYS[0]:
                block.wait(6)
            self.last_frame = pixels
            self.times.append(time.monotonic())
            super().show_frame(pixels)

    def native(agent_id):
        def device(key):
            panel = Sink(key)
            sink[key] = panel
            return panel
        return LocalAgent(agent_id, sessions=DisplaySessions(device),
                          scan=lambda: [PanelSighting(key, None, key) for key in KEYS])

    with ExitStack() as cleanup:
        cleanup.callback(block.set)
        with service(stage) as (browser, code, _attached, local_devices):
            browser.unlock(code)
            peers = []
            for features in (['telemetry'], ['output']):
                _, invite = browser.call('/api/v1/agent-invitations', 'POST', {})
                client = AgentClient(f'https://localhost:{port}', cert.read_text(), invite['engine_id'])
                body = {'agent_id': str(uuid4()), 'hostname': 'identical-host', 'versions': [1],
                        'invitation': invite['invitation'], 'credential': token_urlsafe(32), 'features': features}
                client.call('enroll', body)
                session = client.call('connect', body)['session']
                peers.append((client, body, session))
            metrics, telemetry_body, telemetry_session = peers[0]
            sender, output_body, output_session = peers[1]
            sample = {'agent_id': telemetry_body['agent_id'], 'boot_id': str(uuid4()), 'sequence': 0,
                      'observed_at': datetime.now(timezone.utc).isoformat(), 'sources': [{
                          'plugin_id': 'system-monitor', 'source_id': 'CPU LOAD %', 'label': 'REMOTE CPU',
                          'unit': '%', 'available': True, 'value': '73', 'number': 73,
                          'hardware': 'Test CPU', 'path': '/test/load', 'provider': 'OS counters'}]}
            metrics.call('samples', sample, telemetry_session)
            assert any(row['value'] == '73' for row in browser.get('sources')['sources'])
            ref = {'agent_id': telemetry_body['agent_id'], 'plugin_id': 'system-monitor', 'source_id': 'CPU LOAD %'}
            diagnostics = browser.get('sources?' + urlencode(ref))['diagnostics']
            assert diagnostics['source_ref'] == {**ref, 'version': 1}
            assert diagnostics['hardware'] == 'Test CPU'
            assert diagnostics['path'] == '/test/load'
            assert diagnostics['provider'] == 'OS counters'
            assert [number for _, number in diagnostics['points']] == [73]
            runner = AgentOutput(sender, output_session, native(output_body['agent_id']))
            cleanup.callback(runner.close)
            state = eventually(lambda: browser.get('status') if len(browser.get('status')['panels']) == 4 else None)
            hosts = {row['agent_id']: row for row in state['agents']}
            telemetry_host = hosts[telemetry_body['agent_id']]
            assert telemetry_host['connected']
            assert datetime.fromisoformat(telemetry_host['last_telemetry_at']) >= datetime.fromisoformat(sample['observed_at'])
            assert hosts[output_body['agent_id']]['connected']
            assert hosts[output_body['agent_id']]['last_telemetry_at'] is None
            remote = [row for row in state['panels'] if row['display_ref']['agent_id'] == output_body['agent_id']]
            assert len(remote) == 2
            engine_id = state['agent']['agent_id']
            widgets = []
            for index, owner in enumerate((engine_id, telemetry_body['agent_id'])):
                widgets.append({'id': f'cpu-{index}', 'kind': 'READOUT', 'label': f'CPU {index}', 'value': '',
                                'unit': '%', 'x': index * 240, 'y': 0, 'w': 240, 'h': 120,
                                'source_ref': asdict(SourceRef(owner, 'system-monitor', 'CPU LOAD %'))})
            write_json(output / 'library/canvases/mixed.canvas.json', {
                'format': 'ax206-canvas', 'version': 1, 'name': 'Mixed hosts', 'size': [480, 320], 'widgets': widgets})
            design = next(row for row in browser.get('designs')['designs'] if row['name'] == 'Mixed hosts')

            def push(reference):
                current = browser.get('status')
                response = browser.call('/api/v1/push', 'POST', {
                    'epoch': current['epoch'], 'revision': current['revision'],
                    'display_ref': reference, 'design_id': design['id']}, {'Idempotency-Key': str(uuid4())})
                assert response[0] == 200, response

            pushed_at = time.monotonic()
            for row in remote:
                push(row['display_ref'])
            push(next(row['display_ref'] for row in state['panels']
                      if row['display_ref']['agent_id'] == engine_id and row['display_ref']['device_key'] == KEYS[0]))
            eventually(lambda: write_count(sink, KEYS[1]) >= 1)
            first_delivery_seconds = sink[KEYS[1]].times[0] - pushed_at
            eventually(lambda: write_count(local_devices, KEYS[0]) >= 1)
            assert write_count(sink, KEYS[0]) == 0
            assert len(sink[KEYS[1]].last_frame) == 480 * 320 * 2
            preview = browser.get('preview?' + urlencode({
                'design_id': design['id'], 'device_key': KEYS[1],
                'agent_id': output_body['agent_id'], 'driver': 'ax206'}))
            assert preview.startswith(b'\x89PNG')
            eventually(lambda: any(row['last_write'] for row in browser.get('status')['panels']
                                    if row['display_ref']['agent_id'] == output_body['agent_id']))
            eventually(lambda: next(row for row in browser.get('sources')['sources']
                                     if row['source_ref']['agent_id'] == telemetry_body['agent_id'])['state'] == 'stale')
            before = write_count(sink, KEYS[1])
            eventually(lambda: write_count(sink, KEYS[1]) > before)
            block.set()
            runner.close()
            current = browser.get('status')
            assert browser.call('/api/v1/stop', 'POST', {name: current[name] for name in ('epoch', 'revision')},
                                {'Idempotency-Key': str(uuid4())})[0] == 200
            current = browser.get('status')
            removed = remote[0]['display_ref']
            assert browser.call('/api/v1/remove-display', 'POST', {
                'epoch': current['epoch'], 'revision': current['revision'], 'display_ref': removed,
            }, {'Idempotency-Key': str(uuid4())})[0] == 200
            assert len(browser.get('status')['panels']) == 3
        traffic = read_json(output / 'state/service-verification.json')['pairing_traffic']
        assert traffic['frames_returned'] >= 2
        assert traffic['encoded_frame_bytes'] >= 2 * 409600
        times = sink[KEYS[1]].times
        write_json(output.parent / 'paired-performance.json', {
            'first_remote_delivery_seconds': first_delivery_seconds,
            'healthy_remote_intervals_seconds': [after - before for before, after in zip(times, times[1:])],
            'traffic': traffic, 'driver': 'fake AX206', 'transport': 'real TLS'})
        # Restart preserves remote identities but cannot restore output stopped offline.
        with service(stage) as (browser, code, _attached, _local_devices):
            browser.unlock(code)
            assert len(browser.get('status')['panels']) == 3
            assert not any(row['assignment'] for row in browser.get('status')['panels'])
            session = sender.call('connect', output_body)['session']
            restored = AgentOutput(sender, session, native(output_body['agent_id']))
            try:
                # The agent advertises both outputs again after reconnecting.
                time.sleep(.3)
                assert removed not in [row['display_ref'] for row in browser.get('status')['panels']]
                assert not any(panel.events for panel in sink.values() if getattr(panel, '_open', False))
            finally:
                restored.close()
