"""Exercise the standalone core from a desktop or embedded Python runtime."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from urllib.parse import urlencode

if __name__ == '__main__' and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, __version__ as pillow_version

from ax206_dashboard.compatibility import local_agent_id
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.service_data import stage_import
from ax206_dashboard.service_runtime import run_service
from ax206_dashboard.state_json import read_json, write_json
from ax206_dashboard.studio_http import browser_access


def request(port, path, expected, *, token=None, payload=None):
    headers = {'Authorization': f'Bearer {token}'} if token else {}
    method = 'GET'
    if payload is not None:
        method = 'POST'
        headers.update({'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{port}'})
    connection = HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        connection.request(method, '/api/v1/' + path, json.dumps(payload) if payload is not None else None, headers)
        response = connection.getresponse()
        body = response.read()
        if response.status != expected:
            raise RuntimeError(f'{method} {path} returned HTTP {response.status}, expected {expected}.')
        if response.headers.get_content_type() == 'application/json':
            return json.loads(body)
        return body
    finally:
        connection.close()


@contextmanager
def standalone(root):
    def no_hardware(state):
        return LocalAgent(local_agent_id(state))

    stopped, ready = Event(), Event()
    started = monotonic()
    with ThreadPoolExecutor(max_workers=1) as executor:
        worker = executor.submit(run_service, root / 'config' / 'service.json', stopped, ready.set,
                                 identity={'probe': 'mobile-runtime'}, agent_factory=no_hardware,
                                 ownership=nullcontext, enable_browser=True)
        worker.add_done_callback(lambda _: ready.set())
        try:
            if not ready.wait(15):
                raise TimeoutError('Standalone engine did not initialize in 15 seconds.')
            if worker.done():
                worker.result()
                raise RuntimeError('Standalone engine exited during startup.')
            startup_ms = round((monotonic() - started) * 1000)
            browser = read_json(root / 'state' / 'service-verification.json')['browser']
            if browser['state'] != 'listening':
                raise RuntimeError('Standalone engine did not start loopback Studio.')
            port = browser['port']
            code = browser_access(root / 'state')
            token = request(port, 'session', 201, payload={'access_code': code})['token']
            yield port, token, startup_ms
        finally:
            stopped.set()
        worker.result()


def preview(port, token, document):
    start = monotonic()
    png = request(port, 'preview-draft', 200, token=token, payload={'document': document})
    with Image.open(BytesIO(png)) as image:
        if image.format != 'PNG' or image.size != (480, 320):
            raise RuntimeError('Standalone preview did not return a 480×320 PNG.')
        image.load()
    return png, round((monotonic() - start) * 1000)


def probe(parent=None):
    """Run in a temporary subdirectory of the host app's private storage."""
    with TemporaryDirectory(prefix='ax206-mobile-', dir=parent) as scratch:
        root = Path(scratch).resolve() / 'standalone'
        stage_import(root, root)
        write_json(root / 'state' / 'plugins.json', {'weather': {'enabled': False}})
        document = {
            'format': 'ax206-canvas', 'version': 1, 'name': 'Mobile feasibility', 'size': [480, 320],
            'widgets': [{'id': 'probe', 'kind': 'READOUT', 'label': 'Probe', 'value': '17', 'unit': 'V',
                         'x': 0, 'y': 0, 'w': 240, 'h': 120, 'style': {'version': 1, 'align': 'left'}}],
        }
        with standalone(root) as (port, token, startup_ms):
            saved = request(port, 'library/canvases', 201, token=token, payload={'document': document})
            png, preview_ms = preview(port, token, saved['document'])
            blank, _ = preview(port, token, {**saved['document'], 'widgets': []})
            if png == blank:
                raise RuntimeError('Standalone preview did not render the probe widget.')

        with standalone(root) as (port, token, restart_ms):
            path = 'library/canvas?' + urlencode({'id': saved['id']})
            reopened = request(port, path, 200, token=token)
            if reopened != saved:
                raise RuntimeError('Canvas did not reopen unchanged after engine restart.')
            reopened_png, _ = preview(port, token, reopened['document'])
            if reopened_png != png:
                raise RuntimeError('Reopened canvas did not render the same preview.')

        return {
            'platform': sys.platform, 'machine': platform.machine(),
            'python': platform.python_version(), 'pillow': pillow_version,
            'startup_ms': startup_ms, 'restart_ms': restart_ms, 'preview_ms': preview_ms,
            'preview_bytes': len(png),
            'library_bytes': sum(path.stat().st_size for path in (root / 'library').rglob('*') if path.is_file()),
            'canvas_reopened': True,
        }


if __name__ == '__main__':
    print(json.dumps(probe(), indent=2))
