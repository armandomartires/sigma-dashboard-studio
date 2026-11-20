"""Foreground Linux service entry point; systemd owns supervision and privileges."""

import argparse
import os
from pathlib import Path
import signal
import socket
from threading import Event

from ax206_dashboard.service_host import run_host, telemetry_agent


def notify(message):
    address = os.environ.get('NOTIFY_SOCKET')
    if address:
        if address.startswith('@'):
            address = '\0' + address[1:]
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
            channel.connect(address)
            channel.sendall(message.encode())


def run(config, stopped):
    run_host(config, stopped, lambda: notify('READY=1\nSTATUS=Service initialized'), identity=f'uid={os.getuid()}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args(argv)
    if os.name != 'posix' or not Path('/proc/sys/kernel/ostype').read_text().startswith('Linux'):
        parser.error('This entry point requires Linux.')
    stopped = Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stopped.set())
    try:
        run(args.config, stopped)
    finally:
        notify('STOPPING=1')


if __name__ == '__main__':
    main()
