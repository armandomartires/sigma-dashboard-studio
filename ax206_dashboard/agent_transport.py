"""Agent-initiated HTTPS enrollment and connection protocol, independent of Studio."""

from http.client import HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from functools import partial
import json
from pathlib import Path
import ssl
from threading import BoundedSemaphore, Lock, Thread
from urllib.parse import urlsplit

from ax206_dashboard.protocol_error import StudioError


PREFIX = '/agent/v1/'
LIMIT = 8192


class AgentServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 8

    def __init__(self, authority, host, port, certificate, key):
        self.authority = authority
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.context.load_cert_chain(certificate, key)
        self.slots = BoundedSemaphore(8)
        self.traffic_lock = Lock()
        self.traffic = {'received_json_bytes': 0, 'sent_json_bytes': 0, 'requests': 0,
                        'frames_returned': 0, 'encoded_frame_bytes': 0}
        super().__init__((host, port), AgentHandler)
        self.thread = Thread(target=self.serve_forever, kwargs={'poll_interval': .1}, daemon=True)
        self.thread.start()

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            request.settimeout(5)
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            # Handshake inside a bounded worker: an idle peer cannot block accept.
            with self.context.wrap_socket(request, server_side=True) as encrypted:
                self.finish_request(encrypted, address)
        except (OSError, ValueError):
            pass
        finally:
            self.shutdown_request(request)
            self.slots.release()

    def close(self):
        self.authority.close()
        self.shutdown()
        self.server_close()
        self.thread.join(timeout=1)

    def traffic_snapshot(self):
        with self.traffic_lock:
            return dict(self.traffic)


class AgentHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def send_json(self, status, document):
        payload = json.dumps(document, allow_nan=False).encode()
        with self.server.traffic_lock:
            self.server.traffic['sent_json_bytes'] += len(payload)
            if isinstance(document.get('frame'), dict):
                self.server.traffic['frames_returned'] += 1
                self.server.traffic['encoded_frame_bytes'] += len(document['frame']['pixels'])
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        try:
            if self.headers.get_all('Origin'):
                raise StudioError(403, 'agent_only', 'Browser requests are not accepted here.')
            lengths = self.headers.get_all('Content-Length', [])
            if (len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 5 or
                    int(lengths[0]) > (65536 if self.path == PREFIX + 'samples' else LIMIT) or self.headers.get('Transfer-Encoding') or
                    self.headers.get_content_type() != 'application/json'):
                raise StudioError(400, 'invalid_body', 'Send a bounded JSON object.')
            try:
                payload = self.rfile.read(int(lengths[0]))
                with self.server.traffic_lock:
                    self.server.traffic['received_json_bytes'] += len(payload)
                    self.server.traffic['requests'] += 1
                body = json.loads(payload)
            except (ValueError, RecursionError):
                raise StudioError(400, 'invalid_body', 'Send a JSON object.') from None
            if not isinstance(body, dict):
                raise StudioError(400, 'invalid_body', 'Send a JSON object.')
            authority = self.server.authority
            if self.path == PREFIX + 'enroll':
                result = authority.enroll(body)
            elif self.path == PREFIX + 'connect':
                result = authority.connect(body)
            elif self.path in tuple(PREFIX + name for name in
                                   ('heartbeat', 'samples', 'outputs', 'frame-poll', 'frame-claim', 'frame-result')):
                headers = self.headers.get_all('Authorization', [])
                token = headers[0][7:] if len(headers) == 1 and headers[0].startswith('Bearer ') else ''
                action = self.path[len(PREFIX):]
                if action == 'samples':
                    result = authority.ingest(body, token)
                elif action == 'heartbeat':
                    result = authority.heartbeat(body, token)
                else:
                    result = authority.output_request(action, body, token)
            else:
                raise StudioError(404, 'not_found', 'This agent resource does not exist.')
            self.send_json(200, result)
        except StudioError as exc:
            self.send_json(exc.status, {'error': {'code': exc.code, 'message': str(exc)}})
        except (OSError, ValueError):
            self.send_json(503, {'error': {'code': 'pairing_unavailable', 'message': 'Pairing is unavailable.'}})


class AgentClient:
    def __init__(self, endpoint, ca_pem, engine_id):
        parts = urlsplit(endpoint)
        if (parts.scheme != 'https' or not parts.hostname or parts.username is not None or
                parts.password is not None or parts.path not in ('', '/') or parts.query or parts.fragment):
            raise ValueError('Use an HTTPS engine origin without a path or credentials.')
        self.host, self.port = parts.hostname, parts.port or 443
        self.engine_id = engine_id
        # Explicit out-of-band trust, with normal chain, expiry and hostname checks.
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.context.load_verify_locations(cadata=ca_pem)

    def call(self, action, body, session=None):
        headers = {'Content-Type': 'application/json'}
        if session:
            headers['Authorization'] = 'Bearer ' + session
        # The agent listener is IPv4. On Windows, localhost's unreachable ::1
        # can add seconds to every poll/claim/result. Binding the local source
        # avoids that fallback while preserving TLS verification of localhost.
        source = ('127.0.0.1', 0) if self.host == 'localhost' else None
        client = HTTPSConnection(self.host, self.port, context=self.context, timeout=5, source_address=source)
        try:
            client.request('POST', PREFIX + action, json.dumps(body, allow_nan=False), headers)
            response = client.getresponse()
            limit = 1500000 if action == 'frame-poll' else LIMIT
            if action == 'frame-poll' and body.get('driver') == 'windows-overlay':
                from ax206_dashboard.screen_overlay import MAX_OVERLAY_PNG

                limit = ((MAX_OVERLAY_PNG + 2) // 3) * 4 + 8192
            payload = response.read(limit + 1)
            if len(payload) > limit:
                raise ValueError('Agent response exceeds the protocol limit.')
            result = json.loads(payload)
            if not isinstance(result, dict):
                raise ValueError('Invalid agent response envelope.')
            if response.status != 200:
                error = result.get('error', {})
                if not isinstance(error, dict):
                    raise ValueError('Invalid agent error response.')
                raise StudioError(response.status, error.get('code', 'request_failed'),
                                  error.get('message', 'Agent request failed.'))
            if action in ('enroll', 'connect') and result.get('engine_id') != self.engine_id:
                raise ValueError('The engine identity does not match the enrollment.')
            if (type(result.get('version')) is not int or result['version'] != 1 or
                    result.get('agent_id') != body.get('agent_id')):
                raise ValueError('Invalid agent protocol response.')
            if action == 'connect':
                from ax206_dashboard.pairing import secret

                permissions = result.get('permissions')
                expected = ['connect', *dict.fromkeys(body.get('features', []))]
                if not secret(result.get('session')) or permissions != expected:
                    raise ValueError('Invalid agent connection response.')
            return result
        finally:
            client.close()


def service_listener(state, engine_id, config):
    """Opt-in listener; absence preserves the qualified loopback-only service."""
    _, start = prepare_service_listener(state, engine_id, config)
    return start() if start is not None else None


def prepare_service_listener(state, engine_id, config):
    """Read the paired catalog once, independently of opening the listener socket."""
    if config is None:
        return None, None
    if (not isinstance(config, dict) or set(config) != {'host', 'port', 'certificate', 'key'} or
            not isinstance(config['host'], str) or not config['host'] or
            type(config['port']) is not int or not 1024 <= config['port'] <= 65535):
        raise ValueError('Invalid pairing listener configuration.')
    for name in ('certificate', 'key'):
        if not isinstance(config[name], str) or not Path(config[name]).is_absolute():
            raise ValueError('Pairing certificate and key paths must be absolute.')
    from ax206_dashboard.pairing import PairingAuthority

    authority = PairingAuthority(state, engine_id)
    return authority, partial(AgentServer, authority, config['host'], config['port'],
                              config['certificate'], config['key'])
