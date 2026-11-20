"""Headless service runtime. SCM control and installation live outside this module."""

from contextlib import ExitStack
from datetime import datetime, timezone
from errno import EADDRINUSE
import logging
import os
import subprocess
import time
from tempfile import TemporaryDirectory
from pathlib import Path
from types import SimpleNamespace

from ax206_dashboard.assignments import Assignments
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.log import configure_logging, shutdown_logging
from ax206_dashboard.present import present_frame
from ax206_dashboard.sensors import SensorFeed
from ax206_dashboard.service_data import ServicePaths, load_service_data, read_json, write_json
from ax206_dashboard.session import SessionStore
from ax206_dashboard.studio_sources import StudioSources, active_fields
from ax206_dashboard.weather import WeatherFeed
from ax206_dashboard.windows_output import windows_output


log = logging.getLogger('ax206_dashboard.service')


def _verify_replace(layouts):
    layouts.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='service-check-', dir=layouts) as temporary:
        path = Path(temporary) / 'check.json'
        write_json(path, {'step': 1})
        write_json(path, {'step': 2})
        if read_json(path) != {'step': 2}:
            raise OSError('The service could not verify an atomic layout replace.')


def _probe(agent, panels, keys, stopped):
    palette = {panel['key']: panel for panel in panels.values()}
    attempts = {}
    try:
        discovered = {item.sighting.key for item in agent.discover_displays()}
    except Exception as exc:
        return {key: {'written': False, 'released': False, 'error': str(exc)} for key in keys}
    for key in keys:
        if stopped.is_set():
            break
        result = attempts[key] = {'discovered': key in discovered, 'written': False, 'released': False}
        ref = agent.display_ref(key)
        try:
            if key not in discovered:
                raise OSError('Saved panel is absent or the driver cannot enumerate it.')
            pixels = present_frame(SimpleNamespace(**palette[key]), text=True)
            agent.show(ref, pixels, cancelled=stopped.is_set)
            result['written'] = not stopped.is_set()
        except Exception as exc:
            result['error'] = str(exc)
        finally:
            try:
                agent.release(ref)
                result['released'] = True
            except Exception as exc:
                result['release_error'] = str(exc)
        log.log(logging.INFO if result['written'] and result['released'] else logging.WARNING,
                'AX206 verification %s: %s', key, result)
    return attempts


def run_service(config, stopped, ready, *, identity, agent_factory=LocalAgent.for_installation,
                ownership=windows_output, enable_browser=False):
    paths = ServicePaths.load(config)
    with ownership(), ExitStack() as resources:
        configure_logging('INFO', paths.logs, 10_000_000, 14, filename='ax206-engine.log')
        resources.callback(shutdown_logging)
        panels, plugins = load_service_data(paths.state, paths.library)
        session = SessionStore(paths.library).load()
        _verify_replace(paths.library / 'layouts')
        agent = agent_factory(paths.state)
        resources.callback(agent.close)
        paired_server = None
        pairing_report = None
        try:
            from ax206_dashboard.agent_transport import service_listener

            paired_server = service_listener(paths.state, agent.agent_id, read_json(config).get('pairing'))
        except (OSError, ValueError, subprocess.SubprocessError):
            pairing_report = {'state': 'unavailable'}
            log.exception('The encrypted agent listener could not start.')
        if paired_server is not None:
            from ax206_dashboard.agent_router import AgentRouter

            resources.callback(paired_server.close)
            pairing_report = {'state': 'listening', 'port': paired_server.server_port}
            agent = AgentRouter(agent, paired_server.authority)
            panels.update({panel['name']: panel for panel in paired_server.authority.outputs.panels().values()})
        fields = active_fields(plugins)
        weather = WeatherFeed()
        try:
            sampler = SensorFeed(weather=weather, sampler=agent, initial_fields=fields)
        except Exception:
            weather.close()
            raise
        resources.callback(sampler.close)
        if paired_server is not None:
            sampler.remote_sources = paired_server.authority.remote_sources
            sampler.remote_agents = paired_server.authority.inventory
        weather.configure({**plugins.weather, 'enabled': plugins.view('weather').enabled and plugins.weather['enabled']})
        assignments = Assignments(sampler, agent.agent_id)
        assignments.attach(paths.library, restore=paths.restore, panels=panels)
        assignments.connect(agent)
        resources.callback(assignments.disconnect)
        if set(paths.verify_keys) - {panel['key'] for panel in panels.values()}:
            raise ValueError('The verification configuration references an unsaved panel.')
        api = None
        report_path = paths.state / 'service-verification.json'
        report = {
            'started_utc': datetime.now(timezone.utc).isoformat(), 'phase': 'running', 'identity': identity,
            'agent_id': agent.agent_id, 'read_write_check': True, 'restore_assignments': paths.restore,
            'draft_widgets': len(session['widgets']) if session else 0, 'saved_panels': len(panels),
            'active_designers': sorted(assignments.state['targets']), 'mosaic_active': assignments.state['mosaic'] is not None,
            'privileged_sensor_reader': 'unavailable in service mode', 'usb': {},
        }
        if pairing_report is not None:
            report['pairing'] = pairing_report
        if enable_browser:
            from ax206_dashboard.studio_api import StudioAPI
            from ax206_dashboard.studio_http import StudioServer, browser_access

            try:
                api = StudioAPI(assignments, agent, panels, paths.library, sampler, fields,
                                plugins=StudioSources(plugins, sampler), state=paths.state)
                code = browser_access(paths.state, create=True)
                try:
                    server = StudioServer(api, code, paths.browser_port,
                                          pairing=paired_server.authority if paired_server else None)
                except OSError as exc:
                    if exc.errno != EADDRINUSE and getattr(exc, 'winerror', None) not in (10013, 10048):
                        raise
                    server = StudioServer(api, code, 0,
                                          pairing=paired_server.authority if paired_server else None)
                    log.warning('Studio port %s is in use. Using loopback port %s.', paths.browser_port, server.server_port)
            except (OSError, ValueError):
                api = None
                report['browser'] = {'state': 'unavailable'}
                log.exception('The Studio browser endpoint could not start.')
            else:
                resources.callback(server.close)
                report['browser'] = {'state': 'listening', 'port': server.server_port, 'url': server.origin + '/'}
                discovery = paths.state.parent / 'discovery'
                if discovery.is_dir():
                    try:
                        write_json(discovery / 'browser.json', {'version': 1, 'pid': os.getpid(),
                                                               'port': server.server_port})
                    except OSError:
                        log.exception('Studio could not publish its browser address.')
        write_json(report_path, report)
        log.info('Service initialized with %s saved displays. Privileged sensor reader unavailable in service mode.', len(panels))
        ready()
        if paths.verify_keys:
            report['usb'] = _probe(agent, panels, paths.verify_keys, stopped)
            write_json(report_path, report)

        next_scan = 0
        previous_status = {}
        try:
            while not stopped.is_set():
                if paired_server is not None:
                    panels.update({panel['name']: panel for panel in paired_server.authority.outputs.panels().values()})
                attached = None
                if time.monotonic() >= next_scan:
                    next_scan = time.monotonic() + 5
                    try:
                        attached = {item.sighting.key for item in agent.discover_displays()}
                        assignments.retry_attached(attached)
                        _report_change(previous_status, 'discovery', sorted(attached))
                    except Exception as exc:
                        _report_change(previous_status, 'discovery', str(exc))
                        attached = set()
                if api is not None:
                    api.drain()
                    api.plugins.discover()
                frames, mosaic = assignments.tick(api.fields if api is not None else fields)
                if api is not None:
                    api.publish(attached=attached, frames=frames, mosaic=mosaic)
                for name, error, *_ in frames:
                    _report_change(previous_status, name, error)
                if mosaic is not None:
                    for name, error in mosaic['results'].items():
                        _report_change(previous_status, name, error)
                stopped.wait(.05)
        finally:
            if stopped.is_set():
                assignments.disconnect()
                agent.close()
                if paired_server is not None:
                    report['pairing_traffic'] = paired_server.traffic_snapshot()
                write_json(report_path, {**report, 'phase': 'stopped'})
                log.info('Service stopped and released output.')


def _report_change(previous_status, name, error):
    if name not in previous_status or previous_status[name] != error:
        log.log(logging.WARNING if isinstance(error, str) else logging.INFO, '%s: %s', name,
                error if error is not None else 'frame delivered')
        previous_status[name] = error
