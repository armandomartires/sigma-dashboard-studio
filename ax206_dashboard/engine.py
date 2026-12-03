"""Headless dashboard engine. Private JSON-lines IPC over inherited pipes."""

from __future__ import annotations

import base64
from contextlib import ExitStack
from dataclasses import asdict
import json
from pathlib import Path
import queue
import sys
import threading
from types import SimpleNamespace

from ax206_dashboard.assignments import Assignments
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.sensors import SensorFeed
from ax206_dashboard.weather import WeatherFeed


def _sweep_message(sweep, include_weather=False):
    result = asdict(sweep)
    if not include_weather:
        result.pop('weather', None)
    return result


def serve(input_stream, output_stream, *, fake=False, agent=None, agent_factory=None):
    import logging
    logger = logging.getLogger('ax206_dashboard')
    previous_level = logger.level
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter('%(asctime)s %(name)s %(levelname)s %(message)s'))
    from ax206_dashboard.present import present_frame

    fields = ()
    installation = Path.cwd()
    if agent_factory is None:
        if fake:
            seed = agent if agent is not None else LocalAgent.fake('fake-local-agent')
            agent = seed
            agent_factory = lambda: LocalAgent.fake(seed.agent_id)
        else:
            agent_factory = lambda: LocalAgent.for_installation(installation)
    if agent is None:
        agent = agent_factory()
    agent_id = agent.agent_id
    weather = WeatherFeed()
    sampler = SensorFeed(hardware=not fake, weather=weather, sampler=agent)
    assignments = Assignments(sampler, agent_id)
    assignments.connect(agent)
    subscribed = False
    weather_configured = False
    last_sequence = -1

    def connected_agent():
        if agent is None:
            raise RuntimeError('Local agent is disconnected.')
        return agent

    def disconnect():
        nonlocal agent
        if agent is not None:
            assignments.disconnect()
            previous, agent = agent, None
            sampler.replace_sampler(LocalAgent(agent_id))
            previous.close()

    def connect():
        nonlocal agent
        if agent is None:
            candidate = agent_factory()
            if candidate.agent_id != agent_id:
                candidate.close()
                raise ValueError('Replacement agent must use the installation identity.')
            sampler.replace_sampler(candidate)
            agent = candidate
            assignments.connect(agent)

    def show(key, pixels):
        current = connected_agent()
        current.show(current.display_ref(key), pixels)

    commands = queue.Queue()

    def receive():
        try:
            for line in input_stream:
                commands.put(json.loads(line))
        finally:
            commands.put({'op': 'quit'})

    def emit(message):
        output_stream.write(json.dumps(message, ensure_ascii=True) + '\n')
        output_stream.flush()

    logger.setLevel(logging.WARNING)
    logger.addHandler(handler)
    try:
        threading.Thread(target=receive, daemon=True).start()
        while True:
            try:
                command = commands.get(timeout=.05)
            except queue.Empty:
                command = None
            if command:
                op = command['op']
                if op == 'quit':
                    return
                try:
                    result = None
                    if op == 'ping':
                        result = 'ready'
                    elif op == 'agent_status':
                        result = (agent if agent is not None else LocalAgent(agent_id)).status()
                    elif op in ('agent_disconnect', 'agent_connect', 'restart_agent'):
                        if op != 'agent_connect':
                            disconnect()
                        if op != 'agent_disconnect':
                            connect()
                        result = assignments.view()
                    elif op == 'attach_assignments':
                        result = assignments.attach(command['folder'], restore=command['restore'], panels=command['panels'])
                    elif op == 'switch_assignment_library':
                        result = assignments.switch_library(command['folder'])
                    elif op == 'assignment_state':
                        result = assignments.view()
                    elif op == 'sync_assignment_panels':
                        result = assignments.reconcile(command['panels'])
                    elif op == 'subscribe':
                        subscribed = True
                    elif op == 'hardware_rows':
                        if agent is not None:
                            agent.inject_hardware(command['rows'])
                    elif op == 'fields':
                        fields = tuple(SimpleNamespace(field=SimpleNamespace(**item['field']), smoothing=item['smoothing'], sample_ms=item.get('sample_ms', 1000), include_ipv6=item.get('include_ipv6', False), plugin_id=item.get('plugin_id', '')) for item in command['fields'])
                        sampler.configure(fields)
                    elif op == 'weather':
                        weather_configured = True
                        weather.configure(dict(command['config'], enabled=False) if fake else command['config'])
                    elif op == 'start':
                        result = assignments.start(command['panel'], command['widgets'])
                    elif op == 'stop':
                        result = assignments.stop(command.get('name'))
                    elif op == 'mosaic':
                        result = assignments.start_mosaic(command['arrangement'], command['widgets'], command['panels'],
                                                          command.get('excluded', ()))
                    elif op == 'retry_mosaic':
                        result = assignments.retry_mosaic(command['name'], command['panel'])
                    elif op == 'scan':
                        result = []
                        for display in agent.discover_displays() if agent else ():
                            sighting = display.sighting
                            result.append({'key': sighting.key, 'serial': sighting.serial, 'location': sighting.location})
                    elif op == 'show':
                        show(command['key'], base64.b64decode(command['pixels']))
                    elif op == 'present':
                        panel = SimpleNamespace(**command['panel'])
                        show(panel.key, present_frame(panel, text=command['text']))
                    elif op == 'paint':
                        current = connected_agent()
                        current.paint(current.display_ref(command['key']), command['rgb'])
                    elif op == 'sample':
                        result = _sweep_message(sampler.read(hardware=command['hardware']), weather_configured)
                    else:
                        raise ValueError(f'Unknown engine command: {op}')
                    if 'id' in command:
                        emit({'id': command['id'], 'result': result})
                except Exception as exc:
                    emit({'id': command.get('id'), 'error': str(exc)})
            frames, mosaic = assignments.tick(fields)
            for name, error, readings, values in frames:
                emit({'event': 'frame', 'name': name, 'error': error,
                      'revision': assignments.state['targets'][name]['revision'], 'generation': assignments.generation,
                      'readings': {key: asdict(value) for key, value in readings.items()}, 'values': values})
            if mosaic is not None:
                emit({'event': 'mosaic', **mosaic})
            if subscribed and sampler.sequence != last_sequence:
                last_sequence = sampler.sequence
                emit({'event': 'telemetry', 'sweep': _sweep_message(sampler.read(), weather_configured)})
    finally:
        with ExitStack() as cleanup:
            cleanup.callback(logger.setLevel, previous_level)
            cleanup.callback(logger.removeHandler, handler)
            if agent is not None:
                cleanup.callback(agent.close)
            cleanup.callback(sampler.close)
            assignments.disconnect()


if __name__ == '__main__':
    if '--fake' in sys.argv:
        serve(sys.stdin, sys.stdout, fake=True)
    else:
        from ax206_dashboard.windows_output import windows_output

        with windows_output():
            serve(sys.stdin, sys.stdout)
