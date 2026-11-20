"""Shared foreground service roles; platform supervisors own process lifecycle."""

from contextlib import nullcontext

from ax206_dashboard.service_data import ServicePaths, read_json


def telemetry_agent(state):
    from ax206_dashboard.compatibility import local_agent_id
    from ax206_dashboard.local_agent import LocalAgent
    from ax206_dashboard.sensors import LiveSystemSampler
    return LocalAgent(local_agent_id(state), sampler=LiveSystemSampler())


def run_host(config, stopped, ready, *, identity):
    from ax206_dashboard.agent_manage import connect
    from ax206_dashboard.service_runtime import run_service

    paths = ServicePaths.load(config)
    raw = read_json(config)
    role = raw.get('role')
    if role not in ('engine', 'agent', 'combined'):
        raise ValueError('Service role must be engine, agent or combined.')
    if type(raw.get('agent_output', False)) is not bool:
        raise ValueError('agent_output must be a boolean.')
    if role == 'agent':
        if not (paths.state / 'pairing/credential.json').is_file():
            raise ValueError('Pair this installation before starting the agent role.')
        ready()
        connect(paths.state, telemetry=True, output=raw.get('agent_output', False), stopped=stopped)
    else:
        options = {} if role == 'combined' else {'agent_factory': telemetry_agent, 'ownership': nullcontext}
        run_service(config, stopped, ready, identity=identity, enable_browser=True, **options)
