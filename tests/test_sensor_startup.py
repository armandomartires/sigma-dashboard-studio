"""Automatic sensor checks are nonblocking, one-shot and safe during shutdown."""

import threading
import time
from types import SimpleNamespace

import pytest

from ax206_dashboard import sensor_setup, sensor_setup_ui
from ax206_dashboard.engine_client import EngineClient
from ax206_dashboard.theme import palette_for


class Widget:
    def __init__(self):
        self.options = {}
    def configure(self, **options):
        self.options.update(options)


def page_for(controller):
    return SimpleNamespace(parent=SimpleNamespace(winfo_exists=lambda: True, after=lambda *args: None),
                           shell=SimpleNamespace(live_dashboards=controller), p=palette_for('dark'),
                           hardware_button=Widget(), notice=Widget())


def finish(startup):
    deadline = time.monotonic() + 3
    while not startup.finished and startup.results.empty() and time.monotonic() < deadline:
        time.sleep(.01)
    if not startup.finished:
        assert not startup.results.empty()
        startup.poll()
    assert startup.finished


def test_sensor_startup_checks_and_activates_off_ui_thread_once(monkeypatch):
    entered, release = threading.Event(), threading.Event()
    calls = []
    def check():
        entered.set()
        assert release.wait(3)
        return True
    monkeypatch.setattr(sensor_setup_ui, 'driver_installed', check)
    monkeypatch.setattr(sensor_setup_ui, 'READER', SimpleNamespace(is_file=lambda: True))
    monkeypatch.setattr(sensor_setup_ui, 'install_driver', lambda: pytest.fail('Startup installed a driver'))
    controller = SimpleNamespace(sensor_reader=None, enable_hardware=lambda: calls.append('enabled'))
    page = page_for(controller)
    startup = sensor_setup_ui.SensorStartup(page)
    startup.start()
    try:
        assert entered.wait(2)
        assert not startup.finished and not calls
        assert page.hardware_button.options['state'] == 'disabled'
        startup.start()
    finally:
        release.set()
    finish(startup)
    assert calls == ['enabled']
    assert 'automatically' in page.notice.options['text']
    assert page.hardware_button.options['state'] == 'normal'


@pytest.mark.parametrize('driver,reader,canceled', [(False, True, False), (True, False, False), (True, True, True)])
def test_missing_support_and_canceled_authorization_keep_manual_retry(monkeypatch, driver, reader, canceled):
    calls = []
    monkeypatch.setattr(sensor_setup_ui, 'driver_installed', lambda: driver)
    monkeypatch.setattr(sensor_setup_ui, 'READER', SimpleNamespace(is_file=lambda: reader))
    monkeypatch.setattr(sensor_setup_ui, 'install_driver', lambda: pytest.fail('Startup installed a driver'))
    def enable():
        calls.append('enabled')
        if canceled:
            raise OSError('Administrator authorization was canceled')
    page = page_for(SimpleNamespace(sensor_reader=None, enable_hardware=enable))
    startup = sensor_setup_ui.SensorStartup(page)
    startup.start()
    finish(startup)
    startup.start()
    assert calls == (['enabled'] if canceled else [])
    assert page.hardware_button.options['state'] == 'normal'
    if canceled:
        assert 'canceled' in page.notice.options['text'] and 'retry' in page.notice.options['text']


def engine_stub():
    engine = EngineClient.__new__(EngineClient)
    engine._lock = threading.Lock()
    engine._sensor_lock = threading.Lock()
    engine._closed = False
    engine.sensor_reader = None
    engine.targets = {}
    engine._terminate = lambda: None
    engine._stderr = None
    return engine


def test_concurrent_sensor_activation_reuses_one_reader(monkeypatch):
    entered, release = threading.Event(), threading.Event()
    readers = []
    class Reader:
        def __init__(self):
            readers.append(self)
            self.closed = False
        def start(self):
            entered.set()
            assert release.wait(3)
        def latest(self):
            return []
        def close(self):
            self.closed = True
    monkeypatch.setattr(sensor_setup, 'ElevatedReader', Reader)
    engine = engine_stub()
    workers = [threading.Thread(target=engine.enable_hardware) for _ in range(2)]
    for worker in workers:
        worker.start()
    assert entered.wait(2)
    release.set()
    for worker in workers:
        worker.join(3)
        assert not worker.is_alive()
    assert len(readers) == 1 and engine.sensor_reader is readers[0]
    engine.close()
    assert readers[0].closed


def test_close_during_activation_does_not_wait_for_authorization_or_leak_reader(monkeypatch):
    entered, release = threading.Event(), threading.Event()
    reader = SimpleNamespace(closed=False)
    def start():
        entered.set()
        assert release.wait(3)
    reader.start = start
    reader.close = lambda: setattr(reader, 'closed', True)
    monkeypatch.setattr(sensor_setup, 'ElevatedReader', lambda: reader)
    engine = engine_stub()
    errors = []
    def activate():
        try:
            engine.enable_hardware()
        except RuntimeError as exc:
            errors.append(str(exc))
    worker = threading.Thread(target=activate)
    worker.start()
    assert entered.wait(2)
    engine.close()
    assert worker.is_alive() and engine._closed
    release.set()
    worker.join(3)
    assert not worker.is_alive() and reader.closed and engine.sensor_reader is None
    assert errors and 'closed' in errors[0]


def test_normal_ui_entry_schedules_automatic_sensors_and_separate_preview_renderer(monkeypatch):
    import tkinter
    from ax206_dashboard import desktop, preview_render, shell, studio, ui, windows_startup
    from ax206_dashboard.settings import AppSettings
    callbacks, calls = [], []
    root = SimpleNamespace(after_idle=callbacks.append, mainloop=lambda: [callback() for callback in callbacks])
    monkeypatch.setattr(tkinter, 'Tk', lambda: root)
    monkeypatch.setattr(windows_startup, 'SingleInstance', lambda path: SimpleNamespace(acquire=lambda: True, marker=None, close=lambda: None))
    engine = SimpleNamespace(scan=lambda: [], paint=lambda *args: None, show=lambda *args: None,
                             present=lambda *args: None, close=lambda: calls.append('engine-close'))
    def engine_client(*args, **kwargs):
        assert kwargs['library_folder'] == settings.library_folder
        assert kwargs['restore'] == settings.restore_dashboards
        return engine

    monkeypatch.setattr('ax206_dashboard.engine_client.EngineClient', engine_client)
    monkeypatch.setattr(studio, 'Studio', lambda *args, **kwargs: SimpleNamespace(scan=lambda: None))
    renderer = SimpleNamespace(close=lambda: calls.append('renderer-close'))
    monkeypatch.setattr(preview_render, 'PreviewRenderer', lambda owner: renderer)
    def window(owner, model, **kwargs):
        assert kwargs['frame_renderer'] is renderer and kwargs['engine'] is engine
        return SimpleNamespace(sources_page='sources')
    monkeypatch.setattr(shell, 'StudioWindow', window)
    monkeypatch.setattr(desktop, 'DesktopRuntime', lambda *args, **kwargs: SimpleNamespace(
        apply=lambda: None, start=lambda: calls.append('desktop-start'), close=lambda: None))
    monkeypatch.setattr(sensor_setup_ui, 'SensorStartup', lambda page: SimpleNamespace(start=lambda: calls.append('sensors-start')))
    settings = AppSettings(None)
    ui.run_ui(store=SimpleNamespace(displays=[]), settings=settings)
    assert calls.index('desktop-start') < calls.index('sensors-start')
    assert 'renderer-close' in calls and 'engine-close' in calls
