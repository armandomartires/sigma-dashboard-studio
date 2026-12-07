"""System monitor turns counter samples into readings."""

from ax206_dashboard.sensors import HostProbe, Reading, SystemSampler, _pick, displayed_value


class _Script:
    def __init__(self) -> None:
        self.calls = 0

    def read(self, hardware: bool = False) -> dict:
        self.calls += 1
        return {
            "cpu-load": {
                "number": 30 + self.calls,
                "hardware": "CPU",
                "path": "/cpu/0/load",
                "provider": "WINDOWS COUNTERS",
                "status": "READING",
            }
        }

    def agent_cpu(self) -> float:
        return 4.2


def test_sampler_keeps_a_minute_of_history() -> None:
    sampler = SystemSampler(_Script())
    sampler.read()
    second = sampler.read()
    reading = second.readings["cpu-load"]
    assert reading.history == (31.0, 32.0)
    assert reading.value == "32"
    assert reading.minimum == "31"
    assert reading.maximum == "32"
    assert reading.status == "READING"
    assert second.readings["cpu-temp"].status == "UNAVAILABLE"
    assert second.agent_cpu == "4"
    smoothed = Reading("32", 32.0, 0, "READING", "CPU", "/cpu/0/load", "WINDOWS COUNTERS", (31, 40, 42), "31", "42")
    assert displayed_value(smoothed, "AVERAGE OF 3") == "38"
    assert displayed_value(smoothed, "OFF") == "32"


def test_diagnostics_use_sample_age_and_skip_cached_readings(monkeypatch):
    from types import SimpleNamespace

    from ax206_dashboard import sensors

    now = [0]
    monkeypatch.setattr(sensors, 'time', SimpleNamespace(monotonic=lambda: now[0]))
    sampler = SystemSampler(_Script())
    sampler.intervals['cpu-load'] = 30000
    expected = []
    for now[0] in (0, 10, 31, 62):
        reading = sampler.read().readings['cpu-load']
        expected.append(len(reading.sample_times))
    assert expected == [1, 1, 2, 3]
    assert reading.history == (31.0, 33.0, 34.0)
    assert sensors.diagnostic_points(zip(reading.sample_times, reading.history), now[0]) == [(31, 33), (0, 34)]


def test_libre_names_prefer_the_package_sensor() -> None:
    rows = [
        {"Name": "CPU Core #1", "SensorType": "Temperature", "Value": 60},
        {"Name": "CPU Package", "SensorType": "Temperature", "Value": 58.2},
        {"Name": "GPU Core", "SensorType": "Load", "Value": 67},
        {"Name": "Fan #1", "SensorType": "Fan", "Value": 980},
    ]
    assert _pick(rows, "Temperature", ("package", "tctl", "cpu")) == ("CPU Package", 58.2)
    assert _pick(rows, "Load", ("gpu",))[1] == 67
    assert _pick(rows, "Fan", ("",))[1] == 980


def test_host_probe_reads_cpu_memory_and_clock(monkeypatch) -> None:
    from ax206_dashboard import sensors
    monkeypatch.setattr(sensors, '_memory_bytes', lambda: (63.91 * 1024**3, 12.34 * 1024**3))
    probe = HostProbe()
    rows = probe.read(hardware=False)
    cpu = rows["cpu-load"]
    memory = rows["ram"]
    disk = rows["disk"]
    clock = rows["clock"]
    assert cpu["status"] == "READING"
    assert 0 <= float(cpu["number"]) <= 100
    assert memory["status"] == "READING"
    assert 0 <= float(memory["number"]) <= 100
    assert disk["status"] == "READING"
    assert clock["status"] == "READING"
    assert clock["text"].count(":") == 2
    readings = SystemSampler(probe).read().readings
    assert readings['ram-total'].value == '64'
    assert readings['ram-total'].number == 63.91
    assert readings['ram-total'].minimum == readings['ram-total'].maximum == '64'
    assert displayed_value(readings['ram-total'], 'AVERAGE OF 3') == '64'
    assert readings['ram-used'].value == '12.34'


def test_hostname_comes_from_os_as_a_live_text_reading(monkeypatch):
    from ax206_dashboard import sensors
    from ax206_dashboard.plugins import system_monitor
    monkeypatch.setattr(sensors.socket, 'gethostname', lambda: 'sigwstwin1')
    sweep = SystemSampler().read()
    host = sweep.readings['host']
    assert host.value == 'sigwstwin1'
    assert host.status == 'READING'
    assert host.path == '/host/name'
    assert host.number is None and host.history == ()
    assert next(field for field in system_monitor().fields if field.id == 'host').source == 'HOST NAME'


def test_existing_basic_hostname_widget_gets_live_value_on_output(monkeypatch):
    from ax206_dashboard import sensors
    from ax206_dashboard.live import LiveDashboards
    from ax206_dashboard.plugins import PluginLibrary
    monkeypatch.setattr(sensors.socket, 'gethostname', lambda: 'sigwstwin1')
    sampler = SystemSampler()
    sent = []
    live = LiveDashboards(lambda name, widgets: sent.append(widgets), sampler_factory=lambda: sampler)
    fields = PluginLibrary(None, None).view('system-monitor').fields
    original = [{'id': 'legacy', 'plugin': 'basic', 'kind': 'TEXT', 'source': 'HOST NAME', 'value': 'WS-ARMANDO-01'}]
    try:
        live.start('Left', original)
        live.tick(fields)
        result = live.results.get(timeout=3)
        assert result[2] is None
        assert sent[0][0]['value'] == 'sigwstwin1'
        assert sent[0][0]['plugin'] == 'basic'
        assert original[0]['value'] == 'WS-ARMANDO-01'
    finally:
        live.close()
