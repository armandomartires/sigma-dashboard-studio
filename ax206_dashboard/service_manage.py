"""Administrator CLI for installing and controlling the Windows engine service."""

import argparse
from contextlib import contextmanager, suppress
import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from uuid import UUID

from ax206_dashboard.service_data import (
    AGENT_IDENTITY_FILE, LIBRARY_FILES, PRODUCT, SERVICE_NAME, ServicePaths, _copy, _reject_links,
    load_service_data, read_json, write_json,
)
from ax206_dashboard.windows_service import RUNNING, STOPPED, ServiceStatus


SID = f'NT SERVICE\\{SERVICE_NAME}'
MARKER = '.ax206-managed.json'
WAIT_LIMIT = 35


def _known_folder(guid):
    shell = ct.WinDLL('shell32')
    ole = ct.WinDLL('ole32')
    ole.CoTaskMemFree.argtypes = (wt.LPVOID,)
    folder_id = (ct.c_ubyte * 16).from_buffer_copy(UUID(guid).bytes_le)
    result = wt.LPWSTR()
    if shell.SHGetKnownFolderPath(ct.byref(folder_id), 0, None, ct.byref(result)):
        raise OSError(f'Could not resolve Windows known folder {guid}.')
    try:
        return Path(result.value)
    finally:
        ole.CoTaskMemFree(ct.cast(result, wt.LPVOID))


def _system_tool(program, *args):
    tool = Path(os.environ['SystemRoot']) / 'System32' / program
    result = subprocess.run([str(tool), *map(str, args)], capture_output=True, text=True, errors='replace', timeout=40)
    if result.returncode:
        raise OSError(f"{program} failed ({result.returncode}): {(result.stdout + result.stderr).strip()}")
    return result.stdout.strip()


def _sc(command, *options):
    return _system_tool('sc.exe', command, SERVICE_NAME, *options)


@contextmanager
def _service(access):
    api = ct.WinDLL('advapi32', use_last_error=True)
    api.OpenSCManagerW.argtypes = (wt.LPCWSTR, wt.LPCWSTR, wt.DWORD)
    api.OpenSCManagerW.restype = wt.HANDLE
    api.OpenServiceW.argtypes = (wt.HANDLE, wt.LPCWSTR, wt.DWORD)
    api.OpenServiceW.restype = wt.HANDLE
    api.CloseServiceHandle.argtypes = (wt.HANDLE,)
    manager = api.OpenSCManagerW(None, None, 1)
    if not manager:
        raise ct.WinError(ct.get_last_error())
    try:
        service = api.OpenServiceW(manager, SERVICE_NAME, access)
        if not service:
            error = ct.get_last_error()
            if error != 1060:  # ERROR_SERVICE_DOES_NOT_EXIST
                raise ct.WinError(error)
        try:
            yield api, service
        finally:
            if service:
                api.CloseServiceHandle(service)
    finally:
        api.CloseServiceHandle(manager)


def _status():
    with _service(4) as (api, service):  # SERVICE_QUERY_STATUS
        if not service:
            return None
        api.QueryServiceStatus.argtypes = (wt.HANDLE, ct.POINTER(ServiceStatus))
        status = ServiceStatus()
        if not api.QueryServiceStatus(service, ct.byref(status)):
            raise ct.WinError(ct.get_last_error())
        return status


def _recovery():
    class Action(ct.Structure):
        _fields_ = [('kind', wt.DWORD), ('delay', wt.DWORD)]

    class Actions(ct.Structure):
        _fields_ = [('reset', wt.DWORD), ('reboot', wt.LPWSTR), ('command', wt.LPWSTR),
                    ('count', wt.DWORD), ('actions', ct.POINTER(Action))]

    entries = (Action * 3)(Action(1, 5000), Action(1, 30000), Action(0, 0))
    actions = Actions(86400, None, None, len(entries), entries)
    crash_only = wt.BOOL(False)
    with _service(0x12) as (api, service):  # SERVICE_CHANGE_CONFIG | SERVICE_START
        api.ChangeServiceConfig2W.argtypes = (wt.HANDLE, wt.DWORD, wt.LPVOID)
        if not service:
            raise OSError('The service disappeared before recovery was configured.')
        for level, value in ((2, actions), (4, crash_only)):
            if not api.ChangeServiceConfig2W(service, level, ct.byref(value)):
                raise ct.WinError(ct.get_last_error())


def _protect(path):
    _system_tool('icacls.exe', path, '/inheritance:r', '/grant:r',
                 '*S-1-5-32-544:(OI)(CI)F', '*S-1-5-18:(OI)(CI)F')


def _access(path, rights):
    _system_tool('icacls.exe', path, '/grant:r', f'{SID}:{rights}', '*S-1-3-4:(OI)(CI)(RC)')


def _browser_discovery(data):
    discovery = data / 'discovery'
    discovery.mkdir(exist_ok=True)
    _reject_links(data, discovery)
    _access(discovery, '(OI)(CI)F')
    _system_tool('icacls.exe', discovery, '/grant:r', '*S-1-5-32-545:(OI)(CI)RX')


def _mark(path):
    write_json(path / MARKER, {'service': SERVICE_NAME, 'version': 1})


def _owned(path, anchor):
    if path != anchor / PRODUCT or path.resolve() != path:
        raise ValueError(f'Unexpected installation path: {path}')
    if read_json(path / MARKER) != {'service': SERVICE_NAME, 'version': 1}:
        raise ValueError(f'The directory is not an AX206 service installation: {path}')
    _reject_links(anchor, path / MARKER)


def _remove_payload(path, anchor):
    _owned(path, anchor)
    if Path(sys.executable).resolve().is_relative_to(path):
        raise ValueError('Run uninstall from the separate build package.')
    if any(item.name not in (MARKER, 'runtime') for item in path.iterdir()):
        raise ValueError(f'Unexpected files in the managed service payload: {path}')
    runtime = path / 'runtime'
    deadline = time.monotonic() + 10
    while runtime.exists():
        try:
            # Keep the ownership marker available if deletion needs another attempt.
            shutil.rmtree(runtime)
        except PermissionError as exc:
            if getattr(exc, 'winerror', None) not in (5, 32, 33) or time.monotonic() >= deadline:
                raise
            time.sleep(.2)
    (path / MARKER).unlink()
    path.rmdir()


def _register_events():
    import winreg
    path = r'SYSTEM\CurrentControlSet\Services\EventLog\Application' + '\\' + SERVICE_NAME
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, 'EventMessageFile', 0, winreg.REG_EXPAND_SZ,
                          r'%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\EventLogMessages.dll')
        winreg.SetValueEx(key, 'TypesSupported', 0, winreg.REG_DWORD, 7)


def _binary_path(python, config):
    return f'"{python}" -I -B -m ax206_dashboard.windows_service --config "{config}"'


def _check_registration(binaries, config):
    if _status() is None:
        return
    import winreg
    path = r'SYSTEM\CurrentControlSet\Services' + '\\' + SERVICE_NAME
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
        executable, _ = winreg.QueryValueEx(key, 'ImagePath')
        account, _ = winreg.QueryValueEx(key, 'ObjectName')
    if executable.casefold() != _binary_path(binaries / 'runtime' / 'python.exe', config).casefold() or (
        account.casefold() != r'NT AUTHORITY\LocalService'.casefold()
    ):
        raise ValueError('The registered service does not match the managed AX206 installation.')


def _promote_stage(stage, data):
    if stage is None:
        raise ValueError('A new service installation requires an explicit import stage.')
    stage = Path(stage).resolve(strict=True)
    config_path = stage / 'config' / 'service.json'
    _reject_links(stage, config_path)
    config = read_json(config_path)
    for field, name in (('state_directory', 'state'), ('library_directory', 'library'), ('log_directory', 'logs')):
        if Path(config[field]) != data / name:
            raise ValueError('The staged service paths do not point to the final ProgramData directory.')
    pending = Path(tempfile.mkdtemp(prefix='.ax206-install-', dir=data.parent))
    try:
        _protect(pending)
        for name in ('config', 'state', 'library', 'logs'):
            (pending / name).mkdir()
        for relative in ('config/service.json', f'state/{AGENT_IDENTITY_FILE}', 'state/displays.json',
                         'state/plugins.json', 'state/settings.json'):
            source = stage / relative
            if source.exists() or source.is_symlink():
                _copy(stage, source, pending / relative)
        for pattern in LIBRARY_FILES:
            for source in (stage / 'library').glob(pattern):
                relative = source.relative_to(stage)
                _copy(stage, source, pending / relative)
        _mark(pending)
        pending.rename(data)
    finally:
        if pending.exists() and pending.resolve().parent == data.parent.resolve() and pending.name.startswith('.ax206-install-'):
            shutil.rmtree(pending)


def _install(package, stage, binaries, data, programs, program_data):
    if _status() is not None or binaries.exists():
        raise ValueError('A service or payload already exists. Uninstall it before reinstalling.')
    source = Path(package).resolve(strict=True)
    if not (source / 'runtime' / 'python.exe').is_file() or not (source / 'runtime-versions.txt').is_file():
        raise ValueError('Select the root of a built AX206 service package.')
    for root, anchor in ((binaries, programs), (data, program_data)):
        root.parent.mkdir(exist_ok=True)
        _reject_links(anchor, root.parent)
    if data.exists():
        _owned(data, program_data)
        if stage is not None:
            raise ValueError('Retained data already exists. Omit --stage to reuse it.')
    else:
        _promote_stage(stage, data)
    ServicePaths.load(data / 'config' / 'service.json')

    binaries.mkdir()
    _protect(binaries)
    _mark(binaries)
    registered = False
    try:
        for item in (source / 'runtime').rglob('*'):
            _reject_links(source, item)
        shutil.copytree(source / 'runtime', binaries / 'runtime')
        config = data / 'config' / 'service.json'
        python = binaries / 'runtime' / 'python.exe'
        command = [str(python), '-I', '-B', '-m', 'ax206_dashboard.windows_service', '--config', str(config)]
        subprocess.run([*command, '--check'], check=True, timeout=25)
        bin_path = _binary_path(python, config)
        _sc('create', 'binPath=', bin_path, 'type=', 'own', 'obj=', r'NT AUTHORITY\LocalService',
            'start=', 'disabled', 'DisplayName=', 'AX206 Dashboard Engine')
        registered = True
        _sc('sidtype', 'unrestricted')
        _recovery()
        _access(binaries, '(OI)(CI)RX')
        _access(data, 'RX')
        _access(data / 'config', '(OI)(CI)RX')
        for name in ('state', 'library', 'logs'):
            # The dedicated SID must be able to secure newly created private
            # state after shared-account implicit owner rights are suppressed.
            _access(data / name, '(OI)(CI)F')
        _browser_discovery(data)
        _register_events()
        _sc('config', 'start=', 'demand')
    except Exception:
        if registered:
            with suppress(OSError):
                _sc('delete')
        _remove_payload(binaries, programs)
        raise


def _wait(expected):
    deadline = time.monotonic() + WAIT_LIMIT
    while time.monotonic() < deadline:
        status = _status()
        if status is not None and status.state == expected:
            return
        if status is None or expected == RUNNING and status.state == STOPPED:
            raise OSError('The service stopped before it became ready. Check the Application event log.')
        time.sleep(.2)
    raise OSError(f'The service did not reach state {expected} within {WAIT_LIMIT} seconds.')


def _stop():
    status = _status()
    if status is not None and status.state != STOPPED:
        if status.state != 3:
            _sc('stop')
        _wait(STOPPED)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('install', 'start', 'stop', 'restart', 'delayed-start', 'manual-start',
                                           'probe', 'status', 'browser-access', 'uninstall',
                                           'agent-invite', 'agents', 'agent-revoke'))
    parser.add_argument('--package', type=Path, default=Path(sys.executable).parent.parent)
    parser.add_argument('--stage', type=Path)
    parser.add_argument('--panel', action='append', default=[])
    parser.add_argument('--agent-id')
    parser.add_argument('--endpoint', help='HTTPS agent origin matching the server certificate')
    parser.add_argument('--ca', type=Path, help='out-of-band trusted PEM certificate or CA')
    parser.add_argument('--invitation-directory', type=Path, help='new private directory for invitation.json')
    args = parser.parse_args()
    if os.name != 'nt' or not ct.WinDLL('shell32').IsUserAnAdmin():
        parser.exit(1, 'An elevated Windows administrator token is required for service management.\n')
    try:
        programs = _known_folder('905e63b6-c1bf-494e-b29c-65b732d3d21a')
        program_data = _known_folder('62ab5d82-fdc1-4dc3-a9dd-070d1d495d97')
        binaries, data = programs / PRODUCT, program_data / PRODUCT
        if args.action == 'install':
            _install(args.package, args.stage, binaries, data, programs, program_data)
            print('AX206 service installed in Manual mode.')
            return
        if args.action == 'status':
            print(_sc('query') if _status() is not None else 'Service is not registered.')
            verification = data / 'state' / 'service-verification.json'
            if verification.is_file():
                print(verification.read_text(encoding='utf-8'))
            return
        if args.action != 'uninstall':
            current = _status()
            if current is None:
                raise ValueError('The AX206 Windows service is not installed. Run service management install '
                                 'with --package pointing to a built service package first.')
            if args.action in ('browser-access', 'agent-invite', 'agents', 'agent-revoke') and current.state != RUNNING:
                raise ValueError('The AX206 Windows service is not running. Run service management start first.')
        _owned(binaries, programs)
        _owned(data, program_data)
        config = data / 'config' / 'service.json'
        _check_registration(binaries, config)
        if args.action in ('agent-invite', 'agents', 'agent-revoke'):
            _pairing_action(args, data, config)
        elif args.action == 'browser-access':
            from ax206_dashboard.studio_http import browser_access

            status = _status()
            if status is None or status.state != RUNNING:
                raise ValueError('Start the service before opening the browser.')
            paths = ServicePaths.load(config)
            report = read_json(paths.state / 'service-verification.json')
            listener = report.get('browser', {})
            port = listener.get('port')
            if (report.get('phase') != 'running' or listener.get('state') != 'listening' or
                    type(port) is not int or not 1024 <= port <= 65535):
                raise ValueError('The local browser endpoint is unavailable. Check service status and logs.')
            print(f'http://127.0.0.1:{port}/')
            print(browser_access(paths.state))
        elif args.action == 'uninstall':
            if _status() is not None:
                _sc('config', 'start=', 'disabled')
                _stop()
                _sc('delete')
            _remove_payload(binaries, programs)
            print(f'Service removed. Data retained at {data}.')
        elif args.action == 'probe':
            status = _status()
            if status is None or status.state != STOPPED:
                raise ValueError('Stop the service before selecting probe panels.')
            paths = ServicePaths.load(config)
            panels, _plugins = load_service_data(paths.state, paths.library)
            keys = set(args.panel)
            if len(keys) != len(args.panel) or keys - {panel['key'] for panel in panels.values()}:
                raise ValueError('Probe keys must be distinct saved panel keys.')
            _sc('config', 'start=', 'demand')
            write_json(config, {**read_json(config), 'verify_panel_keys': args.panel})
        elif args.action == 'delayed-start':
            if ServicePaths.load(config).verify_keys:
                raise ValueError('Clear probe panels before enabling delayed startup.')
            _sc('config', 'start=', 'delayed-auto')
        elif args.action == 'manual-start':
            _sc('config', 'start=', 'demand')
        elif args.action == 'stop':
            _stop()
        else:
            if args.action == 'restart':
                _stop()
            current = _status()
            if current is None or current.state != RUNNING:
                _sc('start')
            _wait(RUNNING)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'Service management failed: {exc}\n')


def _pairing_action(args, data, config):
    """Operator management goes through the running owner, never a second registry writer."""
    from http.client import HTTPConnection
    import json

    from ax206_dashboard.agent_transport import AgentClient
    from ax206_dashboard.pairing import private_directory
    from ax206_dashboard.studio_http import browser_access

    if args.action == 'agent-invite':
        if not args.endpoint or args.ca is None or args.invitation_directory is None:
            raise ValueError('agent-invite requires --endpoint, --ca and --invitation-directory.')
        if args.invitation_directory.exists():
            raise ValueError('Choose a new private invitation directory.')
        ca_pem = args.ca.read_text(encoding='utf-8')
        AgentClient(args.endpoint, ca_pem, '')  # Validate origin and trust before issuing a secret.
    if args.action == 'agent-revoke' and not args.agent_id:
        raise ValueError('agent-revoke requires --agent-id.')
    paths = ServicePaths.load(config)
    report = read_json(paths.state / 'service-verification.json')
    port = report.get('browser', {}).get('port')
    if report.get('phase') != 'running' or type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('Start the browser-enabled service before managing agents.')
    origin = f'http://127.0.0.1:{port}'

    def call(resource, body=None, token=None):
        connection = HTTPConnection('127.0.0.1', port, timeout=6)
        headers = {'Origin': origin, 'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        try:
            connection.request('POST' if body is not None else 'GET', '/api/v1/' + resource,
                               json.dumps(body) if body is not None else None, headers)
            response = connection.getresponse()
            value = json.loads(response.read(65536))
            if response.status not in (200, 201):
                raise ValueError(value.get('error', {}).get('message', 'Agent management failed.'))
            return value
        finally:
            connection.close()

    session = call('session', {'access_code': browser_access(paths.state)})['token']
    if args.action == 'agent-invite':
        directory = private_directory(args.invitation_directory)
        invitation = call('agent-invitations', {}, session)
        write_json(directory / 'invitation.json', {**invitation, 'endpoint': args.endpoint, 'ca_pem': ca_pem})
        print(f'Invitation saved to {directory / "invitation.json"}; expires in 300 seconds.')
    elif args.action == 'agent-revoke':
        print(json.dumps(call('agent-revoke', {'agent_id': args.agent_id}, session)))
    else:
        print(json.dumps(call('agents', token=session), indent=2))


if __name__ == '__main__':
    main()
