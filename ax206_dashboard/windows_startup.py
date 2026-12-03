"""Per-user Windows startup and one Studio instance per working directory."""

from __future__ import annotations

import ctypes
import hashlib
import os
from pathlib import Path
import subprocess
import sys

RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'


def installation_id(folder):
    return hashlib.sha256(str(Path(folder).resolve()).lower().encode()).hexdigest()[:12]


def startup_command(folder):
    python = Path(sys.executable)
    windowed = python.with_name('pythonw.exe')
    if windowed.is_file():
        python = windowed
    launcher = Path(__file__).with_name('launch.py').resolve()
    return subprocess.list2cmdline([str(python), str(launcher), '--workdir', str(Path(folder).resolve())])


class StartupRegistration:
    def __init__(self, folder, *, registry=None, value_name=None):
        self.folder = Path(folder)
        self.registry = registry
        self.name = value_name or 'AX206DashboardStudio-' + installation_id(folder)

    def set_enabled(self, enabled):
        if self.registry is None:
            if os.name != 'nt':
                if enabled:
                    raise OSError('Start with the operating system is supported on Windows only.')
                return
            import winreg
            self.registry = winreg
        registry = self.registry
        desired = startup_command(self.folder) if enabled else None
        if desired is not None and len(desired) > 260:
            raise OSError('The startup command is too long for Windows. Move this install to a shorter path.')
        with registry.CreateKeyEx(registry.HKEY_CURRENT_USER, RUN_KEY, 0, registry.KEY_READ | registry.KEY_SET_VALUE) as key:
            try:
                current, _kind = registry.QueryValueEx(key, self.name)
            except FileNotFoundError:
                current = None
            if desired == current:
                return
            if desired is None:
                registry.DeleteValue(key, self.name)
            else:
                registry.SetValueEx(key, self.name, 0, registry.REG_SZ, desired)


class SingleInstance:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.marker = self.folder / '.studio-activate'
        self.handle = None

    def acquire(self, *, activate=True):
        if os.name != 'nt':
            return True
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
        self.kernel = kernel
        self.handle = kernel.CreateMutexW(None, False, 'Local\\AX206Studio-' + installation_id(self.folder))
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            kernel.CloseHandle(self.handle)
            self.handle = None
            if activate:
                self.marker.write_text('show', encoding='ascii')
            return False
        return True

    def close(self):
        if self.handle is not None:
            self.kernel.CloseHandle(self.handle)
            self.handle = None
