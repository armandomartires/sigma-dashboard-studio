"""Foreground Linux service entry point; systemd owns supervision and privileges."""

import argparse
from contextlib import nullcontext
import os
from pathlib import Path
import signal
import socket
from threading import Event

from ax206_dashboard.service_data import ServicePaths, read_json


def notify(message):
    address = os.environ.get('NOTIFY_SOCKET')
    if address:
        if address.startswith('@'):
            address = '\0' + address[1:]
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
            channel.connect(address)
            channel.sendall(message.encode())


def telemetry_agent(state):
    from ax206_dashboard.compatibility import local_agent_id
    from ax206_dashboard.local_agent import LocalAgent
    from ax206_dashboard.sensors import LiveSystemSampler
    return LocalAgent(local_agent_id(state), sampler=LiveSystemSampler())


def run(config, stopped):
    from ax206_dashboard.agent_manage import connect
    from ax206_dashboard.service_runtime import run_service

    paths = ServicePaths.load(config)
    raw = read_json(config)
    role = raw.get('role')
    if role not in ('engine', 'agent', 'combined'):
        raise ValueError('Linux role must be engine, agent or combined.')
    if role == 'agent':
        if type(raw.get('agent_output', False)) is not bool:
            raise ValueError('agent_output must be a boolean.')
        # An unpaired agent fails visibly rather than advertising false readiness.
        if not (paths.state / 'pairing/credential.json').is_file():
            raise ValueError('Pair this installation before starting the agent role.')
        notify('READY=1\nSTATUS=Connecting paired agent')
        connect(paths.state, telemetry=True, output=raw.get('agent_output', False), stopped=stopped)
    else:
        options = {} if role == 'combined' else {'agent_factory': telemetry_agent, 'ownership': nullcontext}
        run_service(config, stopped, lambda: notify('READY=1\nSTATUS=Engine ready'),
                    identity=f'uid={os.getuid()}', enable_browser=True, **options)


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
