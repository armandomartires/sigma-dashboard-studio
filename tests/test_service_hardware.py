import time

from ax206_dashboard.hardware import MonitorReader, libre_rows
from ax206_dashboard.local_agent import LocalAgent
from ax206_dashboard.service_hardware import MAX_AGE_SECONDS, read_sample, sample_path
from ax206_dashboard.state_json import write_json


def test_service_cpu_temperature_uses_fresh_hardware_and_expires(tmp_path):
    path = sample_path(tmp_path / 'config' / 'service.json')
    path.parent.mkdir()
    hardware = [{
        'Name': 'Core (Tctl/Tdie)', 'HardwareType': 'Cpu',
        'Identifier': '/amdcpu/0/temperature/0', 'SensorType': 'Temperature', 'Value': 64.5,
    }]
    monitor = MonitorReader()
    monitor.retry = float('inf')  # No real subprocess in this test.
    agent = LocalAgent('local', monitor=monitor)
    agent.set_service_hardware_feed(lambda: read_sample(path))
    try:
        assert monitor.read() == []
        stamp = time.time()
        write_json(path, {'sampled_at': stamp, 'sensors': hardware})
        assert libre_rows(monitor.read())['cpu-temp']['number'] == 64.5
        write_json(path, {'sampled_at': stamp - MAX_AGE_SECONDS, 'sensors': hardware})
        assert monitor.read() == []
        write_json(path, {'sampled_at': stamp + 3600, 'sensors': hardware})
        assert monitor.read() == []
        path.write_text('{"sampled_at": 42, "sensors": [null]}')
        assert monitor.read() == []
    finally:
        agent.close()
