"""Driver setup is explicit; dedicated telemetry survives engine replacements."""

import hashlib
from types import SimpleNamespace
import threading

import pytest

from ax206_dashboard import sensor_setup
from ax206_dashboard.hardware import MonitorReader


def test_installer_is_pinned_and_requires_valid_expected_publisher(tmp_path, monkeypatch):
    assert hashlib.sha256(sensor_setup.INSTALLER.read_bytes()).hexdigest() == sensor_setup.INSTALLER_SHA256
    damaged = tmp_path / 'damaged.exe'
    damaged.write_bytes(b'not the official installer')
    with pytest.raises(OSError, match='checksum'):
        sensor_setup.verify_installer(damaged)
    monkeypatch.setattr(sensor_setup.subprocess, 'run', lambda *a, **k: SimpleNamespace(
        returncode=0, stdout='{"Status":"Valid","Publisher":"CN=namazso.eu, O=namazso"}'))
    sensor_setup.verify_installer()
    monkeypatch.setattr(sensor_setup.subprocess, 'run', lambda *a, **k: SimpleNamespace(
        returncode=0, stdout='{"Status":"NotSigned","Publisher":""}'))
    with pytest.raises(OSError, match='signature'):
        sensor_setup.verify_installer()


@pytest.mark.parametrize('code,reboot', [(0, False), (3010, True)])
def test_driver_install_waits_checks_result_and_closes_handle(monkeypatch, code, reboot):
    calls = []
    class Kernel:
        def WaitForSingleObject(self, process, timeout):
            assert process == 123
            return 0
        def GetExitCodeProcess(self, process, output):
            output._obj.value = code
            return True
        def CloseHandle(self, handle):
            calls.append(('closed', handle))
    monkeypatch.setattr(sensor_setup, 'verify_installer', lambda: calls.append('verified'))
    monkeypatch.setattr(sensor_setup, 'kernel_api', Kernel)
    monkeypatch.setattr(sensor_setup, 'launch_elevated', lambda path, args: calls.append((path, args)) or 123)
    monkeypatch.setattr(sensor_setup, 'driver_installed', lambda: True)
    assert sensor_setup.install_driver() is reboot
    assert calls[0] == 'verified'
    assert calls[1] == (sensor_setup.INSTALLER, ['-install'])
    assert calls[-1] == ('closed', 123)


def test_privileged_rows_expire_instead_of_freezing_old_temperatures(monkeypatch):
    from ax206_dashboard import hardware
    clock = [100.0]
    monkeypatch.setattr(hardware.time, 'monotonic', lambda: clock[0])
    reader = MonitorReader()
    reader.retry = 1000
    rows = [{'SensorType': 'Temperature', 'HardwareType': 'Cpu', 'Value': 61}]
    reader.inject(rows)
    assert reader.read() == rows
    clock[0] += 6
    assert reader.read() == []
    reader.close()


def test_reader_rejects_an_unexpected_pipe_client(monkeypatch):
    closed = []
    connection = SimpleNamespace(fileno=lambda: 42, close=lambda: closed.append(True))
    reader = sensor_setup.ElevatedReader()
    reader.listener = SimpleNamespace(accept=lambda: connection)
    reader.process = 123
    class Kernel:
        def GetNamedPipeClientProcessId(self, pipe, output):
            output._obj.value = 999
            return True
        def GetProcessId(self, process):
            return 123
    monkeypatch.setattr(sensor_setup, 'kernel_api', Kernel)
    reader._receive()
    assert reader.ready.is_set()
    assert 'Unexpected sensor-reader process' in reader.error
    assert reader.latest() is None
    assert closed


def test_engine_retains_privileged_reader_and_replays_rows_after_restart():
    from ax206_dashboard.engine_client import EngineClient
    class Reader:
        sequence = 1
        closed = False
        def latest(self):
            return [{'SensorType': 'Fan', 'Value': 900}]
        def close(self):
            self.closed = True
    reader = Reader()
    engine = EngineClient(lambda: [], watch=False, fake=True)
    messages = []
    write = engine._write
    def record(message):
        messages.append(message)
        write(message)
    engine._write = record
    engine.sensor_reader = reader
    try:
        engine.tick([])
        engine.tick([])
        assert sum(m['op'] == 'hardware_rows' for m in messages) == 1
        engine.restart()
        assert engine.sensor_reader is reader and not reader.closed
        engine.tick([])
        assert sum(m['op'] == 'hardware_rows' for m in messages) == 2
        assert engine.request('ping') == 'ready'
    finally:
        engine.close()
    assert reader.closed


def test_setup_ui_installs_only_when_missing_and_recovers_from_cancellation(tk_root, monkeypatch):
    import tkinter as tk
    from ax206_dashboard import sensor_setup_ui
    from ax206_dashboard.theme import palette_for
    from ax206_dashboard.shell import StudioWindow
    for child in list(tk_root.winfo_children()):
        child.destroy()
    calls = []
    done = threading.Event()
    controller = SimpleNamespace(sensor_reader=None)
    def enable():
        calls.append('reader')
        controller.sensor_reader = SimpleNamespace(error='', latest=lambda: [
            {'SensorType': 'Temperature', 'HardwareType': 'Cpu', 'Value': 61},
            {'SensorType': 'Fan', 'Value': 0}])
        done.set()
    controller.enable_hardware = enable
    shell = SimpleNamespace(live_dashboards=controller, p=palette_for('dark'))
    shell._button = lambda *a, **k: StudioWindow._button(shell, *a, **k)
    page = SimpleNamespace(parent=tk.Frame(tk_root), p=shell.p, shell=shell)
    monkeypatch.setattr(sensor_setup_ui, 'driver_installed', lambda: False)
    monkeypatch.setattr(sensor_setup_ui, 'install_driver', lambda: calls.append('driver') or False)
    dialog = sensor_setup_ui.SensorSetupDialog(page)
    try:
        dialog.start()
        assert done.wait(2)
        # Poll consumes the completed worker result on the Tk thread.
        import time
        deadline = time.monotonic() + 2
        while dialog.results.empty() and time.monotonic() < deadline:
            time.sleep(.01)
        dialog.poll()
        assert calls == ['driver', 'reader']
        assert 'CPU temperature: available' in dialog.status.cget('text')
        assert 'Fan sensors: 1' in dialog.status.cget('text')
        assert 'PSU fan: not exposed' in dialog.status.cget('text')
        def canceled():
            raise OSError('Administrator authorization was canceled')
        monkeypatch.setattr(sensor_setup_ui, 'install_driver', canceled)
        dialog.start()
        deadline = time.monotonic() + 2
        while dialog.results.empty() and time.monotonic() < deadline:
            time.sleep(.01)
        dialog.poll()
        assert 'canceled' in dialog.status.cget('text')
        assert str(dialog.enable.cget('state')) == 'normal'
        assert calls == ['driver', 'reader']
    finally:
        dialog.window.destroy()
