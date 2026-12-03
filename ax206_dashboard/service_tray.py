"""Windows notification-area controls for the installed AX206 service."""

from base64 import b64encode
from contextlib import suppress
import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from time import monotonic

from ax206_dashboard.browser_launch import desktop_preferences, open_studio, tray_folder
from ax206_dashboard.desktop import TrayIcon
from ax206_dashboard.sensor_setup import driver_installed, kernel_api, launch_elevated
from ax206_dashboard.service_manage import _known_folder, _status
from ax206_dashboard.service_data import PRODUCT
from ax206_dashboard.windows_service import RUNNING, START_PENDING, STOP_PENDING, STOPPED
from ax206_dashboard.windows_startup import SingleInstance
from ax206_dashboard.windows_idle import ConsoleIdleReporter
from ax206_dashboard.state_json import write_json


TITLE = 'AX206 Browser Studio'
ENTRIES = (
    ('Open Browser Studio', 'studio'),
    ('Open Overlay Controls', 'overlay'),
    ('Data Source Settings', 'source-settings'), ('Windows Service Settings', 'service-settings'),
    ('Enable Hardware Sensors', 'enable-hardware'),
    ('Apply Windows Startup Setting', 'apply-startup'),
    ('Service Status', 'status'), ('Start Service', 'start'), ('Restart Service', 'restart'), ('Stop Service', 'stop'),
    ('Exit Tray', 'quit'),
)
SECTIONS = {'studio': '', 'source-settings': '#plugin-settings'}
STATES = {RUNNING: 'Running', STOPPED: 'Stopped', START_PENDING: 'Starting', STOP_PENDING: 'Stopping'}
SERVICE_ACTION_STATES = {'start': STOPPED, 'restart': RUNNING, 'stop': RUNNING}


def notice(message, flags=0x40):
    user = ct.WinDLL('user32', use_last_error=True)
    user.MessageBoxW.argtypes = (wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT)
    user.MessageBoxW.restype = ct.c_int
    return user.MessageBoxW(None, message, TITLE, flags | 0x00010000)


def state_name(status):
    return 'Not installed' if status is None else STATES.get(status.state, 'Unavailable')


def disabled_service_actions():
    try:
        state = getattr(_status(), 'state', None)
    except OSError:
        state = None
    return frozenset(action for action, required in SERVICE_ACTION_STATES.items() if required != state)


def manage(action):
    if action not in ('start', 'restart', 'stop', 'manual-start', 'delayed-start'):
        raise ValueError('Unsupported service action.')
    programs = _known_folder('905e63b6-c1bf-494e-b29c-65b732d3d21a')
    runtime = programs / PRODUCT / 'runtime' / 'python.exe'
    quoted = str(runtime).replace("'", "''")
    script = f"& '{quoted}' -I -B -m ax206_dashboard.service_manage {action}; exit $LASTEXITCODE"
    encoded = b64encode(script.encode('utf-16-le')).decode('ascii')
    powershell = Path(os.environ['SystemRoot']) / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
    kernel = kernel_api()
    process = launch_elevated(powershell, ['-NoProfile', '-NonInteractive', '-EncodedCommand', encoded])
    try:
        if kernel.WaitForSingleObject(process, 90_000) != 0:
            raise OSError('The service command is still pending. Check Service Status.')
        code = wt.DWORD()
        if not kernel.GetExitCodeProcess(process, ct.byref(code)) or code.value:
            raise OSError('The service command failed. Check Windows Services or the engine log.')
    finally:
        kernel.CloseHandle(process)


def enable_hardware():
    if not driver_installed():
        raise OSError('PawnIO is missing. Enable Hardware Sensors in Desktop Studio to install it.')
    programs = _known_folder('905e63b6-c1bf-494e-b29c-65b732d3d21a')
    data = _known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97')
    runtime = programs / PRODUCT / 'runtime' / 'python.exe'
    config = data / PRODUCT / 'config' / 'service.json'
    process = launch_elevated(runtime, ['-I', '-B', '-m', 'ax206_dashboard.service_hardware',
                                        '--config', str(config), '--owner-pid', str(os.getpid())])
    kernel_api().CloseHandle(process)


def launch_overlay(*, background=False):
    args = [sys.executable, '-m', 'ax206_dashboard', 'overlay']
    if background:
        args.append('--background')
    subprocess.Popen(args, cwd=Path(__file__).resolve().parent.parent, creationflags=subprocess.CREATE_NO_WINDOW)


def dispatch(action):
    if action in SECTIONS:
        open_studio(SECTIONS[action])
    elif action == 'overlay':
        launch_overlay()
    elif action == 'service-settings':
        os.startfile(str(Path(os.environ['SystemRoot']) / 'System32' / 'services.msc'))
    elif action == 'enable-hardware':
        enable_hardware()
    elif action == 'apply-startup':
        request = startup_request()
        if request is None:
            notice('Choose a Windows startup setting in Browser Studio first.')
            return
        enable = request['enabled']
        caption = 'Delayed automatic' if enable else 'Manual'
        if notice(f'Change AX206 Dashboard Engine startup to {caption}?', 0x0134) == 6:
            if startup_request() != request:
                raise ValueError('The startup request changed or expired. Open Browser Studio to try again.')
            manage('delayed-start' if enable else 'manual-start')
            notice(f'AX206 Dashboard Engine startup is {caption}.')
    elif action == 'status':
        notice(f'AX206 Dashboard Engine: {state_name(_status())}.')
    elif action in SERVICE_ACTION_STATES:
        current = _status()
        if current is None:
            raise OSError('The AX206 Dashboard Engine service is not installed.')
        if current.state in (START_PENDING, STOP_PENDING):
            raise OSError('The service is changing state. Check Service Status and try again.')
        if current.state != SERVICE_ACTION_STATES[action]:
            notice(f'AX206 Dashboard Engine: {state_name(current)}.')
            return
        if action in ('stop', 'restart'):
            if notice(f'{action.capitalize()} the service? Dashboard output will pause.', 0x0134) != 6:
                return
            current = _status()
            if current is None or current.state != RUNNING:
                notice(f'AX206 Dashboard Engine: {state_name(current)}.')
                return
        manage(action)
        notice(f'AX206 Dashboard Engine: {state_name(_status())}.')


def startup_request():
    policy = desktop_preferences()
    request = policy.get('startup_request') if policy is not None else None
    if (isinstance(request, dict) and isinstance(request.get('id'), str)
            and type(request.get('enabled')) is bool
            and type(request.get('expires_at')) in (int, float)
            and request['expires_at'] > monotonic()):
        return request
    return None


def tray_lifetime(policy, seen_browser, *, now):
    if policy is None:
        return seen_browser, False
    present = policy['browser_until'] > now
    seen_browser = seen_browser or present
    return seen_browser, seen_browser and not present and not policy['keep_in_tray']


def main():
    if os.name != 'nt':
        print('The installed service tray requires Windows.', file=sys.stderr)
        return 1
    instance = SingleInstance(tray_folder())
    try:
        instance.folder.mkdir(parents=True, exist_ok=True)
        if not instance.acquire():
            return 0
        actions = Queue()
        report_idle = ConsoleIdleReporter()
        tray = TrayIcon(actions.put, name='AX206BrowserStudio', title=TITLE, entries=ENTRIES,
                        disabled_actions=disabled_service_actions)
        ready = instance.folder / 'ready.json'
        try:
            write_json(ready, {'pid': os.getpid()})
            from ax206_dashboard.desktop_overlay import overlay_installation

            if (overlay_installation() / 'pairing/credential.json').is_file():
                with suppress(OSError):
                    launch_overlay(background=True)
            seen_browser = False
            close_after = None
            while True:
                report_idle()
                now = monotonic()
                seen_browser, exit_tray = tray_lifetime(desktop_preferences(), seen_browser, now=now)
                if exit_tray:
                    if close_after is None:
                        close_after = now + 4
                    elif now >= close_after:
                        return 0
                else:
                    close_after = None
                try:
                    action = actions.get(timeout=1)
                except Empty:
                    instance.marker.unlink(missing_ok=True)
                    continue
                if action == 'quit':
                    return 0
                try:
                    dispatch(action)
                except (OSError, ValueError) as error:
                    notice(str(error), 0x30)
        finally:
            try:
                ready.unlink(missing_ok=True)
            finally:
                tray.close()
    except (OSError, ImportError, ValueError) as error:
        notice(f'The service tray could not start. {error}', 0x30)
        return 1
    finally:
        instance.close()


if __name__ == '__main__':
    raise SystemExit(main())
