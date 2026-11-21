"""Run local package transactions with system Python from a separate source bundle."""

from pathlib import Path
import sys

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root if (root / 'ax206_dashboard').is_dir() else root.parent))
from ax206_dashboard.service_update_cli import main

if __name__ == '__main__':
    main()
