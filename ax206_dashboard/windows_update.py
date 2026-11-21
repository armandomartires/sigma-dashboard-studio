"""Windows package replacement; retain the existing SCM registration and policy."""

import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import shutil
import sys
import time
from uuid import uuid4

from ax206_dashboard.integrity import ordinary, verify
from ax206_dashboard.release import CONTRACTS, check
from ax206_dashboard.service_data import PRODUCT, _reject_links, read_json
from ax206_dashboard import service_manage as manager
from ax206_dashboard.windows_service import RUNNING, STOPPED, ServiceStatus


def move_runtime(source, destination):
    # SCM can publish Stopped just before the Python process releases its image.
    deadline = time.monotonic() + 10
    while True:
        try:
            source.rename(destination)
            return
        except PermissionError as exc:
            if getattr(exc, 'winerror', None) not in (5, 32, 33) or time.monotonic() >= deadline:
                raise
            time.sleep(.1)


class WindowsUpdate:
    platform = 'Windows'

    def __init__(self):
        self.programs = manager._known_folder('905e63b6-c1bf-494e-b29c-65b732d3d21a')
        self.program_data = manager._known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97')
        self.payload = self.programs / PRODUCT
        self.data = self.program_data / PRODUCT
        self.runtime = self.payload / 'runtime'
        self.history = self.data.parent / '.AX206-updates'
        self.runtime_history = self.payload.parent / '.AX206-runtime-updates'

    def guard(self, *, recovery=False):
        if os.name != 'nt' or not ct.windll.shell32.IsUserAnAdmin():
            raise PermissionError('An elevated Windows administrator is required.')
        if Path(sys.executable).resolve().is_relative_to(self.payload):
            raise ValueError('Run update management from the separate candidate package.')
        manager._owned(self.payload, self.programs)
        manager._owned(self.data, self.program_data)
        manager._check_registration(self.payload, self.data / 'config/service.json')
        status = manager._status()
        if status is None or status.state not in (RUNNING, STOPPED):
            raise ValueError('The managed service must be Running or Stopped, not pending.')

    def secure(self, path, *, new=False):
        for part in (path, *path.parents):
            if part.exists() or part.is_symlink():
                ordinary(part)
        path.mkdir(parents=True, exist_ok=not new)
        manager._protect(path)

    def running(self):
        return manager._status().state == RUNNING

    def stop(self):
        manager._stop()

    def start(self):
        manager._sc('start')
        manager._wait(RUNNING)

    def prepare(self, package, workspace, wheelhouse):
        if wheelhouse is not None:
            raise ValueError('Windows packages carry dependencies; omit --wheelhouse.')
        release = check(package)
        if release['kind'] != 'windows-runtime' or release['source_dirty']:
            raise ValueError('Select a verified clean Windows runtime package.')
        if release.get('contracts') != CONTRACTS:
            raise ValueError('The package requires an unsupported data/protocol contract.')
        expected = {name[len('runtime/'):]: value for name, value in release['files'].items()
                    if name.startswith('runtime/')}
        shutil.copytree(package / 'runtime', workspace / 'candidate')
        verify(workspace / 'candidate', expected)
        return release

    def promote(self, workspace):
        ordinary(self.runtime)
        move_runtime(self.runtime, workspace / 'previous')
        move_runtime(workspace / 'candidate', self.runtime)

    def restore_runtime(self, workspace):
        previous = workspace / 'previous'
        if previous.exists():
            ordinary(previous)
            if self.runtime.exists():
                ordinary(self.runtime)
                move_runtime(self.runtime, workspace / ('failed-' + uuid4().hex))
            move_runtime(previous, self.runtime)

    def permissions(self):
        manager._access(self.runtime, '(OI)(CI)RX')
        for root, rights in ((self.data / 'config', 'RX'),
                             *((self.data / name, 'F') for name in ('state', 'library', 'logs', 'discovery'))):
            # Restored 0700 directories carry protected DACLs: grant each object.
            for path in (root, *root.rglob('*')):
                _reject_links(root, path)
                manager._access(path, '(OI)(CI)' + rights if path.is_dir() else rights)
        manager._browser_discovery(self.data)

    def ready(self, identity):
        if not self.running() or read_json(self.data / 'state/agent-identity.json') != identity:
            raise ValueError('The updated service did not retain its running identity.')
        report = read_json(self.data / 'state/service-verification.json')
        owner = report['identity']
        if (report['phase'] != 'running' or not report['read_write_check']
                or owner['account_sid'] != 'S-1-5-19' or not owner['service_sid_enabled']):
            raise ValueError('The updated service token or readiness check failed.')
        class Status(ct.Structure):
            _fields_ = ServiceStatus._fields_ + [('pid', wt.DWORD), ('flags', wt.DWORD)]
        with manager._service(4) as (api, service):
            status, needed = Status(), wt.DWORD()
            api.QueryServiceStatusEx.argtypes = (wt.HANDLE, wt.DWORD, wt.LPVOID, wt.DWORD, ct.POINTER(wt.DWORD))
            if not api.QueryServiceStatusEx(service, 0, ct.byref(status), ct.sizeof(status), ct.byref(needed)):
                raise ct.WinError(ct.get_last_error())
        if read_json(self.data / 'discovery/browser.json')['pid'] != status.pid:
            raise ValueError('Browser discovery does not belong to the current SCM process.')
