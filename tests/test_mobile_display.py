"""Exercise the mobile receiver through the production server and TLS listener."""

import json
import socket
from uuid import uuid4

from ax206_dashboard.mobile_display import DEVICE_KEY, DRIVER, HEIGHT, WIDTH, MobileDisplay
from ax206_dashboard.service_data import read_json, write_json
from test_pairing import certificate
from test_studio_api import eventually, service, stage


def test_phone_receives_the_canvas_assigned_from_studio(stage, certificate, tmp_path):
    _, config, _ = stage
    cert, key = certificate
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    write_json(config, {**read_json(config), 'pairing': {
        'host': '127.0.0.1', 'port': port, 'certificate': str(cert), 'key': str(key)}})

    with service(stage) as (browser, code, _, local_devices):
        browser.unlock(code)
        status, invite = browser.call('/api/v1/agent-invitations', 'POST', {})
        assert status == 201
        folder = tmp_path / 'phone'
        phone = MobileDisplay(folder)
        assert not phone.paired()
        phone.enroll(json.dumps({**invite, 'endpoint': f'https://localhost:{port}', 'ca_pem': cert.read_text()}))
        phone = MobileDisplay(folder)
        assert phone.paired() and phone.poll() is None

        def find_display():
            return next((row for row in browser.get('status')['panels']
                         if row['display_ref']['driver'] == DRIVER), None)

        panel = eventually(find_display)
        ref = panel['display_ref']
        assert ref['device_key'] == DEVICE_KEY
        assert phone.request['agent_id'] == ref['agent_id']
        design = browser.get('designs')['designs'][0]

        def command(action, **data):
            current = browser.get('status')
            result = browser.call('/api/v1/' + action, 'POST', {
                **{name: current[name] for name in ('epoch', 'revision')}, **data},
                {'Idempotency-Key': str(uuid4())})
            assert result[0] == 200, result

        command('push', display_ref=ref, design_id=design['id'])
        pixels = eventually(phone.poll)
        assert len(pixels) == WIDTH * HEIGHT * 2
        assert not find_display()['last_write']
        assert phone.complete(True)
        eventually(lambda: find_display()['last_write'])
        assert not local_devices

        phone.disconnect()
        assert len(eventually(phone.poll)) == len(pixels)
        command('stop')
        assert not phone.complete(True)
        assert phone.poll() is None

        status, _ = browser.call('/api/v1/agent-revoke', 'POST', {'agent_id': ref['agent_id']})
        assert status == 200
        assert phone.receive() is None
        assert phone.receive() is None
        assert 'rejected' in phone.status
