"""Output-only adapter from the elevated Windows reader to the LocalService sampler."""

import argparse
from contextlib import suppress
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
from threading import Event, Thread
import time

from ax206_dashboard.state_json import write_json


MAX_SAMPLE_BYTES = 2_000_000
MAX_AGE_SECONDS = 5


def sample_path(config):
    # Live samples stay outside configuration and private-data backups.
    return Path(config).parent.parent / 'hardware' / 'sample.json'


def read_sample(path):
    try:
        with path.open('rb') as stream:
            raw = stream.read(MAX_SAMPLE_BYTES + 1)
        if len(raw) > MAX_SAMPLE_BYTES:
            return None
        sample = json.loads(raw)
        stamp, rows = sample['sampled_at'], sample['sensors']
        if type(stamp) in (int, float) and 0 <= time.time() - stamp < MAX_AGE_SECONDS:
            if isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
                return rows
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        pass
    return None


def publish(config, owner_pid=None):
    from ax206_dashboard.sensor_setup import driver_installed, kernel_api
    from ax206_dashboard.service_data import PRODUCT, ServicePaths, _reject_links
    from ax206_dashboard.service_manage import _access, _known_folder, _owned, _protect

    if not ctypes.windll.shell32.IsUserAnAdmin():
        raise PermissionError('Hardware sensor access requires administrator authorization.')
    if not driver_installed():
        raise OSError('PawnIO is missing. Enable Hardware Sensors in Desktop Studio to install it.')
    config = Path(config)
    anchor = _known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97')
    root = anchor / PRODUCT
    if config != root / 'config' / 'service.json':
        raise ValueError('Use the configuration of the installed Windows service.')
    _owned(root, anchor)
    ServicePaths.load(config)
    path = sample_path(config)
    path.parent.mkdir(exist_ok=True)
    _reject_links(root, path.parent)
    _protect(path.parent)
    _access(path.parent, '(OI)(CI)RX')
    if path.exists() or path.is_symlink():
        _reject_links(root, path)
    if owner_pid is None:
        follow_service(path)
        return
    if read_sample(path) is not None:
        return

    kernel = kernel_api()
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    owner = kernel.OpenProcess(0x00100000, False, owner_pid)  # SYNCHRONIZE
    if not owner:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        stream_samples(path, lambda: kernel.WaitForSingleObject(owner, 0) == 258)  # WAIT_TIMEOUT
    finally:
        kernel.CloseHandle(owner)


def follow_service(path):
    from ax206_dashboard.service_manage import _status
    from ax206_dashboard.windows_service import RUNNING

    def running():
        status = _status()
        return status is not None and status.state == RUNNING

    while True:
        if running():
            stream_samples(path, running)
        time.sleep(1)


def stream_samples(path, running):
    from ax206_dashboard.sensor_setup import READER

    stopped = Event()
    with subprocess.Popen([str(READER), '--stream'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as reader:
        def watch_owner():
            while not stopped.wait(.5):
                try:
                    if running():
                        continue
                except OSError:
                    pass
                stopped.set()
                with suppress(OSError):
                    reader.terminate()
                return

        watcher = Thread(target=watch_owner, daemon=True)
        watcher.start()
        try:
            while line := reader.stdout.readline(MAX_SAMPLE_BYTES + 1):
                if len(line) > MAX_SAMPLE_BYTES:
                    raise ValueError('Hardware sensor sample exceeded the size limit.')
                rows = json.loads(line)['sensors']
                if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                    raise ValueError('Invalid hardware sensor sample.')
                if stopped.is_set():
                    return
                write_json(path, {'sampled_at': time.time(), 'sensors': rows, 'publisher_pid': os.getpid()})
            if not stopped.is_set():
                raise OSError('The hardware sensor reader exited.')
        finally:
            stopped.set()
            watcher.join(1)
            reader.stdin.close()
            try:
                reader.wait(timeout=2)
            except subprocess.TimeoutExpired:
                reader.kill()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--owner-pid', type=int)
    mode.add_argument('--boot', action='store_true')
    options = parser.parse_args()
    publish(options.config, options.owner_pid)
