"""Fast operating-system uptime, independent of the Studio/engine lifetime."""

import ctypes
import math
import os
from pathlib import Path
import time
import sys


def uptime_seconds():
    try:
        if sys.platform == 'darwin':
            from ax206_dashboard.macos_metrics import uptime_seconds as macos_uptime
            seconds = macos_uptime()
            if seconds is None:
                return None
        elif os.name == 'nt':
            counter = ctypes.WinDLL('kernel32', use_last_error=True).GetTickCount64
            counter.argtypes = []
            counter.restype = ctypes.c_ulonglong
            seconds = counter() / 1000
        elif hasattr(time, 'CLOCK_BOOTTIME'):
            seconds = time.clock_gettime(time.CLOCK_BOOTTIME)
        else:
            seconds = float(Path('/proc/uptime').read_text(encoding='ascii').split()[0])
        return seconds if math.isfinite(seconds) and seconds >= 0 else None
    except (OSError, ValueError, IndexError, AttributeError):
        return None


def uptime_row():
    seconds = uptime_seconds()
    row = {'hardware': 'LOCAL COMPUTER', 'path': '/host/uptime', 'provider': 'OS UPTIME',
           'status': 'UNAVAILABLE' if seconds is None else 'READING'}
    if seconds is not None:
        days, remainder = divmod(int(seconds), 86400)
        hours, remainder = divmod(remainder, 3600)
        minutes, seconds = divmod(remainder, 60)
        row['text'] = (f'{days}d ' if days else '') + f'{hours:02}:{minutes:02}:{seconds:02}'
    return row
