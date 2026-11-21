"""Build a source-only macOS launchd bundle; dependencies are built on the Mac."""

import argparse
from pathlib import Path
import plistlib
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ax206_dashboard.macos_installation import Installation, plist_document
from ax206_dashboard.release import record


def build(output):
    source = Path(__file__).resolve().parents[1]
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(source / 'ax206_dashboard', output / 'ax206_dashboard',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    shutil.copyfile(source / 'tools/install_macos_service.py', output / 'install.py')
    shutil.copyfile(source / 'tools/qualify_macos_service.py', output / 'qualify.py')
    for name in ('macos-service.md', 'paired-agents.md', 'release-verification.md', 'service-upgrade-verification.md'):
        shutil.copyfile(source / 'docs' / name, output / name)
    # Inspectable reference only; installation generates the concrete release path.
    layout = Installation()
    (output / 'launchd-reference.plist').write_bytes(plistlib.dumps(plist_document(
        layout, layout.runtime / 'releases/RELEASE/venv/bin/python'), sort_keys=False))
    record(output, source, 'macos-source')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    build(parser.parse_args().output)
