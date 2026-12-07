"""Headless service runtime. SCM control and installation live outside this module."""

from contextlib import ExitStack
from datetime import datetime, timezone
from errno import EADDRINUSE, EADDRNOTAVAIL, ENETDOWN
from functools import partial
import logging
import os
import subprocess
import time
from tempfile import TemporaryDirectory
from pathlib import Path
from types import SimpleNamespace

from ax206_dashboard.assignments import Assignments
from ax206_dashboard.display_power import DisplayPower
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.log import apply_level, configure_logging, shutdown_logging
from ax206_dashboard.present import present_frame
from ax206_dashboard.screen_overlay import DRIVER as OVERLAY_DRIVER
from ax206_dashboard.sensors import SensorFeed
from ax206_dashboard.service_data import ServicePaths, load_service_data, read_json, write_json
from ax206_dashboard.session import SessionStore
from ax206_dashboard.studio_sources import StudioSources, active_fields
from ax206_dashboard.studio_desktop import StudioDesktop
from ax206_dashboard.studio_settings import LOG_NAME, StudioSettings
from ax206_dashboard.weather import WeatherFeed
from ax206_dashboard.windows_output import windows_output


log = logging.getLogger('ax206_dashboard.service')
PAIRING_RETRY_SECONDS = 5
# Winsock can report WSAEACCES when another socket holds the configured port exclusively.
PAIRING_RETRY_ERRORS = {EADDRINUSE, EADDRNOTAVAIL, ENETDOWN, 10013, 10048, 10049, 10050}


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
                ownership=windows_output, enable_browser=False, display_power=None):
    paths = ServicePaths.load(config)
    with ownership(), ExitStack() as resources:
        settings = StudioSettings(paths.state, paths.library, paths.logs, restore=paths.restore) if enable_browser else None
        preferences = settings.values if settings else {}
        library = settings.active_library if settings is not None else paths.library
        level = settings.effective_level(preferences) if settings else 'INFO'
        configure_logging(level, paths.logs, preferences.get('max_file_mb', 10) * 1_000_000,
                          preferences.get('keep_days', 14), filename=LOG_NAME)
        resources.callback(shutdown_logging)
        panels, plugins = load_service_data(paths.state, library)
        session = SessionStore(paths.library).load()
        _verify_replace(paths.library / 'layouts')
        agent = agent_factory(paths.state)
        resources.callback(agent.close)
        configure_displays = getattr(agent, 'set_display_preferences', None)
        if configure_displays is not None and settings is not None:
            configure_displays(changed_frames_only=preferences['changed_frames_only'],
                               log_usb_traffic=preferences['log_usb_traffic'])
        if os.name == 'nt' and hasattr(agent, 'set_service_hardware_feed'):
            from ax206_dashboard.service_hardware import read_sample, sample_path

            agent.set_service_hardware_feed(partial(read_sample, sample_path(config)))
        paired_server = authority = start_pairing = None
        pairing_report = next_pairing_attempt = None
        pairing_retries = 0

        def open_pairing():
            nonlocal paired_server, pairing_report, next_pairing_attempt, pairing_retries
            next_pairing_attempt = None
            try:
                paired_server = start_pairing()
            except OSError as error:
                if error.errno in PAIRING_RETRY_ERRORS or getattr(error, 'winerror', None) in PAIRING_RETRY_ERRORS:
                    pairing_report = {'state': 'retrying'}
                    next_pairing_attempt = time.monotonic() + PAIRING_RETRY_SECONDS
                    pairing_retries += 1
                    if pairing_retries == 1:
                        log.warning('The encrypted agent listener is waiting for its configured address: %s', error)
                    return
                pairing_report = {'state': 'unavailable'}
                log.exception('The encrypted agent listener could not start.')
            except ValueError:
                pairing_report = {'state': 'unavailable'}
                log.exception('The encrypted agent listener could not start.')
            else:
                pairing_report = {'state': 'listening', 'port': paired_server.server_port}
                if pairing_retries:
                    pairing_report['retry_count'] = pairing_retries
                    log.info('The encrypted agent listener recovered after %s attempts.', pairing_retries)

        try:
            from ax206_dashboard.agent_transport import prepare_service_listener

            authority, start_pairing = prepare_service_listener(paths.state, agent.agent_id, read_json(config).get('pairing'))
        except (OSError, ValueError, subprocess.SubprocessError):
            pairing_report = {'state': 'unavailable'}
            log.exception('The encrypted agent listener could not start.')
        if authority is not None:
            from ax206_dashboard.agent_router import AgentRouter

            def close_pairing():
                (paired_server if paired_server is not None else authority).close()

            resources.callback(close_pairing)
            agent = AgentRouter(agent, authority)
            panels.update({panel['name']: panel for panel in authority.outputs.panels().values()})
            open_pairing()
        fields = active_fields(plugins)
        weather = WeatherFeed()
        try:
            sampler = SensorFeed(weather=weather, sampler=agent, initial_fields=fields)
        except Exception:
            weather.close()
            raise
        resources.callback(sampler.close)
        if authority is not None:
            sampler.remote_sources = authority.remote_sources
            sampler.remote_agents = authority.inventory
            sampler.remote_diagnostics = authority.source_diagnostics
        browser_sources = StudioSources(plugins, sampler) if settings is not None else None
        if browser_sources is not None:
            browser_sources.set_network_preferences(preferences['allow_remote_sources'], preferences['proxy_mode'])
        else:
            weather.configure({**plugins.weather, 'enabled': plugins.view('weather').enabled and plugins.weather['enabled']})
        assignments = Assignments(sampler, agent.agent_id)
        if settings is not None:
            assignments.display_power = display_power or DisplayPower()
            assignments.default_backlight = preferences['default_backlight']
        restore = preferences.get('restore_dashboards', paths.restore)
        assignments.attach(paths.library, restore=restore, panels=panels)
        for name, panel in panels.copy().items():
            if panel['key'] in assignments.removed_displays:
                del panels[name]
        assignments.connect(agent)
        resources.callback(assignments.disconnect)
        if set(paths.verify_keys) - {panel['key'] for panel in panels.values()}:
            raise ValueError('The verification configuration references an unsaved panel.')
        api = None
        studio_server = None
        report_path = paths.state / 'service-verification.json'
        report = {
            'started_utc': datetime.now(timezone.utc).isoformat(), 'phase': 'running', 'identity': identity,
            'agent_id': agent.agent_id, 'read_write_check': True, 'restore_assignments': restore,
            'draft_widgets': len(session['widgets']) if session else 0, 'saved_panels': len(panels),
            'active_designers': sorted(assignments.state['targets']), 'mosaic_active': assignments.state['mosaic'] is not None,
            'privileged_sensor_reader': 'optional protected sensor feed' if os.name == 'nt' else 'unavailable', 'usb': {},
        }
        if pairing_report is not None:
            report['pairing'] = pairing_report
        if enable_browser:
            from ax206_dashboard.studio_api import StudioAPI
            from ax206_dashboard.studio_http import StudioServer, browser_access

            discovery = paths.state.parent / 'discovery'
            if os.name == 'nt' and discovery.is_dir():
                try:
                    settings.desktop = StudioDesktop(discovery / 'general.json', preferences)
                except OSError:
                    log.exception('The Windows tray preferences could not be published.')

            def apply_preferences(previous, current):
                if settings.effective_level(previous) != settings.effective_level(current):
                    apply_level(settings.effective_level(current))
                if any(previous[key] != current[key] for key in ('allow_remote_sources', 'proxy_mode')):
                    browser_sources.set_network_preferences(current['allow_remote_sources'], current['proxy_mode'])
                if configure_displays is not None:
                    configure_displays(changed_frames_only=current['changed_frames_only'],
                                       log_usb_traffic=current['log_usb_traffic'])
                if settings.desktop is not None and any(previous[key] != current[key]
                                                        for key in ('start_minimized', 'keep_in_tray')):
                    try:
                        settings.desktop.update_preferences(current)
                    except OSError:
                        log.exception('The Windows tray preferences could not be published.')

            settings.on_change = apply_preferences

            try:
                api = StudioAPI(assignments, agent, panels, library, sampler, fields,
                                plugins=browser_sources, state=paths.state,
                                remote_outputs=authority.outputs if authority else None)
                code = browser_access(paths.state, create=True)
                try:
                    server = StudioServer(api, code, paths.browser_port,
                                          pairing=paired_server.authority if paired_server else None, settings=settings)
                except OSError as exc:
                    if exc.errno != EADDRINUSE and getattr(exc, 'winerror', None) not in (10013, 10048):
                        raise
                    server = StudioServer(api, code, 0,
                                          pairing=paired_server.authority if paired_server else None, settings=settings)
                    log.warning('Studio port %s is in use. Using loopback port %s.', paths.browser_port, server.server_port)
            except (OSError, ValueError):
                api = None
                report['browser'] = {'state': 'unavailable'}
                log.exception('The Studio browser endpoint could not start.')
            else:
                studio_server = server
                resources.callback(server.close)
                report['browser'] = {'state': 'listening', 'port': server.server_port, 'url': server.origin + '/'}
                if discovery.is_dir():
                    try:
                        write_json(discovery / 'browser.json', {'version': 1, 'pid': os.getpid(),
                                                               'port': server.server_port})
                    except OSError:
                        log.exception('Studio could not publish its browser address.')
        write_json(report_path, report)
        log.info('Service initialized with %s saved displays.', len(panels))
        ready()
        if paths.verify_keys:
            report['usb'] = _probe(agent, panels, paths.verify_keys, stopped)
            write_json(report_path, report)

        next_scan = 0
        resume_until = 0
        connected_keys = set()
        previous_status = {}
        try:
            while not stopped.is_set():
                if next_pairing_attempt is not None and time.monotonic() >= next_pairing_attempt:
                    old_pairing_report = pairing_report
                    open_pairing()
                    if paired_server is not None and studio_server is not None:
                        studio_server.pairing = authority
                    if pairing_report != old_pairing_report:
                        report['pairing'] = pairing_report
                        try:
                            write_json(report_path, report)
                        except OSError:
                            log.exception('The service could not publish the updated listener status.')
                if authority is not None:
                    removed = assignments.removed_displays
                    panels.update({panel['name']: panel for panel in authority.outputs.panels().values()
                                   if panel['key'] not in removed})
                attached = None
                frame_rate_cap = 1
                if assignments.display_power is not None:
                    power = assignments.display_power
                    previous = power.state
                    current = settings.values
                    frame_rate_cap = current['frame_rate_cap']
                    if assignments.default_backlight != current['default_backlight']:
                        assignments.default_backlight = current['default_backlight']
                        assignments.live.refresh_now()
                    local_targets = {target['panel']['key'] for target in assignments.state['targets'].values()}
                    saved_mosaic = assignments.state['mosaic']
                    if saved_mosaic is not None:
                        local_targets.update(panel['key'] for name, panel in saved_mosaic['panels'].items()
                                             if name not in saved_mosaic['excluded']
                                             and name in saved_mosaic['arrangement']['slots'])
                    active = {key for key in local_targets & connected_keys
                              if assignments.local_display_power(agent.display_ref(key)) is not None}
                    if power.update(current, active):
                        assignments.live.refresh_now()
                        if previous.generation != power.state.generation and power.state.mode in ('normal', 'idle', 'night'):
                            next_scan = 0
                            resume_until = time.monotonic() + 12
                if time.monotonic() >= next_scan:
                    next_scan = time.monotonic() + 5
                    try:
                        discovered = agent.discover_displays()
                        if api is not None:
                            api.update_inventory(discovered)
                        attached = {item.sighting.key for item in discovered}
                        connected_keys = attached
                        if settings is None or settings.values['reconnect_displays'] or time.monotonic() < resume_until:
                            assignments.retry_attached(attached)
                        else:
                            assignments.retry_attached({key for key in attached
                                                        if agent.display_ref(key).driver == OVERLAY_DRIVER})
                        _report_change(previous_status, 'discovery', sorted(attached))
                    except Exception as exc:
                        _report_change(previous_status, 'discovery', str(exc))
                        attached = set()
                        connected_keys = set()
                        if api is not None:
                            api.update_inventory(())
                if api is not None:
                    api.drain()
                    api.plugins.discover()
                frames, mosaic = assignments.tick(api.fields if api is not None else fields, frame_rate_cap=frame_rate_cap)
                if api is not None:
                    api.publish(frames=frames, mosaic=mosaic)
                for name, error, *_ in frames:
                    _report_change(previous_status, name, error)
                if mosaic is not None:
                    for name, error in mosaic['results'].items():
                        _report_change(previous_status, name, error)
                stopped.wait(min(.05, 0.5 / frame_rate_cap))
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
