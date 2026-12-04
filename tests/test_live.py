"""Fresh values, one-second cadence and independent panel failures."""

from types import SimpleNamespace
from threading import Event
from queue import SimpleQueue

from ax206_dashboard.live import LiveDashboards


def _complete(live):
    result = live.results.get(timeout=3)
    live.results.put(result)


def test_completed_write_does_not_block_next_tick_while_worker_exits():
    first, second, release = Event(), Event(), Event()
    queue = SimpleQueue()

    def publish(result):
        queue.put(result)
        if not first.is_set():
            first.set()
            assert release.wait(5)
        else:
            second.set()

    now = [0]
    live = LiveDashboards(lambda *_: None, clock=lambda: now[0])
    live.results = SimpleNamespace(empty=queue.empty, get=queue.get, put=publish)
    live.start('Left', [])
    live.tick([])
    try:
        assert first.wait(3)
        now[0] = 1
        live.tick([])
        assert second.wait(3)
    finally:
        release.set()
        live.close()


def test_live_samples_each_second_and_snapshots_layout():
    now = [0]
    sent = []
    samples = []

    class Sampler:
        def read(self, hardware):
            samples.append(hardware)
            return SimpleNamespace(readings={"clock": SimpleNamespace(value=str(len(samples)), number=None)})

    live = LiveDashboards(lambda name, widgets: sent.append((name, widgets)), Sampler, lambda: now[0])
    widgets = [{"source": "LOCAL TIME", "value": "old", "x": 8}]
    fields = [SimpleNamespace(field=SimpleNamespace(id="clock", source="LOCAL TIME"), smoothing="OFF")]
    live.start("Left", widgets)
    widgets[0]["x"] = 32
    live.tick(fields)
    _complete(live)
    assert sent == [("Left", [{"source": "LOCAL TIME", "value": "1", "x": 8, "history": []}])]
    now[0] = .9
    live.tick(fields)
    assert len(sent) == 1
    now[0] = 1
    live.tick(fields)
    _complete(live)
    assert sent[-1][1][0]["value"] == "2"
    live.stop()
    live.tick(fields)
    assert not live.targets
    assert len(samples) == 2


def test_frame_rate_cap_updates_existing_targets_without_queueing():
    now = [0]
    sent = []
    live = LiveDashboards(lambda name, _: sent.append(name), clock=lambda: now[0])
    live.start('Left', [])
    try:
        live.tick([])
        _complete(live)
        now[0] = .24
        live.tick([], frame_rate_cap=4)
        assert sent == ['Left']
        now[0] = .25
        live.tick([], frame_rate_cap=4)
        _complete(live)
        assert sent == ['Left', 'Left']
        now[0] = .5
        live.tick([], frame_rate_cap=1)
        assert sent == ['Left', 'Left']
        now[0] = 1.25
        live.tick([], frame_rate_cap=1)
        _complete(live)
        assert sent == ['Left', 'Left', 'Left']
    finally:
        live.close()


def test_slow_panel_does_not_queue_frames_or_block_other_panel():
    started, release = Event(), Event()
    sent = []
    now = [0]

    def send(name, widgets):
        if name == "Left":
            started.set()
            assert release.wait(3)
        sent.append(name)

    live = LiveDashboards(send, clock=lambda: now[0])
    live.start("Left", [])
    live.tick([])
    assert started.wait(3)
    try:
        now[0] = 10
        live.start("Right", [])
        live.tick([])
        _complete(live)
        assert sent == ["Right"]
        assert live.targets["Left"].busy
        live.stop()
    finally:
        release.set()


def test_error_stops_only_failed_panel_and_push_can_retry():
    live = LiveDashboards(lambda name, widgets: "USB disconnected")
    live.start("Left", [])
    live.tick([])
    _complete(live)
    updates = live.tick([])
    assert updates[0][1] == "USB disconnected"
    assert "Left" not in live.targets
    live.send = lambda *args: None
    live.start("Left", [])
    live.tick([])
    _complete(live)
    assert live.tick([])[0][1] is None


def test_slow_hardware_queries_do_not_block_local_sampling(monkeypatch):
    from ax206_dashboard import sensors

    entered, release = Event(), Event()

    def hardware():
        entered.set()
        assert release.wait(3)
        return {"gpu-load": {"number": 42}}

    monkeypatch.setattr(sensors, "_hardware_sensors", hardware)
    sampler = sensors.LiveSystemSampler()
    # Local probe calls are deterministic here; the external query stays stuck.
    monkeypatch.setattr(sensors.SystemSampler, "read", lambda self, hardware=False: hardware)
    try:
        assert sampler.read(hardware=True) is False
        assert entered.wait(3)
        assert sampler.read(hardware=True) is False
    finally:
        release.set()
        sampler._hardware_thread.join(3)
    assert sampler.probe._hardware == {"gpu-load": {"number": 42}}


def test_shutdown_waits_for_inflight_frame_even_after_stop():
    from threading import Thread

    started, release, completed = Event(), Event(), Event()

    def send(*args):
        started.set()
        assert release.wait(3)

    live = LiveDashboards(send)
    live.start('Left', [])
    live.tick([])
    assert started.wait(3)
    live.stop()
    def close():
        live.close()
        completed.set()
    closer = Thread(target=close)
    closer.start()
    assert not completed.wait(.05)
    release.set()
    assert completed.wait(3)
    closer.join()


def test_memory_sparklines_use_unrounded_capacity_on_device_output():
    from ax206_dashboard.hardware import nvidia_rows
    from ax206_dashboard.plugins import PluginLibrary
    from ax206_dashboard.sensors import SystemSampler
    rows = nvidia_rows('GPU one, GPU-A, 25, 54, 16380, 4095', cores=lambda uuid: None)
    sweep = SystemSampler(SimpleNamespace(read=lambda **kwargs: rows, agent_cpu=lambda: None)).read()
    library = PluginLibrary(None, None)
    library.discover(sweep.fields)
    fields = library.view('system-monitor').fields
    gpu_used = next(item.field.source for item in fields if item.field.id.startswith('gpu-') and item.field.id.endswith('memory-used'))
    sent = []
    live = LiveDashboards(lambda name, widgets: sent.extend(widgets),
                          sampler_factory=lambda: SimpleNamespace(read=lambda **kwargs: sweep))
    try:
        live.start('Left', [{'source': source, 'kind': 'SPARKLINE'} for source in ('VRAM USED GiB', gpu_used)])
        live.tick(fields)
        _complete(live)
        assert len(sent) == 2
        assert all(widget['history_max'] == 16380 / 1024 for widget in sent)
        assert all(widget['history'] == [4095 / 1024] for widget in sent)
    finally:
        live.close()


def test_combined_network_sends_both_real_histories_without_changing_layout():
    from ax206_dashboard.plugins import PluginLibrary
    from ax206_dashboard.sensors import Reading
    readings = {
        ident: Reading(value, number, 1, 'READING', 'NETWORK', '', 'OS', history, value, value)
        for ident, value, number, history in (
            ('net', '2.0', 2, (1, 2)), ('net-up', '0.5', .5, (.1, .5)))
    }
    sent = []
    live = LiveDashboards(lambda name, widgets: sent.extend(widgets),
                          sampler_factory=lambda: SimpleNamespace(read=lambda **kwargs: SimpleNamespace(readings=readings)))
    widget = {'kind': 'SPARKLINE', 'source': 'NET DOWN', 'secondary_source': 'NET UP', 'value': 'old'}
    try:
        live.start('Left', [widget])
        live.tick(PluginLibrary(None, None).view('system-monitor').fields)
        _complete(live)
        assert sent[0]['history'] == [1, 2]
        assert sent[0]['secondary_history'] == [.1, .5]
        assert sent[0]['value'] == '2.0' and sent[0]['secondary_value'] == '0.5'
        assert widget == {'kind': 'SPARKLINE', 'source': 'NET DOWN', 'secondary_source': 'NET UP', 'value': 'old'}
    finally:
        live.close()


def test_saved_interface_ip_clears_when_a_fresh_engine_cannot_discover_it():
    sent = []
    live = LiveDashboards(lambda name, widgets: sent.extend(widgets),
                          sampler_factory=lambda: SimpleNamespace(read=lambda **kwargs: SimpleNamespace(readings={})))
    try:
        live.start('Left', [{'kind': 'TEXT', 'source': '/NET/INTERFACE/removed/IP', 'value': '192.0.2.10'}])
        live.tick([])
        _complete(live)
        assert sent[0]['value'] == '—' and sent[0]['history'] == []
    finally:
        live.close()
