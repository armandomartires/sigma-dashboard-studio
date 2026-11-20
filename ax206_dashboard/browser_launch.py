"""Open the installed engine's Browser Studio in the user's default browser."""

import argparse
import ctypes as ct
from ctypes import wintypes as wt
from http.client import HTTPConnection, HTTPException
import os
import sys

from ax206_dashboard.service_data import PRODUCT, read_json
from ax206_dashboard.service_manage import _known_folder, _service
from ax206_dashboard.windows_service import RUNNING, ServiceStatus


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
        available = response.status == 200 and b'<title>AX206 Studio</title>' in response.read(4096)
    except (OSError, HTTPException) as exc:
        raise OSError('The installed Browser Studio listener is unavailable.') from exc
    finally:
        connection.close()
    if not available or service_pid() != pid:
        raise OSError('The installed Browser Studio listener is unavailable.')
    return f'http://127.0.0.1:{port}/'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--print-url', action='store_true', help='show the active loopback address')
    args = parser.parse_args()
    try:
        if os.name != 'nt':
            raise OSError('The Browser Studio launcher requires Windows.')
        url = browser_url()
        if args.print_url:
            print(url)
        else:
            os.startfile(url)
        return 0
    except OSError as exc:
        print(f'Browser Studio: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
