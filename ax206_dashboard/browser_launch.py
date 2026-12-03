"""Open the installed engine's Browser Studio in the user's default browser."""

import argparse
import ctypes as ct
from ctypes import wintypes as wt
from http.client import HTTPConnection, HTTPException
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

from ax206_dashboard.service_data import PRODUCT, read_json
from ax206_dashboard.service_manage import _known_folder, _service
from ax206_dashboard.windows_service import RUNNING, ServiceStatus
from ax206_dashboard.sensor_setup import kernel_api


class ServiceProcessStatus(ServiceStatus):
    _fields_ = [('process_id', wt.DWORD), ('service_flags', wt.DWORD)]


def service_pid():
    with _service(4) as (api, handle):  # SERVICE_QUERY_STATUS
        if not handle:
            raise OSError('The AX206 Windows service is not installed.')
        query = api.QueryServiceStatusEx
        query.argtypes = (wt.HANDLE, wt.DWORD, ct.POINTER(ServiceProcessStatus), wt.DWORD, ct.POINTER(wt.DWORD))
        query.restype = wt.BOOL
        status = ServiceProcessStatus()
        if not query(handle, 0, ct.byref(status), ct.sizeof(status), ct.byref(wt.DWORD())):
            raise ct.WinError(ct.get_last_error())
        if status.state != RUNNING or not status.process_id:
            raise OSError('Start the AX206 Windows service before opening Browser Studio.')
        return status.process_id


def browser_url():
    pid = service_pid()
    discovery = _known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97') / PRODUCT / 'discovery' / 'browser.json'
    try:
        record = read_json(discovery)
    except (OSError, ValueError) as exc:
        raise OSError('The installed service has not published its browser address.') from exc
    if (not isinstance(record, dict) or record.get('version') != 1 or record.get('pid') != pid
            or type(record.get('port')) is not int or not 1024 <= record['port'] <= 65535):
        raise OSError('The installed service has not published its current browser address.')
    port = record['port']
    connection = HTTPConnection('127.0.0.1', port, timeout=2)
    try:
        connection.request('GET', '/')
        response = connection.getresponse()
        head = response.read(4096)
        available = response.status == 200 and any(
            title in head for title in (b'<title>AX206 Studio</title>', b'<title>AX206 Dashboard Studio</title>')
        )
    except (OSError, HTTPException) as exc:
        raise OSError('The installed Browser Studio listener is unavailable.') from exc
    finally:
        connection.close()
    if not available or service_pid() != pid:
        raise OSError('The installed Browser Studio listener is unavailable.')
    return f'http://127.0.0.1:{port}/'


def open_studio(section=''):
    os.startfile(browser_url() + section)


def tray_folder():
    return Path(os.environ['LOCALAPPDATA']) / 'SigmaRecon' / 'AX206 Service Tray'


def desktop_preferences():
    try:
        pid = service_pid()
        root = _known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97') / PRODUCT / 'discovery'
        record = read_json(root / 'general.json')
    except (OSError, ValueError):
        return None
    if (isinstance(record, dict) and record.get('version') == 1 and record.get('pid') == pid
            and all(type(record.get(key)) is bool for key in ('start_minimized', 'keep_in_tray'))
            and type(record.get('browser_until')) in (int, float)):
        return record
    return None


def wait_for_tray(timeout=4):
    deadline = monotonic() + timeout
    kernel = kernel_api()
    kernel.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
    kernel.OpenProcess.restype = wt.HANDLE
    while monotonic() < deadline:
        try:
            pid = read_json(tray_folder() / 'ready.json')['pid']
            if type(pid) is int and 0 < pid < 2**32:
                process = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
                if process:
                    try:
                        if kernel.WaitForSingleObject(process, 0) == 258:  # WAIT_TIMEOUT
                            return True
                    finally:
                        kernel.CloseHandle(process)
        except (OSError, ValueError, KeyError, TypeError):
            pass
        sleep(.1)
    return False


def start_tray():
    python = Path(sys.executable)
    windowed = python.with_name('pythonw.exe')
    subprocess.Popen([str(windowed if windowed.is_file() else python), '-m', 'ax206_dashboard.service_tray'],
                     cwd=Path(__file__).resolve().parent.parent, creationflags=subprocess.CREATE_NO_WINDOW)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--print-url', action='store_true', help='show the active loopback address')
    args = parser.parse_args()
    try:
        if os.name != 'nt':
            raise OSError('The Browser Studio launcher requires Windows.')
        if args.print_url:
            print(browser_url())
        else:
            try:
                preferences = desktop_preferences()
                start_tray()
                if preferences and preferences['start_minimized'] and wait_for_tray():
                    return 0
            except OSError as exc:
                print(f'Browser Studio tray: {exc}', file=sys.stderr)
            open_studio()
        return 0
    except OSError as exc:
        print(f'Browser Studio: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
