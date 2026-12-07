"""Bounded loopback HTTP transport for the Windows Studio operator."""

from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import re
from secrets import compare_digest, token_urlsafe
import socket
from threading import BoundedSemaphore, Lock, Thread
import time
from urllib.parse import parse_qs, urlsplit

from ax206_dashboard.service_data import read_json, write_json
from ax206_dashboard.studio_api import StudioError, source_reference
from ax206_dashboard.weather import WeatherClient


log = logging.getLogger('ax206_dashboard.service.browser')
API = '/api/v1'
ASSETS = {
    '/': ('studio_page.html', 'text/html; charset=utf-8'),
    '/studio.css': ('studio_page.css', 'text/css; charset=utf-8'),
    '/studio.js': ('studio_page.js', 'text/javascript; charset=utf-8'),
    '/designer.js': ('studio_designer.js', 'text/javascript; charset=utf-8'),
    '/authoring.js': ('studio_authoring.js', 'text/javascript; charset=utf-8'),
    '/settings.js': ('studio_settings.js', 'text/javascript; charset=utf-8'),
    '/brand/mark.png': ('brand/mark-dark.png', 'image/png'),
    **{f'/brand/{name}.svg': (f'brand/icons/{name}.svg', 'image/svg+xml')
       for name in ('menu', 'monitor', 'edit-pencil', 'frame-select', 'database', 'settings',
                    'align-left', 'align-center', 'align-right', 'align-top', 'align-middle', 'align-bottom')},
    **{f'/fonts/{name}.ttf': (f'fonts/{name}.ttf', 'font/ttf')
       for name in ('Rajdhani-SemiBold', 'ShareTechMono-Regular', 'Orbitron-Medium')},
}
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}\Z')
COMMAND_ID = re.compile(r'[A-Za-z0-9_-]{16,80}\Z')
CANVAS_BODY_LIMIT = 8 * 1024 * 1024


def browser_access(state, *, create=False):
    path = state / 'browser-access.json'
    try:
        document = read_json(path)
    except FileNotFoundError:
        if not create:
            raise ValueError('Start the service once to provision browser access.') from None
        document = {'version': 1, 'access_code': token_urlsafe(32)}
        write_json(path, document)
    if (not isinstance(document, dict) or document.get('version') != 1 or
            not isinstance(document.get('access_code'), str) or not TOKEN.fullmatch(document['access_code'])):
        raise ValueError('Invalid browser access file.')
    return document['access_code']


class StudioServer(ThreadingHTTPServer):
    request_queue_size = 16
    daemon_threads = True

    def __init__(self, api, access_code, port, *, pairing=None, settings=None):
        self.api = api
        self.pairing = pairing
        self.settings = settings
        self.access_code = access_code
        self.sessions = OrderedDict()
        self.session_lock = Lock()
        self.slots = BoundedSemaphore(16)
        self.previews = BoundedSemaphore(2)
        self.weather_searches = BoundedSemaphore(1)
        self.assets = {url: ((Path(__file__).parent / file).read_bytes(), mime)
                       for url, (file, mime) in ASSETS.items()}
        super().__init__(('127.0.0.1', port), StudioHandler)
        self.host = f'127.0.0.1:{self.server_port}'
        self.origin = f'http://{self.host}'
        self.thread = Thread(target=self.serve_forever, kwargs={'poll_interval': .1}, daemon=True)
        self.thread.start()

    def server_bind(self):
        exclusive = getattr(socket, 'SO_EXCLUSIVEADDRUSE', None)
        if exclusive is not None:
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        super().server_bind()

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
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def unlock(self, code):
        if not isinstance(code, str) or not TOKEN.fullmatch(code) or not compare_digest(code, self.access_code):
            raise StudioError(401, 'invalid_access_code', 'The browser access code was not accepted.')
        key = token_urlsafe(32)
        with self.session_lock:
            self.sessions[key] = time.monotonic() + 12 * 3600
            if len(self.sessions) > 32:
                self.sessions.popitem(last=False)
        return {'token': key}

    def authorize(self, header):
        if header.startswith('Bearer '):
            with self.session_lock:
                if self.sessions.get(header[7:], 0) > time.monotonic():
                    return
        raise StudioError(401, 'session_required', 'Unlock this browser to use Studio.')

    def close(self):
        self.shutdown()
        self.server_close()
        self.thread.join(timeout=1)


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass  # Never send credentials, query parameters or local filenames to access logs.

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def send(self, status, content, mime='application/json; charset=utf-8'):
        data = content if isinstance(content, bytes) else json.dumps(content, allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; img-src 'self' blob:; object-src 'none'; base-uri 'none'; "
                         "frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(data)

    def body(self, limit=8192):
        length = self.headers.get_all('Content-Length', [])
        if len(length) != 1 or not re.fullmatch(r'[0-9]{1,10}', length[0]) or self.headers.get('Transfer-Encoding'):
            raise StudioError(400, 'invalid_body', 'Specify a valid JSON body length.')
        if int(length[0]) > limit:
            raise StudioError(413, 'body_too_large', 'This request exceeds the body limit.')
        if self.headers.get_content_type() != 'application/json':
            raise StudioError(415, 'json_required', 'Send an application/json request.')
        try:
            body = json.loads(self.rfile.read(int(length[0])).decode('utf-8'))
        except (ValueError, RecursionError) as exc:
            raise StudioError(400, 'invalid_body', 'Send a valid JSON object.') from exc
        if not isinstance(body, dict):
            raise StudioError(400, 'invalid_body', 'Send a valid JSON object.')
        return body

    def dispatch(self):
        try:
            self.route()
        except (ConnectionError, TimeoutError):
            return
        except StudioError as exc:
            try:
                self.send(exc.status, {'error': {'code': exc.code, 'message': str(exc)}})
            except (ConnectionError, TimeoutError):
                pass
        except (OSError, ValueError):
            log.exception('Local Studio request failed.')
            try:
                self.send(500, {'error': {'code': 'request_failed', 'message': 'Studio could not finish the request.'}})
            except (ConnectionError, TimeoutError):
                pass

    def route(self):
        server = self.server
        if self.headers.get_all('Host', []) != [server.host]:
            raise StudioError(403, 'invalid_host', 'Use the configured Studio loopback address.')
        origin = self.headers.get_all('Origin', [])
        if origin != [server.origin] and (origin or self.command == 'POST'):
            raise StudioError(403, 'invalid_origin', 'Use Studio from its own browser origin.')
        if len(self.path) > 2048 or not self.path.startswith('/') or self.path.startswith('//'):
            raise StudioError(400, 'invalid_path', 'Use a Studio resource path.')
        path = urlsplit(self.path)
        if self.command == 'GET' and path.path in server.assets:
            payload, mime = server.assets[path.path]
            return self.send(200, payload, mime)
        if self.command == 'POST' and path.path == API + '/session':
            return self.send(201, server.unlock(self.body().get('access_code')))
        if not path.path.startswith(API + '/'):
            raise StudioError(404, 'not_found', 'This Studio resource does not exist.')
        authorization = self.headers.get_all('Authorization', [])
        server.authorize(authorization[0] if len(authorization) == 1 else '')
        api = server.api
        resource = path.path[len(API) + 1:]
        settings = server.settings
        if settings is not None:
            if resource in ('settings/startup', 'settings/presence'):
                if settings.desktop is None:
                    raise StudioError(503, 'desktop_unavailable', 'The Windows tray connection is unavailable.')
                if resource == 'settings/startup':
                    return self.send(200, settings.desktop.startup(self.body() if self.command == 'POST' else None))
                if self.command == 'POST':
                    return self.send(200, settings.desktop.presence(self.body()))
            if resource == 'settings' and self.command == 'POST':
                return self.send(200, settings.update(self.body()))
            if self.command == 'GET':
                if resource == 'settings':
                    return self.send(200, settings.snapshot())
                if resource == 'settings/export':
                    return self.send(200, settings.export())
                if resource == 'settings/about':
                    return self.send(200, settings.about())
                if resource == 'settings/log':
                    return self.send(200, settings.tail())
        if resource in ('agents', 'agent-invitations', 'agent-revoke'):
            if server.pairing is None:
                raise StudioError(503, 'pairing_disabled', 'The encrypted agent listener is not enabled.')
            if self.command == 'GET' and resource == 'agents':
                return self.send(200, {'agents': server.pairing.inventory()})
            if self.command == 'POST' and resource == 'agent-invitations':
                return self.send(201, server.pairing.invite(self.body().get('expires_in', 300)))
            if self.command == 'POST' and resource == 'agent-revoke':
                return self.send(200, server.pairing.revoke(self.body().get('agent_id')))
            raise StudioError(404, 'not_found', 'This pairing resource does not exist.')
        if self.command == 'POST' and resource in ('push', 'stop', 'push-draft', 'push-mosaic', 'retry-slice',
                                                   'remove-display', 'configure-display', 'identify-display', 'reconnect-display',
                                                   'add-screen-overlay', 'configure-screen-overlay'):
            key = self.headers.get('Idempotency-Key', '')
            if not COMMAND_ID.fullmatch(key):
                raise StudioError(400, 'invalid_command_key', 'Provide a unique Idempotency-Key for each action.')
            limit = CANVAS_BODY_LIMIT if resource in ('push-draft', 'push-mosaic') else 8192
            return self.send(200, api.submit(resource, key, self.body(limit)))
        if self.command == 'POST' and resource == 'preview-draft':
            if not server.previews.acquire(blocking=False):
                raise StudioError(503, 'preview_busy', 'Preview rendering is busy. Try again.')
            try:
                pixels = api.preview_draft(self.body(CANVAS_BODY_LIMIT))
            finally:
                server.previews.release()
            return self.send(200, pixels, 'image/png')
        if self.command == 'POST' and resource == 'library/mosaics':
            return self.send(200, api.mosaic.save(self.body()))
        if self.command == 'POST' and resource == 'mosaic/geometry':
            return self.send(200, api.mosaic.draft_geometry(self.body()))
        if self.command == 'POST' and resource == 'library/canvases':
            request = self.body(CANVAS_BODY_LIMIT)
            saved = api.authoring_library.save(request)
            return self.send(201 if 'id' not in request else 200, saved)
        if self.command == 'POST' and resource == 'library/widgets':
            request = self.body(CANVAS_BODY_LIMIT)
            return self.send(200 if 'id' in request else 201, api.authoring_library.save_widget(request))
        if self.command == 'POST' and resource == 'library/defaults':
            return self.send(200, api.authoring_library.save_defaults(self.body()))
        if self.command == 'POST' and resource == 'library/plugins':
            return self.send(200, api.plugins.update(self.body()))
        if self.command == 'GET':
            query = parse_qs(path.query, max_num_fields=8)
            if resource in ('status', 'inventory'):
                return self.send(200, api.status())
            if resource == 'sources':
                keys = ('agent_id', 'plugin_id', 'source_id')
                selected = (source_reference(*(query.get(key, [''])[0] for key in keys))
                            if any(key in query for key in keys) else None)
                return self.send(200, api.sources(selected))
            if resource == 'sources/used-by':
                return self.send(200, api.source_usage(*(query.get(key, [''])[0]
                                                        for key in ('agent_id', 'plugin_id', 'source_id'))))
            if resource == 'designs':
                return self.send(200, {'designs': [{'id': key, 'name': design['name']} for key, design in api.designs()]})
            if resource == 'library/canvases':
                return self.send(200, {'canvases': api.authoring_library.list()})
            if resource == 'library/canvas':
                return self.send(200, api.authoring_library.read(query.get('id', [''])[0]))
            if resource == 'library/widgets':
                return self.send(200, {'widgets': [row for _, row in api.authoring_library.widgets()]})
            if resource == 'library/defaults':
                return self.send(200, api.authoring_library.defaults())
            if resource == 'library/plugins':
                return self.send(200, api.plugins.snapshot())
            if resource == 'library/mosaics':
                return self.send(200, api.mosaic.snapshot())
            if resource == 'mosaic/layouts':
                return self.send(200, api.mosaic.layouts())
            if resource == 'weather/places':
                client = api.plugins.weather_search_client() if settings is not None else WeatherClient()
                city = query.get('query', [''])[0]
                country = query.get('country_code', [''])[0].upper()
                if not 2 <= len(city.strip()) <= 100 or country and not re.fullmatch(r'[A-Z]{2}', country):
                    raise StudioError(400, 'invalid_place_search', 'Enter a city and an optional two-letter country code.')
                if not server.weather_searches.acquire(blocking=False):
                    raise StudioError(503, 'weather_search_busy', 'A city search is in progress. Try again.')
                try:
                    places = client.search(city, country)
                except (OSError, ValueError) as exc:
                    raise StudioError(502, 'weather_search_failed', 'The city search did not return a result. Try again.') from exc
                finally:
                    server.weather_searches.release()
                return self.send(200, {'places': places})
            if resource == 'events':
                after = query.get('after', ['0'])[0]
                if not re.fullmatch(r'[0-9]{1,16}', after):
                    raise StudioError(400, 'invalid_cursor', 'Use a nonnegative event cursor.')
                return self.send(200, api.changes(query.get('epoch', [''])[0], int(after)))
            if resource in ('preview', 'display-preview'):
                if not server.previews.acquire(blocking=False):
                    raise StudioError(503, 'preview_busy', 'Preview rendering is busy. Try again.')
                try:
                    reference = (query.get('device_key', [''])[0], query.get('agent_id', [None])[0],
                                 query.get('driver', [None])[0])
                    pixels = (api.display_preview(*reference) if resource == 'display-preview'
                              else api.preview(query.get('design_id', [''])[0], *reference))
                finally:
                    server.previews.release()
                return self.send(200, pixels, 'image/png')
        raise StudioError(404, 'not_found', 'This Studio resource does not exist.')
