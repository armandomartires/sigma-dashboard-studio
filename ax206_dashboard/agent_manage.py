"""Pair an installation and keep an authenticated agent connection alive."""

import argparse
from contextlib import nullcontext
from http.client import HTTPException
from pathlib import Path
from secrets import token_urlsafe
import socket
import ssl
import subprocess
import sys
from threading import Event

from ax206_dashboard.agent_transport import AgentClient
from ax206_dashboard.compatibility import _write_new_json, local_agent_id
from ax206_dashboard.pairing import private_directory
from ax206_dashboard.state_json import read_json
from ax206_dashboard.protocol_error import StudioError


def pair(installation, invitation_file):
    installation = Path(installation).absolute()
    directory = private_directory(installation / 'pairing')
    path = directory / 'credential.json'
    if path.exists():
        raise ValueError('Credentials already exist; use connect or explicitly remove them before re-pairing.')
    invitation = read_json(Path(invitation_file))
    if not isinstance(invitation, dict):
        raise ValueError('Invalid invitation file.')
    agent_id = local_agent_id(installation)
    client = AgentClient(invitation['endpoint'], invitation['ca_pem'], invitation['engine_id'])
    credential = {'version': 1, 'agent_id': agent_id, 'engine_id': invitation['engine_id'],
                  'endpoint': invitation['endpoint'], 'ca_pem': invitation['ca_pem'],
                  'credential': token_urlsafe(32)}
    # Save before enrollment: response loss must not lose an accepted credential.
    _write_new_json(path, credential)
    result = client.call('enroll', {'agent_id': agent_id, 'hostname': socket.gethostname(),
                                  'versions': [1], 'credential': credential['credential'],
                                  'invitation': invitation['invitation']})
    return result


def connect(installation, *, once=False, telemetry=False, output=False, stopped=None):
    from ax206_dashboard.windows_output import windows_output

    with windows_output() if output else nullcontext():
        return _connect(installation, once=once, telemetry=telemetry, output=output, stopped=stopped)


def connect_screen_output(installation, factory, stopped):
    """Connect an interactive screen adapter without taking the USB lock."""
    return _connect(installation, output=True, output_factory=factory, stopped=stopped)


def _connect(installation, *, once=False, telemetry=False, output=False, output_factory=None, stopped=None):
    stopped = stopped if stopped is not None else Event()
    installation = Path(installation).absolute()
    directory = private_directory(installation / 'pairing')
    record = read_json(directory / 'credential.json')
    if (not isinstance(record, dict) or type(record.get('version')) is not int or record['version'] != 1 or
            record.get('agent_id') != local_agent_id(installation)):
        raise ValueError('Credentials do not belong to this installation.')
    client = AgentClient(record['endpoint'], record['ca_pem'], record['engine_id'])
    body = {'agent_id': record['agent_id'], 'credential': record['credential'], 'versions': [1]}
    screen_output = output_factory is not None
    publisher = None
    if telemetry:
        from ax206_dashboard.agent_sampler import AgentSampler

        publisher = AgentSampler(record['agent_id'])
        body['features'] = ['telemetry']
    if output:
        body.setdefault('features', []).append('output')
        if output_factory is None:
            from ax206_dashboard.local_agent import LocalAgent

            output_factory = lambda _agent_id: LocalAgent.for_installation(installation)
    while not stopped.is_set():
        delivery = None
        try:
            result = client.call('connect', body)
            if output:
                from ax206_dashboard.agent_output import AgentOutput

                delivery = AgentOutput(client, result['session'], output_factory(record['agent_id']))
            print(f"Connected agent {record['agent_id']} (protocol {result['version']}).", flush=True)
            if publisher is not None:
                client.call('samples', publisher.sample(), result['session'])
            if once:
                return result
            while not stopped.wait(1 if publisher is not None or delivery is not None else 20):
                if delivery is not None:
                    delivery.refresh()
                if publisher is None:
                    client.call('heartbeat', {'agent_id': record['agent_id']}, result['session'])
                else:
                    client.call('samples', publisher.sample(), result['session'])
        except (OSError, HTTPException) as error:
            if once:
                raise
            if isinstance(error, ssl.SSLError) and not isinstance(error, (ssl.SSLEOFError, ssl.SSLZeroReturnError)):
                raise  # Trust failures require explicit operator repair.
            stopped.wait(5)
        except StudioError as exc:
            if once or exc.code != 'session_expired' and exc.status < 500:
                raise
            if exc.status >= 500:
                stopped.wait(5)
        finally:
            if delivery is not None:
                delivery.close()
                if screen_output and stopped.is_set():
                    try:
                        client.call('outputs', {'agent_id': record['agent_id'], 'outputs': []}, result['session'])
                    except (OSError, HTTPException, StudioError):
                        pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('pair', 'connect'))
    parser.add_argument('--installation', type=Path, required=True)
    parser.add_argument('--invitation', type=Path)
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--telemetry', action='store_true', help='publish basic native CPU, memory, host and uptime')
    parser.add_argument('--output', action='store_true', help='own local AX206 panels and receive engine frames')
    args = parser.parse_args(argv)
    try:
        if args.action == 'pair':
            if args.invitation is None:
                parser.error('pair requires --invitation')
            result = pair(args.installation, args.invitation)
            print(f"Paired agent {result['agent_id']}.")
        else:
            connect(args.installation, once=args.once, telemetry=args.telemetry, output=args.output)
    except KeyboardInterrupt:
        return 0
    except (OSError, HTTPException, ValueError, KeyError, StudioError, subprocess.SubprocessError) as exc:
        print(f'Agent connection failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
