"""Native SCM host for the headless AX206 engine."""

import argparse
import ctypes as ct
from ctypes import wintypes as wt
from hashlib import sha1
import os
from pathlib import Path
import signal
from struct import unpack
from threading import Event, Lock, Thread, Timer

from ax206_dashboard.service_names import SERVICE_NAME

STOPPED, START_PENDING, STOP_PENDING, RUNNING = 1, 2, 3, 4
SHUTDOWN_LIMIT = 20


def _event(message, *, error=False, event_id=1000):
    advapi = ct.WinDLL('advapi32', use_last_error=True)
    advapi.RegisterEventSourceW.argtypes = (wt.LPCWSTR, wt.LPCWSTR)
    advapi.RegisterEventSourceW.restype = wt.HANDLE
    advapi.ReportEventW.argtypes = (wt.HANDLE, wt.WORD, wt.WORD, wt.DWORD, wt.LPVOID, wt.WORD,
                                   wt.DWORD, ct.POINTER(wt.LPCWSTR), wt.LPVOID)
    advapi.DeregisterEventSource.argtypes = (wt.HANDLE,)
    handle = advapi.RegisterEventSourceW(None, SERVICE_NAME)
    if handle:
        try:
            strings = (wt.LPCWSTR * 1)(str(message)[:1800])
            advapi.ReportEventW(handle, 1 if error else 4, 0, event_id, None, 1, 0, strings, None)
        finally:
            advapi.DeregisterEventSource(handle)


def service_sid():
    # SCM encodes the uppercase service name as five little-endian SID subauthorities.
    digest = sha1(SERVICE_NAME.upper().encode('utf-16-le'), usedforsecurity=False).digest()
    return 'S-1-5-80-' + '-'.join(str(part) for part in unpack('<5I', digest))


def current_account_sid():
    advapi = ct.WinDLL('advapi32', use_last_error=True)
    kernel = ct.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.argtypes = ()
    kernel.GetCurrentProcess.restype = wt.HANDLE
    kernel.CloseHandle.argtypes = (wt.HANDLE,)
    kernel.LocalFree.argtypes = (wt.HLOCAL,)
    kernel.LocalFree.restype = wt.HLOCAL
    advapi.OpenProcessToken.argtypes = (wt.HANDLE, wt.DWORD, ct.POINTER(wt.HANDLE))
    advapi.GetTokenInformation.argtypes = (wt.HANDLE, ct.c_int, wt.LPVOID, wt.DWORD, ct.POINTER(wt.DWORD))
    advapi.ConvertSidToStringSidW.argtypes = (wt.LPVOID, ct.POINTER(wt.LPWSTR))

    token_query, token_user, insufficient_buffer = 0x0008, 1, 122
    token = wt.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), token_query, ct.byref(token)):
        raise ct.WinError(ct.get_last_error())
    try:
        size = wt.DWORD()
        if not advapi.GetTokenInformation(token, token_user, None, 0, ct.byref(size)):
            if ct.get_last_error() != insufficient_buffer:
                raise ct.WinError(ct.get_last_error())
        info = ct.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(token, token_user, info, size.value, ct.byref(size)):
            raise ct.WinError(ct.get_last_error())
        # TOKEN_USER begins with the SID pointer of its SID_AND_ATTRIBUTES member.
        user_sid = wt.LPVOID.from_buffer(info)
        account = wt.LPWSTR()
        if not advapi.ConvertSidToStringSidW(user_sid, ct.byref(account)):
            raise ct.WinError(ct.get_last_error())
        try:
            return account.value
        finally:
            kernel.LocalFree(ct.cast(account, wt.HLOCAL))
    finally:
        kernel.CloseHandle(token)


def _token_identity():
    account_sid = current_account_sid()
    expected_sid = service_sid()
    advapi = ct.WinDLL('advapi32', use_last_error=True)
    kernel = ct.WinDLL('kernel32', use_last_error=True)
    advapi.ConvertStringSidToSidW.argtypes = (wt.LPCWSTR, ct.POINTER(wt.LPVOID))
    advapi.CheckTokenMembership.argtypes = (wt.HANDLE, wt.LPVOID, ct.POINTER(wt.BOOL))
    kernel.LocalFree.argtypes = (wt.HLOCAL,)
    kernel.LocalFree.restype = wt.HLOCAL
    sid = wt.LPVOID()
    if not advapi.ConvertStringSidToSidW(expected_sid, ct.byref(sid)):
        raise ct.WinError(ct.get_last_error())
    try:
        member = wt.BOOL()
        if not advapi.CheckTokenMembership(None, sid, ct.byref(member)):
            raise ct.WinError(ct.get_last_error())
    finally:
        kernel.LocalFree(sid)
    return {'account_sid': account_sid, 'service_sid': expected_sid if member.value else None,
            'service_sid_enabled': bool(member.value)}


class ServiceStatus(ct.Structure):
    _fields_ = [(name, wt.DWORD) for name in ('service_type', 'state', 'controls', 'exit_code',
                                             'service_exit_code', 'checkpoint', 'wait_hint')]


def _dispatch(config):
    advapi = ct.WinDLL('advapi32', use_last_error=True)
    service_main_type = ct.WINFUNCTYPE(None, wt.DWORD, ct.POINTER(wt.LPWSTR))
    handler_type = ct.WINFUNCTYPE(wt.DWORD, wt.DWORD, wt.DWORD, wt.LPVOID, wt.LPVOID)

    class ServiceEntry(ct.Structure):
        _fields_ = [('name', wt.LPWSTR), ('main', service_main_type)]

    advapi.StartServiceCtrlDispatcherW.argtypes = (ct.POINTER(ServiceEntry),)
    advapi.StartServiceCtrlDispatcherW.restype = wt.BOOL
    advapi.RegisterServiceCtrlHandlerExW.argtypes = (wt.LPCWSTR, handler_type, wt.LPVOID)
    advapi.RegisterServiceCtrlHandlerExW.restype = wt.HANDLE
    advapi.SetServiceStatus.argtypes = (wt.HANDLE, ct.POINTER(ServiceStatus))
    advapi.SetServiceStatus.restype = wt.BOOL

    @service_main_type
    def service_main(_argc, _argv):
        from ax206_dashboard.display_power import DisplayPower
        from ax206_dashboard.windows_idle import WindowsIdle

        stopped = Event()
        windows_idle = WindowsIdle()
        power = DisplayPower(idle_seconds=windows_idle, native_sleep=True, native_shutdown=True)
        status_lock = Lock()
        phase = START_PENDING
        watchdog = None

        def report(state, *, exit_code=0, wait=0):
            nonlocal phase
            status = ServiceStatus(0x10, state, 0x45 if state == RUNNING else 0,
                                   exit_code, 0, 1 if wait else 0, wait)
            if not advapi.SetServiceStatus(handle, ct.byref(status)):
                raise ct.WinError(ct.get_last_error())
            phase = state

        def overdue():
            with status_lock:
                if phase != STOPPED:
                    try:
                        _event('AX206 shutdown exceeded its limit. The process will release its handles on exit.',
                               error=True, event_id=1003)
                        report(STOPPED)
                    finally:
                        os._exit(0)

        def finish_shutdown():
            try:
                power.set_shutting_down(wait=1.1)
            finally:
                stopped.set()

        @handler_type
        def control(code, kind, _data, _context):
            nonlocal watchdog
            if code in (1, 5):  # SCM Stop or system shutdown
                with status_lock:
                    if phase == RUNNING:
                        report(STOP_PENDING, wait=SHUTDOWN_LIMIT * 1000 + 1000)
                        if code == 5:
                            Thread(target=finish_shutdown, daemon=True).start()
                        else:
                            stopped.set()
                        watchdog = Timer(SHUTDOWN_LIMIT, overdue)
                        watchdog.daemon = True
                        watchdog.start()
                return 0
            if code == 13:  # SERVICE_CONTROL_POWEREVENT
                if kind == 4:  # PBT_APMSUSPEND
                    power.set_sleeping(True, wait=1.1)
                elif kind in (7, 18):  # PBT_APMRESUMESUSPEND / PBT_APMRESUMEAUTOMATIC
                    power.set_sleeping(False)
                return 0
            return 0 if code == 4 else 120  # interrogate, or ERROR_CALL_NOT_IMPLEMENTED

        handle = advapi.RegisterServiceCtrlHandlerExW(SERVICE_NAME, control, None)
        if not handle:
            _event(str(ct.WinError(ct.get_last_error())), error=True, event_id=1002)
            windows_idle.close()
            return

        def ready():
            with status_lock:
                report(RUNNING)
            _event('AX206 Dashboard Engine initialized.', event_id=1000)

        try:
            report(START_PENDING, wait=25000)
            from ax206_dashboard.service_runtime import run_service

            identity = _token_identity()
            if identity['account_sid'] != 'S-1-5-19' or not identity['service_sid_enabled']:
                raise ValueError('SCM must run this service as LocalService with its enabled service SID.')
            run_service(config, stopped, ready, identity=identity, enable_browser=True, display_power=power)
        except BaseException as exc:
            _event(f'AX206 engine failed: {exc}', error=True, event_id=1002)
            if phase == RUNNING:
                os._exit(1)  # Let SCM apply crash recovery.
            with status_lock:
                report(STOPPED, exit_code=13)
        else:
            _event('AX206 Dashboard Engine shut down.', event_id=1001)
            with status_lock:
                report(STOPPED)
        finally:
            windows_idle.close()
            if watchdog is not None:
                watchdog.cancel()

    table = (ServiceEntry * 2)(ServiceEntry(SERVICE_NAME, service_main), ServiceEntry(None, service_main_type()))
    if not advapi.StartServiceCtrlDispatcherW(table):
        raise ct.WinError(ct.get_last_error())


def main():
    parser = argparse.ArgumentParser(description='AX206 Windows engine service host.')
    parser.add_argument('--config', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Read config and imported data without opening USB.')
    mode.add_argument('--console', action='store_true', help='Run in the current console until interrupted.')
    parser.add_argument('--browser', action='store_true', help='Enable the local Studio browser during a console run.')
    args = parser.parse_args()
    if args.browser and not args.console:
        parser.error('--browser requires --console.')
    if os.name != 'nt':
        parser.exit(1, 'The service host requires Windows.\n')
    try:
        if args.check:
            from ax206_dashboard.service_data import ServicePaths, load_service_data
            from ax206_dashboard.session import SessionStore

            paths = ServicePaths.load(args.config)
            panels, _plugins = load_service_data(paths.state, paths.library)
            SessionStore(paths.library).load()
            print(f'Configuration and imported data readable. {len(panels)} saved panel(s).')
        elif args.console:
            from ax206_dashboard.service_runtime import run_service

            stopped = Event()
            signal.signal(signal.SIGINT, lambda *_: stopped.set())
            run_service(args.config, stopped, lambda: None, identity={**_token_identity(), 'console': True},
                        enable_browser=args.browser)
        else:
            _dispatch(args.config)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f'AX206 service host: {exc}\n')


if __name__ == '__main__':
    main()
