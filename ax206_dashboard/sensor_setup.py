"""Explicit driver setup and a dedicated elevated, output-only sensor reader."""

import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import uuid

FOLDER = Path(__file__).parent / 'third_party/librehardwaremonitor'
INSTALLER = FOLDER / 'PawnIO_setup.exe'
READER = FOLDER / 'Ax206.Monitor.exe'
INSTALLER_SHA256 = '1f519a22e47187f70a1379a48ca604981c4fcf694f4e65b734aaa74a9fba3032'


def driver_installed():
    if os.name != 'nt':
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Services\PawnIO'):
            return True
    except FileNotFoundError:
        return False


def verify_installer(path=INSTALLER):
    if hashlib.sha256(path.read_bytes()).hexdigest() != INSTALLER_SHA256:
        raise OSError('The bundled PawnIO installer failed its checksum check.')
    literal = str(path.resolve()).replace("'", "''")
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
        f"$s = Get-AuthenticodeSignature -LiteralPath '{literal}'; "
        "@{Status=[string]$s.Status; Publisher=$s.SignerCertificate.Subject} | ConvertTo-Json -Compress"],
        capture_output=True, text=True, timeout=30, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    signature = json.loads(result.stdout)
    if result.returncode or signature.get('Status') != 'Valid' or 'CN=namazso.eu' not in signature.get('Publisher', ''):
        raise OSError('The PawnIO installer does not have the expected valid publisher signature.')


def launch_elevated(path, arguments):
    if os.name != 'nt':
        raise OSError('Hardware sensor setup requires Windows.')
    class ShellInfo(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.DWORD), ('fMask', ctypes.c_ulong), ('hwnd', wintypes.HWND),
                    ('lpVerb', wintypes.LPCWSTR), ('lpFile', wintypes.LPCWSTR), ('lpParameters', wintypes.LPCWSTR),
                    ('lpDirectory', wintypes.LPCWSTR), ('nShow', ctypes.c_int), ('hInstApp', ctypes.c_void_p),
                    ('lpIDList', ctypes.c_void_p), ('lpClass', wintypes.LPCWSTR), ('hkeyClass', ctypes.c_void_p),
                    ('dwHotKey', wintypes.DWORD), ('hIcon', ctypes.c_void_p), ('hProcess', wintypes.HANDLE)]
    shell = ctypes.WinDLL('shell32', use_last_error=True)
    shell.ShellExecuteExW.argtypes = [ctypes.POINTER(ShellInfo)]
    shell.ShellExecuteExW.restype = wintypes.BOOL
    info = ShellInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x40  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = 'runas'
    info.lpFile = str(path.resolve())
    info.lpParameters = subprocess.list2cmdline(arguments)
    info.lpDirectory = str(path.resolve().parent)
    info.nShow = 0  # Keep the helper console hidden; UAC is managed by Windows.
    if not shell.ShellExecuteExW(ctypes.byref(info)):
        error = ctypes.get_last_error()
        if error == 1223:
            raise OSError('Administrator authorization was canceled. Studio remains available.')
        raise ctypes.WinError(error)
    return info.hProcess


def kernel_api():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetProcessId.argtypes = [wintypes.HANDLE]
    kernel.GetProcessId.restype = wintypes.DWORD
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetNamedPipeClientProcessId.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
    return kernel


def install_driver():
    verify_installer()
    kernel = kernel_api()
    process = launch_elevated(INSTALLER, ['-install'])
    try:
        if kernel.WaitForSingleObject(process, 120000) != 0:
            raise OSError('Driver setup has not finished. Complete Windows setup, then try Enable again.')
        code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(process, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        if code.value not in (0, 3010):
            raise OSError(f'PawnIO setup exited with code {code.value}.')
        if not driver_installed():
            raise OSError('PawnIO is still missing after setup. Check Windows setup permissions.')
        return code.value == 3010
    finally:
        kernel.CloseHandle(process)


class ElevatedReader:
    """Studio owns this process; engine replacements reuse its latest telemetry."""
    def __init__(self):
        self.rows = []
        self.sampled = 0
        self.sequence = 0
        self.error = ''
        self.listener = self.connection = self.process = None
        self.ready = threading.Event()
        self.closed = False

    def start(self):
        from multiprocessing.connection import Listener
        name = 'AX206Sensors-' + uuid.uuid4().hex
        self.listener = Listener('\\\\.\\pipe\\' + name, family='AF_PIPE', authkey=None)
        try:
            self.process = launch_elevated(READER, ['--pipe', name, '--owner', str(os.getpid())])
            threading.Thread(target=self._receive, daemon=True).start()
            if not self.ready.wait(20):
                raise OSError('The administrator sensor reader did not return data. Check Windows authorization and driver access.')
            if self.error:
                raise OSError(self.error)
        except Exception:
            self.close()
            raise

    def _receive(self):
        try:
            kernel = kernel_api()
            connection = self.listener.accept()
            self.connection = connection
            client = wintypes.ULONG()
            if not kernel.GetNamedPipeClientProcessId(connection.fileno(), ctypes.byref(client)) or client.value != kernel.GetProcessId(self.process):
                raise OSError('Unexpected sensor-reader process connected.')
            while not self.closed:
                payload = json.loads(connection.recv_bytes(2_000_000).decode('utf-8'))
                rows = payload.get('sensors')
                if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                    raise ValueError('Invalid hardware sensor response.')
                self.rows = rows
                self.sampled = time.monotonic()
                self.sequence += 1
                self.ready.set()
        except (OSError, EOFError, ValueError) as exc:
            if not self.closed:
                self.error = f'Hardware sensor reader stopped: {exc}'
            self.ready.set()
        finally:
            if self.connection is not None:
                self.connection.close()

    def latest(self):
        return self.rows if time.monotonic() - self.sampled < 5 and not self.closed else None

    def close(self):
        self.closed = True
        if self.connection is not None:
            self.connection.close()  # Reader exits on the next pipe write.
        if self.listener is not None:
            self.listener.close()
        if self.process is not None:
            kernel_api().CloseHandle(self.process)
            self.process = None
