"""Record native Mac evidence. This tool refuses to simulate launchd on another OS."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from uuid import UUID

bundle = Path(__file__).resolve().parent
sys.path.insert(0, str(bundle if (bundle / 'ax206_dashboard').is_dir() else bundle.parent))

from ax206_dashboard import macos_installation as managed
from ax206_dashboard.macos_paths import ACCOUNT, LABEL
from ax206_dashboard.state_json import read_json, write_json


def manifest(layout):
    return {str(path.relative_to(layout.data)): sha256(path.read_bytes()).hexdigest()
            for folder in ('state', 'library', 'config') for path in (layout.data / folder).rglob('*')
            if path.is_file() and not path.is_symlink() and path.name not in ('host-status.json', 'service-verification.json')}


def require_new_boot(before, current):
    try:
        previous = str(UUID(before['boot_session']))
        now = str(UUID(current['boot_session']))
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError('A valid native boot-session baseline is required.') from None
    if (previous == now or before.get('agent_id') != current.get('agent_id') or
            before.get('phase') not in ('running', 'restart', 'after-boot') or
            before.get('host', {}).get('platform') != 'darwin'):
        raise ValueError('The baseline must be the same installation from a different actual Mac boot.')


def running(layout):
    installed = managed._manifest(layout)
    state = managed._status_record(layout)
    job = managed.command('/bin/launchctl', 'print', 'system/' + LABEL)
    match = re.search(r'^\s*pid = (\d+)\s*$', job, re.M)
    if (state is None or not match or state.get('pid') != int(match[1]) or
            state.get('phase') not in ('running', 'connecting') or state.get('platform') != 'darwin'):
        raise ValueError('The system launchd job does not match a live initialized host.')
    uid = int(managed.command('/bin/ps', '-p', str(state['pid']), '-o', 'uid=').strip())
    if uid == 0 or uid != state['uid'] or uid != installed['uid']:
        raise ValueError('The service is not running under the dedicated non-root identity.')
    return state


def metric_availability(layout):
    installed = managed._manifest(layout)
    python = layout.runtime / 'releases' / installed['release'] / 'venv/bin/python'
    code = '''
import json,platform,sys,time
from pathlib import Path
from ax206_dashboard.agent_sampler import AgentSampler
from ax206_dashboard.compatibility import local_agent_id
sampler=AgentSampler(local_agent_id(Path(sys.argv[1])))
sampler.sample()
time.sleep(1)
sample=sampler.sample()
print(json.dumps({'python':sys.version.split()[0],'architecture':platform.machine(),
    'sources':[{key:row[key] for key in ('source_id','unit','available')} for row in sample['sources']]}))
'''
    return json.loads(managed.command('/usr/bin/sudo', '-u', ACCOUNT, '--', python,
                                     '-I', '-B', '-c', code, layout.data / 'state'))


def usb_probe(layout, key):
    if managed._loaded():
        raise ValueError('Stop the service before the explicit physical USB probe.')
    installed = managed._manifest(layout)
    python = layout.runtime / 'releases' / installed['release'] / 'venv/bin/python'
    code = '''
import json,sys
from ax206_dashboard.ax206 import AX206Display
from ax206_dashboard.windows_output import windows_output
with windows_output():
    panel=AX206Display(key=sys.argv[1])
    try:
        panel.open()
        panel.fill(24,64,96)
    finally:
        panel.close()
print(json.dumps({'device_key':sys.argv[1],'written':True,'released':True}))
'''
    result = managed.command('/usr/bin/sudo', '-u', ACCOUNT, '--', python, '-I', '-B', '-c', code, key)
    return json.loads(result)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=('running', 'restart', 'stopped', 'after-boot', 'after-uninstall', 'usb'))
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--before', type=Path)
    parser.add_argument('--key', help='Explicit AX206 bus/port key; USB phase paints that one panel')
    args = parser.parse_args(argv)
    if sys.platform != 'darwin' or os.geteuid() != 0:
        parser.error('Native macOS and root are required; no Mac qualification can be recorded here.')
    layout = managed.Installation()
    if args.report.resolve().is_relative_to(layout.root) or args.report.resolve() == layout.plist:
        parser.error('Keep evidence reports in a private directory outside the installation.')
    report = {'phase': args.phase, 'os': platform.mac_ver(), 'machine': platform.machine(),
              'agent_id': read_json(layout.data / 'state/agent-identity.json')['agent_id']}
    if args.phase == 'usb':
        if not args.key:
            parser.error('usb requires --key for a single explicitly selected panel.')
        report['usb'] = usb_probe(layout, args.key)
    elif args.phase == 'stopped':
        managed._manifest(layout)
        if managed._loaded():
            raise ValueError('Stop the service before taking a stopped data snapshot.')
        with managed.macos_output(layout.root / 'host.lock'):
            report['host_released'] = True
    elif args.phase == 'after-uninstall':
        if not args.before:
            parser.error('after-uninstall requires a stopped pre-uninstall snapshot via --before.')
        before = read_json(args.before)
        if (before.get('phase') != 'stopped' or before.get('agent_id') != report['agent_id'] or
                layout.plist.exists() or managed._loaded() or manifest(layout) != before['data_hashes']):
            raise ValueError('Uninstall registration or retained-data comparison failed.')
        report['data_retained'] = True
    else:
        before = running(layout)
        report['boot_epoch'] = managed.command('/usr/sbin/sysctl', '-n', 'kern.boottime').strip()
        report['boot_session'] = str(UUID(managed.command('/usr/sbin/sysctl', '-n', 'kern.bootsessionuuid').strip()))
        if args.phase == 'restart':
            managed.stop(layout)
            managed.start(layout)
            after = running(layout)
            if (after['pid'], after['started_utc']) == (before['pid'], before['started_utc']):
                raise ValueError('Restart did not replace the host process.')
            report['restarted'] = True
        elif args.phase == 'after-boot':
            if not args.before:
                parser.error('after-boot requires a pre-boot --before report.')
            require_new_boot(read_json(args.before), report)
            report['new_boot_verified'] = True
        report['host'] = running(layout)
        report['metrics'] = metric_availability(layout)
    report['data_hashes'] = manifest(layout)
    write_json(args.report.resolve(), report)
    # Credentials, samples and access codes never appear in the console report.
    print(json.dumps({key: value for key, value in report.items() if key != 'data_hashes'}, indent=2))


if __name__ == '__main__':
    main()
