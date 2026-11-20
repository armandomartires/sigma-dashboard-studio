"""Manage the bundled system launchd host (root, macOS and Python 3.11+)."""

from pathlib import Path
import sys

bundle = Path(__file__).resolve().parent
sys.path.insert(0, str(bundle if (bundle / 'ax206_dashboard').is_dir() else bundle.parent))

from ax206_dashboard.macos_installation import main


if __name__ == '__main__':
    main([*sys.argv[1:], '--bundle', str(bundle)])
