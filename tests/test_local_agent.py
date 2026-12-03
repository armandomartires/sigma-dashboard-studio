"""Local capability isolation at the agent and legacy engine boundaries."""

import base64
from dataclasses import asdict
from io import StringIO
import json
from pathlib import Path
import shutil
from threading import Event
from types import SimpleNamespace

import pytest

from ax206_dashboard.catalog import SavedDisplay
from ax206_dashboard.compatibility import DisplayRef, SourceRef, read_legacy_library
from ax206_dashboard.driver import DisplaySessions
from ax206_dashboard.engine import serve
from ax206_dashboard.fake import FakeDisplay
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.panels import PanelSighting
from ax206_dashboard.sensors import SystemSampler
from ax206_dashboard.session import SessionStore


LEFT = 'port:2:8.1'
RIGHT = 'port:2:8.4'


class Probe:
    cpu = 37

    def read(self, *, hardware):
        return {'cpu-load': {'number': self.cpu}}

    def agent_cpu(self):
        return None


@pytest.mark.parametrize('telemetry', [True, False], ids=['telemetry-only', 'output-only'])
def test_independent_agent_capabilities_through_engine(telemetry):
    frame_sent = Event()

    class Panel(FakeDisplay):
        def show_frame(self, pixels):
            super().show_frame(pixels)
            if len(pixels) == 480 * 320 * 2:
                frame_sent.set()

    panel = Panel(LEFT)
    sessions = None if telemetry else DisplaySessions(lambda key: panel)
    scan = None if telemetry else lambda: [PanelSighting(LEFT, '20201115', 'port 8.1', '1.00')]
    monitor_events = []
    monitor = SimpleNamespace(inject=monitor_events.append, close=lambda: monitor_events.append('close'))
    agent = LocalAgent('test-agent', sampler=SystemSampler(Probe()) if telemetry else None,
                       sessions=sessions, scan=scan, monitor=monitor if telemetry else None)
    commands = [
        {'op': 'agent_status'},
        {'op': 'scan'},
        {'op': 'fields', 'fields': []},
        {'op': 'hardware_rows', 'rows': [{'test': 1}]},
        {'op': 'sample', 'hardware': True},
        {'op': 'weather', 'config': {'enabled': True}},
        {'op': 'show', 'key': LEFT, 'pixels': base64.b64encode(b'frame').decode()},
        {'op': 'paint', 'key': LEFT, 'rgb': [1, 2, 3]},
    ]
    if not telemetry:
        commands.append({'op': 'start', 'panel': asdict(SavedDisplay('Left', LEFT, backlight=100)), 'widgets': []})
    def stream():
        for index, command in enumerate(commands):
            yield json.dumps(dict(command, id=index)) + '\n'
        if not telemetry:
            frame_sent.wait(5)
        yield '{"op":"quit"}\n'

    output = StringIO()
    serve(stream(), output, fake=True, agent=agent)
    replies = {item['id']: item for item in map(json.loads, output.getvalue().splitlines()) if 'id' in item}
    assert replies[0]['result'] == {'agent_id': 'test-agent', 'telemetry': telemetry, 'output': not telemetry}
    assert replies[5]['result'] is None
    if telemetry:
        assert replies[1]['result'] == []
        assert replies[4]['result']['readings']['cpu-load']['number'] == 37
        assert 'does not provide display output' in replies[6]['error']
        assert 'does not provide display output' in replies[7]['error']
        assert monitor_events == [[{'test': 1}], 'close']
    else:
        assert replies[1]['result'] == [{'key': LEFT, 'serial': '20201115', 'location': 'port 8.1'}]
        assert 'cpu-load' not in replies[4]['result']['readings']
        assert replies[6]['result'] is None and replies[7]['result'] is None
        assert replies[8]['result']['targets']['Left']['panel']['key'] == LEFT
        assert panel.events == ['open', ('frame', 5), ('fill', 1, 2, 3), ('frame', 480 * 320 * 2), 'close']


def test_migrated_refs_route_exact_panels_and_isolate_panel_and_sensor_failures(tmp_path, monkeypatch):
    fixtures = Path(__file__).with_name('fixtures') / 'legacy_studio'
    store = SessionStore(tmp_path / 'library')
    store.path.parent.mkdir(parents=True)
    shutil.copyfile(fixtures / 'last-session.json', store.path)
    shutil.copyfile(fixtures / 'displays-v1.json', tmp_path / 'displays.json')
    migrated = read_legacy_library(tmp_path, tmp_path / 'library')

    from ax206_dashboard import ax206

    attached = {LEFT, RIGHT}
    panels = {}

    class Panel(FakeDisplay):
        def show_frame(self, pixels):
            if self.label not in attached:
                raise OSError('USB disconnected')
            super().show_frame(pixels)

    def open_panel(*, key):
        return panels.setdefault(key, Panel(key))

    monkeypatch.setattr(ax206, 'AX206Display', open_panel)
    monkeypatch.setattr(ax206, 'list_attached_panels',
                        lambda: [PanelSighting(key, '20201115', key) for key in sorted(attached)])
    agent = LocalAgent.for_installation(tmp_path)
    probe = Probe()
    agent._sampler.probe = probe
    try:
        assert agent.agent_id == migrated['local_agent_id']
        left, right = [item.reference for item in agent.discover_displays()]
        assert [asdict(left), asdict(right)] == [panel['display_ref'] for panel in migrated['displays']]
        cpu = SourceRef(agent.agent_id, 'system-monitor', 'CPU LOAD %')
        assert asdict(cpu) == migrated['session']['widgets'][0]['compound']['children'][0]['source_ref']
        assert agent.sample().sources[cpu].number == 37

        with pytest.raises(ValueError, match='not a routable output'):
            agent.show(DisplayRef('other-agent', 'ax206', LEFT), b'wrong panel')
        with pytest.raises(ValueError, match='not a routable output'):
            agent.show(DisplayRef(agent.agent_id, 'other-driver', LEFT), b'wrong driver')
        assert panels == {}
        agent.show(left, b'L')
        agent.show(right, b'R')
        attached.remove(LEFT)
        with pytest.raises(OSError, match='USB disconnected'):
            agent.show(left, b'L')
        assert panels[LEFT].events[-1] == 'close'
        assert [item.reference for item in agent.discover_displays()] == [right]
        assert agent.sample().sources[cpu].number == 37

        probe.cpu = None
        assert agent.sample().sources[cpu].status == 'UNAVAILABLE'
        agent.show(right, b'R')
        assert panels[RIGHT].events == ['open', ('frame', 1), ('frame', 1)]
        agent.release(right)
        assert panels[RIGHT].events[-1] == 'close'
    finally:
        agent.close()
