"""Absolute-path launcher for logon, independent of Windows' initial cwd."""

import argparse
import os
from pathlib import Path
import sys


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--workdir', type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    os.chdir(args.workdir)
    from ax206_dashboard.__main__ import main as run
    return run(['ui'])


if __name__ == '__main__':
    raise SystemExit(main())
