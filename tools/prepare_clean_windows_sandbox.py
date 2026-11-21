"""Prepare a disposable, offline Windows Sandbox installer check from an allowlisted package."""

import argparse
from pathlib import Path
import shutil
import socket
from uuid import uuid4
from xml.etree import ElementTree as ET
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ax206_dashboard.release import check
from ax206_dashboard.state_json import write_json


def configuration(input_path, output_path):
    root = ET.Element('Configuration')
    for name in ('Networking', 'vGPU', 'AudioInput', 'VideoInput', 'PrinterRedirection', 'ClipboardRedirection'):
        ET.SubElement(root, name).text = 'Disable'
    ET.SubElement(root, 'ProtectedClient').text = 'Enable'
    ET.SubElement(root, 'MemoryInMB').text = '2048'
    folders = ET.SubElement(root, 'MappedFolders')
    for host, guest, read_only in ((input_path, 'C:\\S006Input', 'true'),
                                  (output_path, 'C:\\S006Output', 'false')):
        folder = ET.SubElement(folders, 'MappedFolder')
        for key, value in (('HostFolder', str(Path(host).absolute())), ('SandboxFolder', guest), ('ReadOnly', read_only)):
            ET.SubElement(folder, key).text = value
    ET.SubElement(ET.SubElement(root, 'LogonCommand'), 'Command').text = 'cmd.exe /c C:\\S006Input\\start.cmd'
    return ET.tostring(root, encoding='unicode')


def prepare(package, output):
    source = Path(__file__).resolve().parent
    package, output = Path(package).resolve(), Path(output).absolute()
    if output.exists():
        raise ValueError('Use a new output directory.')
    release = check(package)
    if release['kind'] != 'windows-runtime' or release['source_dirty']:
        raise ValueError('Use a clean verified Windows runtime package.')
    output.mkdir(parents=True)
    incoming, outgoing = output / 'input', output / 'output'
    incoming.mkdir()
    outgoing.mkdir()
    shutil.copytree(package, incoming / 'package')
    for name in ('verify_clean_windows.py', 'rehearse_browser_cutover.py'):
        shutil.copyfile(source / name, incoming / name)
    write_json(incoming / 'guard.json', {'purpose': 'ax206-s006-clean-sandbox',
        'nonce': str(uuid4()), 'host_name': socket.gethostname()})
    (incoming / 'start.cmd').write_text('@echo off\n'
        '"C:\\S006Input\\package\\runtime\\python.exe" -I -B "C:\\S006Input\\verify_clean_windows.py" '
        '--package C:\\S006Input\\package --guard C:\\S006Input\\guard.json '
        '--output C:\\S006Output\\summary.json --shutdown > C:\\S006Output\\runner.log 2>&1\n', encoding='utf-8')
    (output / 'verify.wsb').write_text(configuration(incoming, outgoing), encoding='utf-8')
    return output / 'verify.wsb'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(prepare(args.package, args.output))
