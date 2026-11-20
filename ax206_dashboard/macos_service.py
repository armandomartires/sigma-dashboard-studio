"""Foreground launchd host. Native macOS qualification remains a separate gate."""

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import signal
import sys
from threading import Event

from ax206_dashboard.macos_output import macos_output
from ax206_dashboard.macos_paths import HOST_LOCK
from ax206_dashboard.service_data import ServicePaths, read_json, write_json
from ax206_dashboard.service_host import run_host


def run(config, stopped):
    paths = ServicePaths.load(config)
    role = read_json(config).get('role')
    report = {'version': 1, 'platform': 'darwin', 'role': role, 'pid': os.getpid(),
              'uid': os.getuid(), 'started_utc': datetime.now(timezone.utc).isoformat()}
    status = paths.state / 'host-status.json'
    with macos_output(HOST_LOCK):
        write_json(status, {**report, 'phase': 'starting'})

        def ready():
            write_json(status, {**report, 'phase': 'connecting' if role == 'agent' else 'running'})

        try:
            run_host(config, stopped, ready, identity={key: report[key] for key in ('platform', 'pid', 'uid')})
        except BaseException:
            write_json(status, {**report, 'phase': 'failed'})
            raise
        else:
            write_json(status, {**report, 'phase': 'stopped'})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args(argv)
    if sys.platform != 'darwin':
        parser.error('This entry point requires macOS.')
    stopped = Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stopped.set())
    run(args.config, stopped)


if __name__ == '__main__':
    main()
