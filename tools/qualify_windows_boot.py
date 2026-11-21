"""Prepare an inert pre-sign-in Windows boot probe with unconditional restoration."""

import argparse
import ctypes as ct
from ctypes import wintypes as wt
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from uuid import UUID, uuid4
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))


def task_xml(python, script, output):
    namespace = 'http://schemas.microsoft.com/windows/2004/02/mit/task'
    ET.register_namespace('', namespace)
    def child(parent, name, text=None, **attrs):
        node = ET.SubElement(parent, '{' + namespace + '}' + name, attrs)
        node.text = text
        return node
    root = ET.Element('{' + namespace + '}Task', {'version': '1.2'})
    trigger = child(child(root, 'Triggers'), 'BootTrigger')
    child(trigger, 'Enabled', 'true')
    principal = child(child(root, 'Principals'), 'Principal', id='Author')
    child(principal, 'UserId', 'S-1-5-18')
    child(principal, 'RunLevel', 'HighestAvailable')
    settings = child(root, 'Settings')
    for name, value in (('MultipleInstancesPolicy', 'IgnoreNew'), ('DisallowStartIfOnBatteries', 'false'),
                        ('StopIfGoingOnBatteries', 'false'), ('StartWhenAvailable', 'false'),
                        ('Enabled', 'false'), ('ExecutionTimeLimit', 'PT10M')):
        child(settings, name, value)
    action = child(child(root, 'Actions', Context='Author'), 'Exec')
    child(action, 'Command', str(python))
    child(action, 'Arguments', subprocess.list2cmdline(['-I', '-B', str(script), 'after-boot', '--output', str(output)]))
    return ET.tostring(root, encoding='unicode')


def uptime():
    kernel = ct.WinDLL('kernel32')
    kernel.GetTickCount64.restype = ct.c_ulonglong
    return kernel.GetTickCount64() / 1000


def interactive_users_present():
    class Session(ct.Structure):
        _fields_ = [('identifier', wt.DWORD), ('station', wt.LPWSTR), ('state', wt.DWORD)]
    api = ct.WinDLL('wtsapi32', use_last_error=True)
    api.WTSEnumerateSessionsW.argtypes = (wt.HANDLE, wt.DWORD, wt.DWORD, ct.POINTER(ct.POINTER(Session)), ct.POINTER(wt.DWORD))
    api.WTSQuerySessionInformationW.argtypes = (wt.HANDLE, wt.DWORD, wt.DWORD, ct.POINTER(wt.LPWSTR), ct.POINTER(wt.DWORD))
    api.WTSFreeMemory.argtypes = (wt.LPVOID,)
    sessions, count = ct.POINTER(Session)(), wt.DWORD()
    if not api.WTSEnumerateSessionsW(None, 0, 1, ct.byref(sessions), ct.byref(count)):
        raise ct.WinError(ct.get_last_error())
    try:
        for index in range(count.value):
            # Session 0 is services; listening/reset/down/init stations are not sign-ins.
            if sessions[index].identifier == 0 or sessions[index].state >= 6:
                continue
            value, size = wt.LPWSTR(), wt.DWORD()
            if not api.WTSQuerySessionInformationW(None, sessions[index].identifier, 5, ct.byref(value), ct.byref(size)):
                raise ct.WinError(ct.get_last_error())
            try:
                if value.value:
                    return True
            finally:
                api.WTSFreeMemory(ct.cast(value, wt.LPVOID))
        return False
    finally:
        api.WTSFreeMemory(sessions)


class Boot:
    def __init__(self, output):
        from verify_windows_upgrade import read_json, _known_folder
        from ax206_dashboard.integrity import ordinary
        self.output = output.absolute()
        anchor = _known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97') / 'SigmaRecon/AX206 Boot Verification'
        if self.output.parent != anchor or self.output.name != UUID(self.output.name).hex:
            raise ValueError('Select an existing managed boot verification directory.')
        for part in (self.output, *self.output.parents):
            ordinary(part)
        self.record = read_json(self.output / 'boot.json')
        self.task = 'SigmaRecon-S006-Boot-' + self.output.name

    def persist(self, report):
        from verify_windows_upgrade import write_json
        write_json(self.output / 'report.json', report)
        # Allowlisted sibling summary only; private copies/journal remain protected.
        (self.output.parent / (self.output.name + '.summary.json')).write_text(json.dumps(report, indent=2))

    def confirm_boot(self):
        if self.record['phase'] != 'armed' or uptime() >= self.record['prepared_uptime']:
            raise ValueError('A new boot following explicit arming has not been observed.')
        if interactive_users_present():
            raise ValueError('A user signed in before pre-sign-in output was qualified.')

    def observe_candidate(self):
        from verify_windows_upgrade import process_identity, read_json, KEYS, Operator, verify_writes
        deadline = time.monotonic() + 180
        last_error = None
        while time.monotonic() < deadline:
            try:
                pid, image = process_identity()
                if image != Path(self.record['candidate_python']):
                    raise ValueError('The candidate SCM process is not running.')
                data = Path(self.record['candidate_data'])
                report = read_json(data / 'state/service-verification.json')
                if report['identity']['account_sid'] != 'S-1-5-19' or not report['identity']['service_sid_enabled']:
                    raise ValueError('The candidate service token is invalid.')
                writes = verify_writes(Operator(data / 'state'), KEYS)
                if interactive_users_present():
                    raise ValueError('A user signed in before output qualification completed.')
                return {'pid': pid, 'account': 'LocalService', 'service_sid_enabled': True,
                        'pre_sign_in': True, 'writes': writes, 'candidate_commit': self.record['candidate_commit']}
            except (OSError, ValueError, KeyError, TimeoutError) as exc:
                last_error = exc
                time.sleep(.5)
        raise TimeoutError('Candidate boot output did not become ready.') from last_error

    def restore_original(self):
        import winreg
        from verify_windows_upgrade import _sc, REGISTRY, recover
        # Restore startup policy before recovering the original image/configuration.
        _sc('config', 'start=', 'demand')
        delayed = self.record['registration']['DelayedAutoStart']
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, REGISTRY, 0, winreg.KEY_SET_VALUE) as key:
            if delayed is None:
                try:
                    winreg.DeleteValue(key, 'DelayedAutoStart')
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(key, 'DelayedAutoStart', 0, delayed[1], delayed[0])
        recover(self.output)

    def audit_original(self):
        from verify_windows_upgrade import registration, read_json, Operator, verify_writes, KEYS
        from ax206_dashboard.service_backup import _files
        data = Path(self.record['original_data'])
        baseline = read_json(self.output / 'private-backup/backup.json')['files']
        if registration() != self.record['registration'] or _files(data) != baseline:
            raise ValueError('Original registration/private data did not restore exactly.')
        return {'registration_identical': True, 'private_data_identical': True,
                'writes': verify_writes(Operator(data / 'state'), KEYS)}

    def finish(self):
        from ax206_dashboard.service_manage import _system_tool
        _system_tool('schtasks.exe', '/Delete', '/TN', self.task, '/F')
        self.record['phase'] = 'restored'
        from ax206_dashboard.state_json import write_json
        write_json(self.output / 'boot.json', self.record)


def finish_preparation(package, output, backend):
    from verify_windows_upgrade import _protect, read_json, write_json
    from ax206_dashboard.service_manage import _system_tool
    from ax206_dashboard.release import check
    backend.observe('restored')
    helpers = backend.payload / 'boot-tools'
    helpers.mkdir()
    _protect(helpers)
    for name in ('qualify_windows_boot.py', 'boot_verification_steps.py', 'verify_windows_upgrade.py',
                 'rehearse_browser_cutover.py', 'service_upgrade_steps.py'):
        shutil.copyfile(Path(__file__).with_name(name), helpers / name)
    record = read_json(output / 'recovery.json')
    record.update(phase='prepared', candidate_data=str(backend.data), candidate_commit=check(package)['source_commit'],
                  prepared_uptime=uptime(), prepared_utc=datetime.now(timezone.utc).isoformat())
    write_json(output / 'boot.json', record)
    xml = output / 'task.xml'
    xml.write_text(task_xml(backend.candidate, helpers / 'qualify_windows_boot.py', output), encoding='utf-16')
    task = 'SigmaRecon-S006-Boot-' + output.name
    _system_tool('schtasks.exe', '/Create', '/TN', task, '/XML', xml, '/F')
    print(f'Prepared (task disabled; original service unchanged): {output}')
    return output


def prepare(package):
    from verify_windows_upgrade import Windows, _known_folder, _protect, registration
    root = _known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97') / 'SigmaRecon/AX206 Boot Verification'
    root.mkdir(exist_ok=True)
    _protect(root)
    output = root / uuid4().hex
    backend = Windows(package, output)
    backend.prepare()
    if registration()['Start'][0] != 3:
        raise ValueError('This workstation boot rehearsal requires its original Manual startup policy.')
    try:
        backend.stop()
        backend.snapshot()
    finally:
        backend.restore()
    return finish_preparation(package, output, backend)


def resume_preparation(package, output):
    """Reuse a verified offline snapshot after interrupted preparation, without Stop."""
    from verify_windows_upgrade import Windows, _known_folder, _protect, _access, read_json, registration, durable
    from ax206_dashboard.service_backup import restore, _files
    from ax206_dashboard.integrity import inventory, ordinary, verify
    from ax206_dashboard.release import check
    output = output.absolute()
    anchor = _known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97') / 'SigmaRecon/AX206 Boot Verification'
    if output.parent != anchor or output.name != UUID(output.name).hex or (output / 'boot.json').exists():
        raise ValueError('Select an unfinished managed boot snapshot.')
    for path in (output, *output.parents):
        ordinary(path)
    record = read_json(output / 'recovery.json')
    snapshot = read_json(output / 'private-backup/backup.json')
    backend = Windows(package, output)
    if registration() != record['registration'] or _files(backend.original) != snapshot['files']:
        raise ValueError('Restore the original service and exact private data before resuming preparation.')
    backend.saved, backend.baseline_files = record['registration'], snapshot['files']
    backend.candidate = Path(record['candidate_python'])
    backend.payload = backend.candidate.parent.parent
    expected_parent = backend.previous.parents[2] / 'AX206 Dashboard Verification'
    if backend.payload.parent != expected_parent or backend.payload.name != UUID(backend.payload.name).hex:
        raise ValueError('The retained candidate runtime is outside managed verification storage.')
    release = check(package)
    if release['kind'] != 'windows-runtime' or release['source_dirty']:
        raise ValueError('Use a clean Windows runtime package.')
    files = {name[len('runtime/'):]: value for name, value in release['files'].items() if name.startswith('runtime/')}
    verify(backend.payload / 'runtime', files)
    restore(output / 'private-backup', backend.data, offline=True)
    _protect(backend.data)
    _access(backend.data, 'RX')
    backend.grant_tree(backend.data / 'config', 'RX')
    for name in ('state', 'library', 'logs', 'discovery'):
        backend.grant_tree(backend.data / name, 'F')
    _access(backend.data.parent, 'RX')
    backend.copy_files = durable(backend.data)
    backend.agent_id = read_json(backend.data / 'state/agent-identity.json')['agent_id']
    backend.payload_hash = inventory(backend.candidate.parent / 'Lib/site-packages/ax206_dashboard')
    return finish_preparation(package, output, backend)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'resume-prepare', 'arm', 'after-boot', 'restore', 'session-check'))
    parser.add_argument('--package', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if os.name != 'nt' or not ct.windll.shell32.IsUserAnAdmin():
        parser.error('An elevated Windows administrator is required.')
    if args.action == 'session-check':
        print('Interactive users present:', interactive_users_present())
        return
    if args.action == 'prepare':
        if args.package is None:
            parser.error('prepare requires a clean candidate --package.')
        prepare(args.package)
        return
    if args.action == 'resume-prepare':
        if args.package is None or args.output is None:
            parser.error('resume-prepare requires --package and the existing private --output snapshot.')
        resume_preparation(args.package, args.output)
        return
    if args.output is None:
        parser.error('Select the private --output directory printed by prepare.')
    backend = Boot(args.output)
    if args.action == 'arm':
        from verify_windows_upgrade import _sc, _binary_path, registration, read_json, write_json
        from ax206_dashboard.service_backup import _files
        from ax206_dashboard.service_manage import _system_tool
        if backend.record['phase'] != 'prepared' or registration() != backend.record['registration']:
            raise ValueError('The prepared original service registration has changed.')
        baseline = read_json(backend.output / 'private-backup/backup.json')['files']
        if _files(Path(backend.record['original_data'])) != baseline:
            raise ValueError('Original data changed; prepare a new boot rehearsal.')
        try:
            backend.record['phase'] = 'armed'
            backend.record['prepared_uptime'] = uptime()
            write_json(backend.output / 'boot.json', backend.record)
            _system_tool('schtasks.exe', '/Change', '/TN', backend.task, '/ENABLE')
            _sc('config', 'binPath=', _binary_path(Path(backend.record['candidate_python']), Path(backend.record['candidate_data']) / 'config/service.json'))
            _sc('config', 'start=', 'auto')
        except BaseException:
            backend.restore_original()
            backend.finish()
            raise
        print('Armed for the next full Windows shutdown/power-on. No shutdown was initiated.')
    elif args.action == 'restore':
        backend.restore_original()
        report = {'result': 'restored-without-boot-qualification', 'original_restored': backend.audit_original()}
        backend.finish()
        backend.persist(report)
    else:
        from boot_verification_steps import verify
        report = {'result': 'failed', 'scope': 'pre-sign-in candidate output; original installation retained'}
        try:
            verify(backend, report)
        except BaseException as exc:
            report['error_type'] = type(exc).__name__
            backend.persist(report)
            raise


if __name__ == '__main__':
    main()
