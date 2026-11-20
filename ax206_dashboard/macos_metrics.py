"""Unprivileged Mach/sysctl counters for 64-bit macOS; no SMC or GPU claims."""

import ctypes as ct
from functools import lru_cache
import math
import shutil
import sys
import time


@lru_cache(maxsize=1)
def _native():
    if sys.platform != 'darwin':
        return None
    try:
        lib = ct.CDLL('/usr/lib/libSystem.B.dylib')
        lib.mach_host_self.argtypes = []
        lib.mach_host_self.restype = ct.c_uint32
        lib.host_statistics.argtypes = [ct.c_uint32, ct.c_int, ct.POINTER(ct.c_int32), ct.POINTER(ct.c_uint32)]
        lib.host_statistics.restype = ct.c_int
        lib.host_page_size.argtypes = [ct.c_uint32, ct.POINTER(ct.c_size_t)]
        lib.host_page_size.restype = ct.c_int
        lib.sysctlbyname.argtypes = [ct.c_char_p, ct.c_void_p, ct.POINTER(ct.c_size_t), ct.c_void_p, ct.c_size_t]
        lib.sysctlbyname.restype = ct.c_int
        # Retain one host send right for the process lifetime, not one per tick.
        return lib, lib.mach_host_self()
    except (OSError, AttributeError):
        return None


def _sysctl(name, kind):
    native = _native()
    if native is None:
        return None
    value = kind()
    size = ct.c_size_t(ct.sizeof(value))
    if native[0].sysctlbyname(name.encode('ascii'), ct.byref(value), ct.byref(size), None, 0) or size.value != ct.sizeof(value):
        return None
    return value


@lru_cache(maxsize=8)
def _capacity(name):
    value = _sysctl(name, ct.c_uint64 if name == 'hw.memsize' else ct.c_uint32)
    return value.value if value is not None and value.value > 0 else None


def _statistics(flavor, size, minimum):
    native = _native()
    if native is None:
        return None
    values = (ct.c_int32 * size)()
    count = ct.c_uint32(size)
    if native[0].host_statistics(native[1], flavor, values, ct.byref(count)) or count.value < minimum:
        return None
    return [int(value) & 0xffffffff for value in values[:count.value]]


def cpu_counter():
    values = _statistics(3, 4, 4)  # HOST_CPU_LOAD_INFO: user, system, idle, nice
    return (values[2], sum(values)) if values else None


def logical_count():
    return _capacity('hw.logicalcpu')


def memory_bytes():
    total = _capacity('hw.memsize')
    values = _statistics(2, 64, 4)  # HOST_VM_INFO starts free, active, inactive, wire
    native = _native()
    if total is None or values is None or native is None:
        return None
    size = ct.c_size_t()
    if native[0].host_page_size(native[1], ct.byref(size)) or size.value <= 0:
        return None
    # Legacy HOST_VM_INFO free_count already includes speculative pages.
    # Reclaimable inactive pages count as available; compressed/wired stay used.
    available = (values[0] + values[2]) * size.value
    return (total, total - available) if 0 <= available <= total else None


def uptime_seconds():
    class Timeval(ct.Structure):
        _fields_ = [('seconds', ct.c_int64), ('microseconds', ct.c_int32)]

    boot = _sysctl('kern.boottime', Timeval)
    if boot is None or boot.seconds <= 0 or not 0 <= boot.microseconds < 1_000_000:
        return None
    value = time.time() - boot.seconds - boot.microseconds / 1_000_000
    return value if math.isfinite(value) and value >= 0 else None


def inventory():
    from ax206_dashboard.hardware import metric

    rows = {}
    cores = _capacity('hw.physicalcpu')
    if cores is not None:
        rows['cpu-cores'] = metric('CPU PHYSICAL CORES', 'cores', cores, 'CPU',
                                   '/cpu/cores', 'MACOS SYSCTL', 'PROCESSOR', 0)
    try:
        usage = shutil.disk_usage('/')
        if usage.total > 0:
            rows['macos-root-volume'] = metric('ROOT VOLUME USED', '%', usage.used / usage.total * 100,
                                              'ROOT VOLUME', '/macos/volume/root/used', 'MACOS STATVFS', 'DISKS', 0)
    except OSError:
        pass
    return rows
