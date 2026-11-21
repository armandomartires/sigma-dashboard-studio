"""Elevated SCM runtime handover with copied data and unconditional original restoration."""

import argparse
import ctypes as ct
from ctypes import wintypes as wt
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sys
from uuid import uuid4
import winreg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ax206_dashboard.integrity import inventory
from ax206_dashboard.release import check
from ax206_dashboard.service_backup import backup, restore
from ax206_dashboard.service_data import PRODUCT, read_json, write_json
from ax206_dashboard.service_manage import (
    SERVICE_NAME, _access, _binary_path, _known_folder, _protect, _sc, _service, _status, _stop, _wait,
)
from ax206_dashboard.windows_service import RUNNING, STOPPED, ServiceStatus
from rehearse_browser_cutover import Operator, verify_writes
from service_upgrade_steps import exercise


KEYS = ('port:2:8.1', 'port:2:8.4')
REGISTRY = r'SYSTEM\CurrentControlSet\Services' + '\\' + SERVICE_NAME


def enable_service_process_access():
    """Enable this elevated helper's debug privilege for its exact SCM PID guard."""
    class Luid(ct.Structure):
        _fields_ = [('low', wt.DWORD), ('high', wt.LONG)]
    class Privileges(ct.Structure):
        _fields_ = [('count', wt.DWORD), ('luid', Luid), ('attributes', wt.DWORD)]
    kernel = ct.WinDLL('kernel32', use_last_error=True)
    api = ct.WinDLL('advapi32', use_last_error=True)
    kernel.GetCurrentProcess.restype = wt.HANDLE
    kernel.CloseHandle.argtypes = (wt.HANDLE,)
    api.OpenProcessToken.argtypes = (wt.HANDLE, wt.DWORD, ct.POINTER(wt.HANDLE))
    api.LookupPrivilegeValueW.argtypes = (wt.LPCWSTR, wt.LPCWSTR, ct.POINTER(Luid))
    api.AdjustTokenPrivileges.argtypes = (wt.HANDLE, wt.BOOL, ct.POINTER(Privileges), wt.DWORD, wt.LPVOID, wt.LPVOID)
    token, privileges = wt.HANDLE(), Privileges()
    if not api.OpenProcessToken(kernel.GetCurrentProcess(), 0x28, ct.byref(token)):
        raise ct.WinError(ct.get_last_error())
    try:
        privileges.count, privileges.attributes = 1, 2
        if not api.LookupPrivilegeValueW(None, 'SeDebugPrivilege', ct.byref(privileges.luid)):
            raise ct.WinError(ct.get_last_error())
        ct.set_last_error(0)
        if not api.AdjustTokenPrivileges(token, False, ct.byref(privileges), 0, None, None) or ct.get_last_error():
            raise ct.WinError(ct.get_last_error())
    finally:
        kernel.CloseHandle(token)


def registration():
    result = {}
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, REGISTRY) as key:
        for name in ('ImagePath', 'ObjectName', 'Start', 'DelayedAutoStart', 'ServiceSidType',
                     'FailureActions', 'FailureActionsOnNonCrashFailures'):
            try:
                value, kind = winreg.QueryValueEx(key, name)
                result[name] = [value.hex() if isinstance(value, bytes) else value, kind]
            except FileNotFoundError:
                result[name] = None
    return result


def process_identity():
    class ProcessStatus(ct.Structure):
        _fields_ = ServiceStatus._fields_ + [('pid', wt.DWORD), ('flags', wt.DWORD)]
    with _service(4) as (api, service):
        info, needed = ProcessStatus(), wt.DWORD()
        api.QueryServiceStatusEx.argtypes = (wt.HANDLE, wt.DWORD, wt.LPVOID, wt.DWORD, ct.POINTER(wt.DWORD))
        if not api.QueryServiceStatusEx(service, 0, ct.byref(info), ct.sizeof(info), ct.byref(needed)):
            raise ct.WinError(ct.get_last_error())
    kernel = ct.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
    kernel.OpenProcess.restype = wt.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = (wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD))
    kernel.CloseHandle.argtypes = (wt.HANDLE,)
    handle = kernel.OpenProcess(0x1000, False, info.pid)
    if not handle:
        raise ct.WinError(ct.get_last_error())
    try:
        size, path = wt.DWORD(32768), ct.create_unicode_buffer(32768)
        if not kernel.QueryFullProcessImageNameW(handle, 0, path, ct.byref(size)):
            raise ct.WinError(ct.get_last_error())
        return info.pid, Path(path.value)
    finally:
        kernel.CloseHandle(handle)


def durable(root):
    files = {}
    for tree in ('config', 'state', 'library'):
        for name, record in inventory(root / tree).items():
            if name not in ('service-verification.json', 'host-status.json'):
                files[f'{tree}/{name}'] = record
    return files


def stop_owned(allowed_images):
    try:
        _stop()
        return False
    except OSError:
        status = _status()
        if status is None or status.state not in (2, 3):
            raise
        pid, image = process_identity()
        if image not in allowed_images:
            raise ValueError('Refusing to terminate a service process outside the recorded runtimes.')
        kernel = ct.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
        kernel.OpenProcess.restype = wt.HANDLE
        kernel.TerminateProcess.argtypes = (wt.HANDLE, wt.UINT)
        kernel.CloseHandle.argtypes = (wt.HANDLE,)
        handle = kernel.OpenProcess(0x1001, False, pid)
        if not handle:
            raise ct.WinError(ct.get_last_error())
        try:
            if process_identity() != (pid, image):
                raise ValueError('Service process changed before bounded termination.')
            if not kernel.TerminateProcess(handle, 1):
                raise ct.WinError(ct.get_last_error())
        finally:
            kernel.CloseHandle(handle)
        _wait(STOPPED)
        return True


class Windows:
    def __init__(self, package, output):
        self.package, self.output = package.resolve(), output.absolute()
        self.original = _known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97') / PRODUCT
        self.previous = _known_folder('905e63b6-c1bf-494e-b29c-65b732d3d21a') / PRODUCT / 'runtime/python.exe'
        run = uuid4().hex
        self.payload = self.previous.parents[2] / 'AX206 Dashboard Verification' / run
        self.data = self.original.parent / 'AX206 Dashboard Verification' / run
        self.active = 'original'
        self.pids = []
        self.saved = None
        self.baseline_files = None

    def prepare(self):
        if not ct.windll.shell32.IsUserAnAdmin():
            raise PermissionError('Run the rehearsal elevated.')
        enable_service_process_access()
        if self.output.exists():
            raise ValueError('Use a new evidence directory.')
        status = _status()
        if status is None or status.state != RUNNING:
            raise ValueError('The original service must be running before rehearsal.')
        release = check(self.package)
        if release['kind'] != 'windows-runtime' or release['source_dirty']:
            raise ValueError('Use a verified clean Windows runtime candidate.')
        self.saved = registration()
        expected = _binary_path(self.previous, self.original / 'config/service.json')
        if (self.saved['ImagePath'][0].casefold() != expected.casefold()
                or self.saved['ObjectName'][0].casefold() != r'NT AUTHORITY\LocalService'.casefold()):
            raise ValueError('The service does not match the expected installed owner and paths.')
        self.output.mkdir(parents=True)
        _protect(self.output)
        write_json(self.output / 'recovery.json', {'registration': self.saved,
                   'original_data': str(self.original), 'original_python': str(self.previous),
                   'candidate_python': str(self.payload / 'runtime/python.exe')})
        self.payload.mkdir(parents=True)
        _protect(self.payload)
        _access(self.payload, '(OI)(CI)RX')
        shutil.copytree(self.package / 'runtime', self.payload / 'runtime')
        self.candidate = self.payload / 'runtime/python.exe'
        before = inventory(self.previous.parent / 'Lib/site-packages/ax206_dashboard')
        after = inventory(self.candidate.parent / 'Lib/site-packages/ax206_dashboard')
        if before == after:
            raise ValueError('Candidate and installed application payloads are identical.')
        self.payload_hash = after

    def persist(self, report):
        write_json(self.output / 'report.json', report)

    def stop(self):
        if stop_owned({self.previous, self.candidate}):
            raise RuntimeError('Rehearsal startup/shutdown required forced process termination.')

    def snapshot(self):
        self.baseline_files = durable(self.original)
        snapshot = backup(self.original, self.output / 'private-backup', offline=True)
        restore(snapshot, self.data, offline=True)
        _protect(self.data)
        _access(self.data, 'RX')
        self.grant_tree(self.data / 'config', 'RX')
        for name in ('state', 'library', 'logs', 'discovery'):
            self.grant_tree(self.data / name, 'F')
        # Grant the whole parent traversal chain, but never expose private data to Users.
        _access(self.data.parent, 'RX')
        self.copy_files = durable(self.data)
        self.agent_id = read_json(self.data / 'state/agent-identity.json')['agent_id']

    def grant_tree(self, root, rights):
        # Windows mkdir(mode=0700) protects each restored subdirectory's DACL.
        # Apply the dedicated service SID explicitly to every restored object;
        # adding inheritable rights on the top directory alone is insufficient.
        for path in (root, *root.rglob('*')):
            _access(path, f'(OI)(CI){rights}' if path.is_dir() else rights)

    def start(self, build):
        python = self.candidate if build == 'candidate' else self.previous
        _sc('config', 'binPath=', _binary_path(python, self.data / 'config/service.json'))
        self.active = build
        _sc('start')
        _wait(RUNNING)

    def observe(self, build):
        original = build in ('original', 'restored')
        root = self.original if original else self.data
        if _status().state != RUNNING:
            raise ValueError('SCM did not retain a running service.')
        pid, image = process_identity()
        expected = self.candidate if build == 'candidate' else self.previous
        if image != expected or pid in self.pids:
            raise ValueError('The expected fresh SCM runtime is not running.')
        self.pids.append(pid)
        report = read_json(root / 'state/service-verification.json')
        identity = report['identity']
        if (report['phase'] != 'running' or identity['account_sid'] != 'S-1-5-19'
                or not identity['service_sid_enabled'] or not report['read_write_check']):
            raise ValueError('The service token or data write check failed.')
        writes = verify_writes(Operator(root / 'state'), KEYS)
        if not original:
            if report['agent_id'] != self.agent_id or durable(root) != self.copy_files:
                raise ValueError('The copied identity, assignments or durable data changed.')
        if build == 'restored':
            if registration() != self.saved or durable(root) != self.baseline_files:
                raise ValueError('Original registration or durable data did not restore exactly.')
            if inventory(self.candidate.parent / 'Lib/site-packages/ax206_dashboard') != self.payload_hash:
                raise ValueError('The candidate runtime was modified during execution.')
        return {'pid': pid, 'runtime': build, 'account': 'LocalService', 'service_sid_enabled': True,
                'saved_panels': report['saved_panels'], 'active_designers': report['active_designers'],
                'mosaic_active': report['mosaic_active'], 'writes': writes, 'durable_data_preserved': True}

    def reject_startup(self):
        invalid = self.data / 'config/rejected-service.json'
        # This unrecognized configuration filename must fail before opening output.
        _sc('config', 'binPath=', _binary_path(self.candidate, invalid))
        rejected = False
        try:
            _sc('start')
            _wait(RUNNING)
        except OSError:
            rejected = True
        _wait(STOPPED)
        if not rejected:
            raise ValueError('The deliberately invalid startup unexpectedly succeeded.')
        return {'rejected': True, 'scm_stopped': True}

    def restore(self):
        _sc('config', 'binPath=', self.saved['ImagePath'][0])
        stop_owned({self.previous, self.candidate})
        if _status().state != RUNNING:
            _sc('start')
        _wait(RUNNING)


def recover(directory):
    if not ct.windll.shell32.IsUserAnAdmin():
        raise PermissionError('Recovery requires an elevated administrator.')
    enable_service_process_access()
    record = read_json(directory / 'recovery.json')
    expected = _binary_path(Path(record['original_python']), Path(record['original_data']) / 'config/service.json')
    if record['registration']['ImagePath'][0] != expected:
        raise ValueError('Recovery record does not match the managed original paths.')
    _sc('config', 'binPath=', expected)
    allowed = {Path(record['original_python'])}
    if record.get('candidate_python'):
        allowed.add(Path(record['candidate_python']))
    stop_owned(allowed)
    if _status().state != RUNNING:
        _sc('start')
    _wait(RUNNING)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--restore-only', action='store_true')
    args = parser.parse_args()
    if args.restore_only:
        result = {'result': 'failed'}
        try:
            recover(args.output)
            record = read_json(args.output / 'recovery.json')
            original = Path(record['original_data'])
            from ax206_dashboard.service_backup import _files
            baseline = read_json(args.output / 'private-backup/backup.json')['files']
            if registration() != record['registration'] or _files(original) != baseline:
                raise ValueError('Original registration or private data differs from the offline baseline.')
            result = {'result': 'passed', 'registration_preserved': True, 'private_data_preserved': True,
                      'writes': verify_writes(Operator(original / 'state'), KEYS)}
        except Exception as exc:
            result['error'] = str(exc)
            raise
        finally:
            write_json(args.output.with_suffix('.recovery-status.json'), result)
        return
    if args.output.exists() or args.output.with_suffix('.summary.json').exists():
        parser.error('Use a new evidence directory and summary path; existing reports are retained.')
    if args.package is None:
        parser.error('--package is required for a new rehearsal.')
    backend = Windows(args.package, args.output)
    report = {'started_utc': datetime.now(timezone.utc).isoformat(), 'result': 'failed',
              'scope': 'SCM runtime handover on a private copy; original installation retained'}
    try:
        exercise(backend, report)
    except BaseException as exc:
        report['error_type'] = type(exc).__name__
        report['error'] = str(exc)
        if backend.output.exists():
            backend.persist(report)
            (backend.output / 'failure.txt').write_text(str(exc))
        raise
    finally:
        # This summary has no UUIDs, tokens, TLS material or copied data contents.
        summary = args.output.with_suffix('.summary.json')
        write_json(summary, report)


if __name__ == '__main__':
    main()
