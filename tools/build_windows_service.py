"""Build a private Windows Python runtime and AX206 service package."""

import argparse
from importlib import metadata
import os
from pathlib import Path
import shutil
import sys

from packaging.requirements import Requirement

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ax206_dashboard.release import check_dependencies, record


def build(output):
    if os.name != 'nt':
        raise ValueError('Build the Windows package with an installed Windows Python.')
    check_dependencies()
    source = Path(__file__).resolve().parent.parent
    base = Path(sys.base_prefix)
    python_dll = f'python{sys.version_info.major}{sys.version_info.minor}.dll'
    for name in ('python.exe', python_dll, 'python3.dll', 'LICENSE.txt'):
        if not (base / name).is_file():
            raise ValueError(f'The build Python is missing {name}.')
    output.mkdir(parents=True)
    runtime = output / 'runtime'
    runtime.mkdir()
    for path in (base / 'python.exe', base / 'LICENSE.txt', *base.glob('*.dll')):
        shutil.copyfile(path, runtime / path.name)
    shutil.copytree(base / 'Lib', runtime / 'Lib',
                    ignore=shutil.ignore_patterns('site-packages', '__pycache__', 'test', 'idlelib', 'ensurepip'))
    for name in ('DLLs', 'tcl'):
        shutil.copytree(base / name, runtime / name, ignore=shutil.ignore_patterns('__pycache__'))
    site = runtime / 'Lib' / 'site-packages'
    site.mkdir()
    versions = []
    pending = ['pyusb', 'libusb-package', 'Pillow']
    copied = set()
    while pending:
        name = pending.pop()
        distribution = metadata.distribution(name)
        canonical = distribution.metadata['Name']
        if canonical in copied:
            continue
        copied.add(canonical)
        versions.append(f'{canonical}=={distribution.version}')
        for requirement in map(Requirement, distribution.requires or ()):
            if requirement.marker is None or requirement.marker.evaluate({'extra': ''}):
                pending.append(requirement.name)
        for item in distribution.files or ():
            if item.is_absolute() or '..' in item.parts or '__pycache__' in item.parts or item.suffix == '.pyc':
                continue
            destination = site / item
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(distribution.locate_file(item), destination)
    shutil.copytree(source / 'ax206_dashboard', site / 'ax206_dashboard',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in ('windows-service.md', 'windows-service-lifecycle.md', 'browser-studio.md', 'browser-cutover.md',
                 'library-migration.md', 'paired-agents.md', 'release-verification.md', 'service-upgrade-verification.md', 'local-package-updates.md'):
        shutil.copyfile(source / 'docs' / name, output / name)
    (output / 'runtime-versions.txt').write_text(
        '\n'.join([f'Python {sys.version.split()[0]}', *sorted(versions)]) + '\n', encoding='utf-8')
    record(output, source, 'windows-runtime')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    options = parser.parse_args()
    try:
        build(options.output)
    except (OSError, ValueError, metadata.PackageNotFoundError) as exc:
        parser.exit(1, f'Could not build the Windows service package: {exc}\n')
