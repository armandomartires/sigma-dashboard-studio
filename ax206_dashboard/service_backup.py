"""Offline same-host service-data snapshots; never start a restored identity."""

import argparse
import platform
from pathlib import Path
import shutil

from ax206_dashboard.integrity import inventory, ordinary, verify
from ax206_dashboard.pairing import private_directory
from ax206_dashboard.service_data import ServicePaths, read_json, write_json


MANIFEST = 'backup.json'
TREES = ('config', 'state', 'library')
TRANSIENT = {'state/host-status.json', 'state/service-verification.json'}


def _offline(confirmed):
    if confirmed is not True:
        raise ValueError('Stop every engine/agent/Studio writer and confirm offline operation.')


def _new(path):
    path = Path(path).absolute()
    if str(path).startswith(('\\\\', '//')) or path.resolve() != path:
        raise ValueError('Choose an absolute local destination without links or parent traversal.')
    for parent in path.parents:
        if parent.exists() or parent.is_symlink():
            ordinary(parent)
    if path.exists() or path.is_symlink():
        raise ValueError('Choose a new destination; existing data is never overwritten.')
    private_directory(path)
    return path


def _separate(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    if source.is_relative_to(output) or output.is_relative_to(source):
        raise ValueError('Source and destination must be separate directory trees.')


def _files(root):
    result = {}
    for tree in TREES:
        for name, record in inventory(root / tree).items():
            qualified = f'{tree}/{name}'
            if qualified not in TRANSIENT:
                result[qualified] = record
    return result


def backup(root, output, *, offline=False):
    _offline(offline)
    root = Path(root).absolute()
    _separate(root, output)
    ServicePaths.load(root / 'config/service.json')
    config = read_json(root / 'config/service.json')
    before = _files(root)
    # A snapshot must carry the listener's complete private trust material.
    for field in ('certificate', 'key'):
        value = config.get('pairing', {}).get(field)
        if value is not None:
            path = Path(value)
            if (not path.is_absolute() or not path.is_relative_to(root / 'config')
                    or '..' in path.parts or path.relative_to(root).as_posix() not in before):
                raise ValueError('Move listener certificates and keys into config before backup.')
    output = _new(output)
    for name in before:
        target = output / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copyfile(root / name, target)
        target.chmod(0o600)
    verify(output, before)
    if before != _files(root):
        raise ValueError('Source changed; discard this incomplete backup and stop all writers.')
    # Written last: a partial directory is never a valid backup.
    write_json(output / MANIFEST, {'format': 'ax206-service-backup', 'version': 1,
                                  'source_root': str(root), 'system': platform.system(), 'files': before})
    return output


def restore(snapshot, output, *, offline=False):
    _offline(offline)
    snapshot = Path(snapshot).absolute()
    _separate(snapshot, output)
    raw = read_json(snapshot / MANIFEST)
    if (not isinstance(raw, dict) or raw.get('format') != 'ax206-service-backup'
            or type(raw.get('version')) is not int or raw['version'] != 1
            or not isinstance(raw.get('source_root'), str)
            or not Path(raw['source_root']).is_absolute()
            or raw.get('system') != platform.system()):
        raise ValueError('Unsupported backup format.')
    files = raw.get('files')
    verify(snapshot, files, exclude=(MANIFEST,))
    if any(name.split('/')[0] not in TREES for name in files):
        raise ValueError('Backup contains an unsupported data tree.')
    config = read_json(snapshot / 'config/service.json')
    original = Path(raw['source_root'])
    for field, tree in (('state_directory', 'state'), ('library_directory', 'library'), ('log_directory', 'logs')):
        if config.get(field) != str(original / tree):
            raise ValueError('Backup configuration does not match its source root.')
    output = _new(output)
    for tree in (*TREES, 'logs', 'discovery'):
        (output / tree).mkdir(mode=0o700)
    for name in files:
        target = output / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copyfile(snapshot / name, target)
        target.chmod(0o600)
    verify(snapshot, files, exclude=(MANIFEST,))
    if _files(output) != files:
        raise ValueError('Restored data failed verification.')
    for field, tree in (('state_directory', 'state'), ('library_directory', 'library'), ('log_directory', 'logs')):
        config[field] = str(output / tree)
    for field in ('certificate', 'key'):
        value = config.get('pairing', {}).get(field)
        if value is not None:
            relative = Path(value).relative_to(original / 'config')
            config['pairing'][field] = str(output / 'config' / relative)
    write_json(output / 'config/service.json', config)
    ServicePaths.load(output / 'config/service.json')
    from ax206_dashboard.service_data import validate_library
    validate_library(output / 'state', output / 'library')
    # Credentials and output catalogs keep their original bytes; refuse unknown schemas.
    for name in ('agent-identity.json', 'pairing/agents.json', 'pairing/credential.json'):
        path = output / 'state' / name
        if path.exists():
            document = read_json(path)
            if not isinstance(document, dict) or type(document.get('version')) is not int or document['version'] != 1:
                raise ValueError('Unsupported durable identity/pairing schema.')
    from ax206_dashboard.remote_output import RemoteOutputs
    RemoteOutputs(output / 'state/pairing')
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('backup', 'restore'))
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--offline', action='store_true', help='Confirm all writers are stopped.')
    args = parser.parse_args()
    try:
        function = backup if args.action == 'backup' else restore
        function(args.source, args.output, offline=args.offline)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f'Offline operation failed: {exc}\n')
    print('Completed. Keep this private; restored data is staged and has not been started.')


if __name__ == '__main__':
    main()
