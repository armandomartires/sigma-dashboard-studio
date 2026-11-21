"""Build an allowlisted Linux source bundle; install dependencies on the target OS."""

import argparse
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ax206_dashboard.release import record


def build(output):
    source = Path(__file__).resolve().parents[1]
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(source / 'ax206_dashboard', output / 'ax206_dashboard',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    shutil.copytree(source / 'packaging/linux', output / 'systemd')
    shutil.copyfile(source / 'tools/install_linux_service.py', output / 'install.py')
    shutil.copyfile(source / 'tools/upgrade_linux_service.py', output / 'upgrade.py')
    for name in ('linux-service.md', 'paired-agents.md', 'release-verification.md', 'service-upgrade-verification.md', 'local-package-updates.md'):
        shutil.copyfile(source / 'docs' / name, output / name)
    record(output, source, 'linux-source')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    build(parser.parse_args().output)
