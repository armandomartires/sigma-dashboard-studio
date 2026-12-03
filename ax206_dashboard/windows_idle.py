"""Query only the input age of the active Windows console session."""

import ctypes as ct
from ctypes import wintypes as wt
from time import monotonic


PIPE = r'\\.\pipe\SigmaRecon.AX206.ConsoleIdle.v1'
INVALID_HANDLE = ct.c_void_p(-1).value
WRITE_SAMPLE = 0x00100082  # SYNCHRONIZE | FILE_READ_ATTRIBUTES | FILE_WRITE_DATA
SAMPLE_MAX_MS = 0x7FFFFFFF


class _SecurityAttributes(ct.Structure):
    _fields_ = [('size', wt.DWORD), ('descriptor', ct.c_void_p), ('inherit', wt.BOOL)]


class _LastInput(ct.Structure):
    _fields_ = [('size', wt.UINT), ('stamp', wt.DWORD)]


def _function(dll, name, result, *arguments):
    function = getattr(dll, name)
    function.argtypes, function.restype = arguments, result
    return function


def _kernel():
    return ct.WinDLL('kernel32', use_last_error=True)


class ConsoleIdleReporter:
    """Run in the interactive tray and send only a four-byte idle age."""

    def __init__(self):
        kernel = _kernel()
        self.console = _function(kernel, 'WTSGetActiveConsoleSessionId', wt.DWORD)
        self.ticks = _function(kernel, 'GetTickCount', wt.DWORD)
        get_session = _function(kernel, 'ProcessIdToSessionId', wt.BOOL, wt.DWORD, ct.POINTER(wt.DWORD))
        get_pid = _function(kernel, 'GetCurrentProcessId', wt.DWORD)
        self.session = wt.DWORD()
        self.available = bool(get_session(get_pid(), ct.byref(self.session))) and self.session.value != 0
        self.create = _function(kernel, 'CreateFileW', wt.HANDLE, wt.LPCWSTR, wt.DWORD, wt.DWORD,
                                ct.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE)
        self.write = _function(kernel, 'WriteFile', wt.BOOL, wt.HANDLE, ct.c_void_p,
                               wt.DWORD, ct.POINTER(wt.DWORD), ct.c_void_p)
        self.close = _function(kernel, 'CloseHandle', wt.BOOL, wt.HANDLE)
        self.last_input = _function(ct.WinDLL('user32'), 'GetLastInputInfo', wt.BOOL, ct.POINTER(_LastInput))

    def __call__(self):
        if not self.available or self.console() != self.session.value:
            return False
        info = _LastInput(ct.sizeof(_LastInput), 0)
        if not self.last_input(ct.byref(info)):
            return False
        age = (self.ticks() - info.stamp) & 0xFFFFFFFF
        if age > SAMPLE_MAX_MS:
            return False
        # SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION prevents server impersonation.
        pipe = self.create(PIPE, WRITE_SAMPLE, 0, None, 3, 0x00110000, None)
        if pipe == INVALID_HANDLE:
            return False
        try:
            count, value = wt.DWORD(), ct.c_uint32(age)
            return bool(self.write(pipe, ct.byref(value), 4, ct.byref(count), None)) and count.value == 4
        finally:
            self.close(pipe)


class _IdlePipe:
    def __init__(self):
        kernel = _kernel()
        self.connect = _function(kernel, 'ConnectNamedPipe', wt.BOOL, wt.HANDLE, ct.c_void_p)
        self.disconnect = _function(kernel, 'DisconnectNamedPipe', wt.BOOL, wt.HANDLE)
        self.client_session = _function(kernel, 'GetNamedPipeClientSessionId', wt.BOOL,
                                        wt.HANDLE, ct.POINTER(wt.ULONG))
        self.read = _function(kernel, 'ReadFile', wt.BOOL, wt.HANDLE, ct.c_void_p,
                              wt.DWORD, ct.POINTER(wt.DWORD), ct.c_void_p)
        self.close_handle = _function(kernel, 'CloseHandle', wt.BOOL, wt.HANDLE)
        local_free = _function(kernel, 'LocalFree', wt.HLOCAL, wt.HLOCAL)
        convert = _function(ct.WinDLL('advapi32', use_last_error=True),
                            'ConvertStringSecurityDescriptorToSecurityDescriptorW', wt.BOOL,
                            wt.LPCWSTR, wt.DWORD, ct.POINTER(ct.c_void_p), ct.c_void_p)
        create = _function(kernel, 'CreateNamedPipeW', wt.HANDLE, wt.LPCWSTR, wt.DWORD, wt.DWORD,
                           wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ct.POINTER(_SecurityAttributes))
        descriptor = ct.c_void_p()
        # Windows reports the client's session separately. The write-only ACE
        # also admits restricted interactive tokens inside that console session.
        sddl = f'D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GA;;;LS)(A;;{WRITE_SAMPLE:#010x};;;WD)'
        if not convert(sddl, 1, ct.byref(descriptor), None):
            raise ct.WinError(ct.get_last_error())
        try:
            attributes = _SecurityAttributes(ct.sizeof(_SecurityAttributes), descriptor, False)
            # One inbound instance, nonblocking I/O, local connections only.
            self.handle = create(PIPE, 0x00080001, 0x00000009, 1, 0, 4, 0, ct.byref(attributes))
            if self.handle == INVALID_HANDLE:
                raise ct.WinError(ct.get_last_error())
        finally:
            local_free(descriptor)
        self.awaiting = False
        self.sample = None

    def poll(self, session):
        # A writer can close before the polling engine drains the buffered sample.
        connected = self.awaiting or self.connect(self.handle, None) or ct.get_last_error() in (232, 535)
        if connected:
            caller = wt.ULONG()
            raw, count = (ct.c_ubyte * 5)(), wt.DWORD()
            if self.client_session(self.handle, ct.byref(caller)) and caller.value == session:
                if self.read(self.handle, raw, 5, ct.byref(count), None):
                    age = int.from_bytes(bytes(raw[:4]), 'little')
                    if count.value == 4 and age <= SAMPLE_MAX_MS:
                        self.sample = (session, monotonic(), age / 1000)
                elif not self.awaiting and ct.get_last_error() == 232:  # NO_DATA
                    self.awaiting = True
                    return self.fresh(session)
            self.disconnect(self.handle)
            self.awaiting = False
            self.connect(self.handle, None)  # Return the instance to listening.
        return self.fresh(session)

    def fresh(self, session):
        if self.sample is not None:
            owner, stamp, age = self.sample
            elapsed = monotonic() - stamp
            if owner == session and elapsed < 4:
                return age + elapsed
        return None

    def close(self):
        self.close_handle(self.handle)


class _SessionInfo(ct.Structure):
    _fields_ = [
        ('state', ct.c_int), ('session', wt.DWORD),
        ('counters', wt.DWORD * 6), ('station', ct.c_wchar * 32),
        ('domain', ct.c_wchar * 17), ('user', ct.c_wchar * 21),
        ('connect', ct.c_longlong), ('disconnect', ct.c_longlong),
        ('last_input', ct.c_longlong), ('logon', ct.c_longlong), ('current', ct.c_longlong),
    ]


class WindowsIdle:
    def __init__(self):
        self.console_session = ct.WinDLL('kernel32').WTSGetActiveConsoleSessionId
        self.console_session.argtypes = ()
        self.console_session.restype = wt.DWORD
        wts = ct.WinDLL('wtsapi32', use_last_error=True)
        self.query = wts.WTSQuerySessionInformationW
        self.query.argtypes = (wt.HANDLE, wt.DWORD, ct.c_int, ct.POINTER(ct.c_void_p), ct.POINTER(wt.DWORD))
        self.query.restype = wt.BOOL
        self.free = wts.WTSFreeMemory
        self.free.argtypes = (ct.c_void_p,)
        self.free.restype = None
        try:
            self.pipe = _IdlePipe()
        except OSError:
            self.pipe = None

    def __call__(self):
        session = self.console_session()
        if session in (0, 0xFFFFFFFF):
            return None
        sample = self.pipe.poll(session) if self.pipe is not None else None
        if sample is not None:
            return sample
        data, size = ct.c_void_p(), wt.DWORD()
        if not self.query(None, session, 24, ct.byref(data), ct.byref(size)):  # WTSSessionInfo
            return None
        try:
            if size.value < ct.sizeof(_SessionInfo):
                return None
            info = _SessionInfo.from_address(data.value)
            if info.session == session and info.state == 0 and 0 < info.last_input <= info.current:
                return (info.current - info.last_input) / 10_000_000
            return None
        finally:
            self.free(data)

    def close(self):
        if self.pipe is not None:
            self.pipe.close()
