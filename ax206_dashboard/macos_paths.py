"""Fixed system launchd installation paths, independent of desktop login."""

from pathlib import Path


LABEL = 'com.sigmarecon.ax206-dashboard'
ACCOUNT = '_ax206dashboard'
ROOT = Path('/Library/Application Support/SigmaRecon/AX206 Dashboard')
RUNTIME = ROOT / 'runtime'
DATA = ROOT / 'data'
PLIST = Path('/Library/LaunchDaemons') / (LABEL + '.plist')
OUTPUT_LOCK = ROOT / 'output.lock'
HOST_LOCK = ROOT / 'host.lock'
