"""Candidate provenance and file integrity; checksums are not a signature."""

import argparse
from importlib import metadata
from pathlib import Path
import platform
import subprocess
import sys
import tomllib

from ax206_dashboard.integrity import inventory, verify
from ax206_dashboard.runtime_requirements import REQUIREMENTS
from ax206_dashboard.state_json import read_json, write_json


MANIFEST = 'release.json'
CONTRACTS = {'agent_protocol': 1, 'service_config': 1, 'assignments': 1,
             'session': 1, 'canvas': 1, 'saved_widget': 1, 'agent_library_export': 2}


def record(output, source, kind):
    source, output = Path(source), Path(output)
    commit = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    dirty = bool(subprocess.check_output(['git', '-C', str(source), 'status', '--porcelain'], text=True).strip())
    version = tomllib.loads((source / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    write_json(output / MANIFEST, {
        'format': 'ax206-release-candidate', 'version': 1, 'application_version': version,
        'source_commit': commit, 'source_dirty': dirty, 'kind': kind,
        'build_host': {'system': platform.system(), 'machine': platform.machine(), 'python': sys.version.split()[0]},
        'contracts': CONTRACTS, 'runtime_requirements': list(REQUIREMENTS),
        'files': inventory(output),
    })


def check(output):
    raw = read_json(Path(output) / MANIFEST)
    if (not isinstance(raw, dict) or raw.get('format') != 'ax206-release-candidate'
            or type(raw.get('version')) is not int or raw['version'] != 1):
        raise ValueError('Unsupported release inventory.')
    verify(output, raw.get('files'), exclude=(MANIFEST,))
    return raw


def check_dependencies():
    for requirement in REQUIREMENTS:
        name, expected = requirement.split('==')
        if metadata.version(name) != expected:
            raise ValueError(f'Build environment requires {requirement}.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=Path)
    args = parser.parse_args()
    try:
        raw = check(args.package)
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Package verification failed: {exc}\n')
    print(f"Verified {raw['kind']} candidate inventory; native qualification is separate.")
