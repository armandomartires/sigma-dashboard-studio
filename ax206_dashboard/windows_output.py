"""Machine-wide AX206 ownership for the Windows desktop engine and service."""

from contextlib import contextmanager
import os


@contextmanager
def windows_output():
    if os.name != 'nt':
        import sys
        if sys.platform == 'linux':
            from ax206_dashboard.linux_output import linux_output
            with linux_output():
                yield
        elif sys.platform == 'darwin':
            from ax206_dashboard.macos_output import macos_output
            with macos_output():
                yield
        else:
            yield
        return

    import ctypes as ct
    from ctypes import wintypes as wt

    class SecurityAttributes(ct.Structure):
        _fields_ = [('length', wt.DWORD), ('descriptor', wt.LPVOID), ('inherit', wt.BOOL)]

    kernel = ct.WinDLL('kernel32', use_last_error=True)
    advapi = ct.WinDLL('advapi32', use_last_error=True)
    convert = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = (wt.LPCWSTR, wt.DWORD, ct.POINTER(wt.LPVOID), wt.LPVOID)
    convert.restype = wt.BOOL
    kernel.CreateMutexExW.argtypes = (ct.POINTER(SecurityAttributes), wt.LPCWSTR, wt.DWORD, wt.DWORD)
    kernel.CreateMutexExW.restype = wt.HANDLE
    kernel.WaitForSingleObject.argtypes = (wt.HANDLE, wt.DWORD)
    kernel.WaitForSingleObject.restype = wt.DWORD
    kernel.ReleaseMutex.argtypes = (wt.HANDLE,)
    kernel.CloseHandle.argtypes = (wt.HANDLE,)
    kernel.LocalFree.argtypes = (wt.HLOCAL,)
    kernel.LocalFree.restype = wt.HLOCAL

    descriptor = wt.LPVOID()
    access = 0x00100001  # SYNCHRONIZE | MUTEX_MODIFY_STATE
    sddl = 'D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;0x00100001;;;AU)(A;;0x00100001;;;LS)'
    if not convert(sddl, 1, ct.byref(descriptor), None):
        raise ct.WinError(ct.get_last_error())
    try:
        attributes = SecurityAttributes(ct.sizeof(SecurityAttributes), descriptor, False)
        handle = kernel.CreateMutexExW(ct.byref(attributes), r'Global\AX206DashboardOutput', 0, access)
        if not handle:
            raise ct.WinError(ct.get_last_error())
    finally:
        kernel.LocalFree(descriptor)
    try:
        wait = kernel.WaitForSingleObject(handle, 0)
        if wait == 0x102:
            raise RuntimeError('AX206 output already belongs to another engine. Stop it before starting this one.')
        if wait not in (0, 0x80):  # acquired, or acquired after an abandoned owner
            raise ct.WinError(ct.get_last_error())
        try:
            yield
        finally:
            kernel.ReleaseMutex(handle)
    finally:
        kernel.CloseHandle(handle)
