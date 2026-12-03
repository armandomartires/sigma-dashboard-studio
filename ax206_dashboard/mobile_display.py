"""One screen-only Protocol 1 output for a foreground mobile app."""

from base64 import b64decode
from http.client import HTTPException
import json
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory
from time import monotonic

from ax206_dashboard.agent_manage import pair
from ax206_dashboard.agent_transport import AgentClient
from ax206_dashboard.compatibility import local_agent_id
from ax206_dashboard.protocol_error import StudioError
from ax206_dashboard.state_json import read_json


WIDTH, HEIGHT = 480, 320
DRIVER, DEVICE_KEY = 'mobile-display', 'screen'


class MobileDisplay:
    """Call from one worker thread; report a frame only after the UI accepts it."""

    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.credential = self.directory / 'pairing' / 'credential.json'
        self.disconnect()

    def paired(self):
        return self.credential.is_file()

    def enroll(self, invitation_json):
        if len(invitation_json) > 65536 or not isinstance(json.loads(invitation_json), dict):
            raise ValueError('Choose a valid server invitation file.')
        with TemporaryDirectory(dir=self.directory) as temporary:
            path = Path(temporary) / 'invitation.json'
            path.write_text(invitation_json, encoding='utf-8')
            pair(self.directory, path)
        self.disconnect()

    def forget(self):
        self.disconnect()
        self.credential.unlink(missing_ok=True)

    def disconnect(self):
        self.client = self.session = self.request = self.claim = None
        self.heartbeat_at = 0

    def _connect(self):
        record = read_json(self.credential)
        agent = local_agent_id(self.directory)
        if record.get('version') != 1 or record.get('agent_id') != agent:
            raise ValueError('Credentials do not belong to this installation.')
        client = AgentClient(record['endpoint'], record['ca_pem'], record['engine_id'])
        result = client.call('connect', {'agent_id': agent, 'credential': record['credential'],
                                         'versions': [1], 'features': ['output']})
        session = result['session']
        client.call('outputs', {'agent_id': agent, 'outputs': [
            {'driver': DRIVER, 'device_key': DEVICE_KEY, 'width': WIDTH, 'height': HEIGHT,
             'pixel_format': 'rgb565-be'}]}, session)
        self.client, self.session = client, session
        self.request = {'agent_id': agent, 'driver': DRIVER, 'device_key': DEVICE_KEY}
        self.heartbeat_at = monotonic() + 15

    def poll(self):
        if self.claim is not None:
            raise RuntimeError('Complete the current frame before polling again.')
        if self.client is None:
            self._connect()
        if monotonic() >= self.heartbeat_at:
            self._call('heartbeat', {'agent_id': self.request['agent_id']})
            self.heartbeat_at = monotonic() + 15
        result = self._call('frame-poll', self.request)['frame']
        if result is None:
            return None
        pixels = b64decode(result['pixels'], validate=True)
        if len(pixels) != WIDTH * HEIGHT * 2:
            raise ValueError('Frame size does not match the phone display.')
        claim = {**self.request, 'frame_id': result['frame_id'], 'revision': result['revision']}
        try:
            self._call('frame-claim', claim)
        except StudioError as exc:
            if exc.code == 'superseded_frame':
                return None
            raise
        self.claim = claim
        return pixels

    def receive(self):
        self.status = None
        try:
            return self.poll()
        except (StudioError, OSError, HTTPException, ValueError, KeyError, TypeError) as error:
            self.status = error_message(error)
            return None

    def complete(self, displayed):
        claim, self.claim = self.claim, None
        if claim is None:
            return False
        try:
            self._call('frame-result', {**claim, 'written': bool(displayed)})
        except StudioError as exc:
            if exc.code == 'superseded_frame':
                return False
            raise
        return bool(displayed)

    def _call(self, action, body):
        try:
            return self.client.call(action, body, self.session)
        except StudioError as exc:
            if exc.code != 'superseded_frame':
                self.disconnect()
            raise
        except (OSError, HTTPException):
            self.disconnect()
            raise


def error_message(error):
    if isinstance(error, ssl.SSLError):
        return 'Server TLS verification failed. Check the server certificate and name.'
    if isinstance(error, StudioError):
        if error.code == 'session_expired':
            return 'Server session expired. Reconnecting…'
        if error.status in (401, 403):
            return 'Server rejected the connection or invitation. Check pairing in Studio.'
    if isinstance(error, (OSError, HTTPException)):
        return 'Server unreachable. Reconnecting…'
    return 'Could not read a valid invitation or dashboard frame.'
