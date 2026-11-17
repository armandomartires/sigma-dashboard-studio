"""UI rendering stays asynchronous, bounded and separate from the Tk process."""

from concurrent.futures import Future
import os
import time
from types import SimpleNamespace

from ax206_dashboard.dashboard_art import default_widgets
from ax206_dashboard.preview_render import PreviewRenderer, render_preview


def root_stub():
    return SimpleNamespace(after=lambda *args: 'timer', after_cancel=lambda ident: None)


def test_renderer_coalesces_work_and_snapshots_inputs():
    jobs = []
    def submit(function, *args):
        future = Future()
        jobs.append((args, future))
        return future
    executor = SimpleNamespace(submit=submit, shutdown=lambda **kwargs: None)
    renderer = PreviewRenderer(root_stub(), executor)
    results = []
    widgets = [{'value': 'first'}]
    try:
        renderer.request('designer', widgets, width=1, height=1, backlight=100, callback=results.append)
        for value in range(30):
            widgets[0]['value'] = str(value)
            renderer.request('designer', widgets, width=1, height=1, backlight=100, callback=results.append)
        assert len(jobs) == 1 and len(renderer.pending) == 1
        assert jobs[0][0][1][0]['value'] == 'first'
        jobs[0][1].set_result((999, (1, 1), bytes((10, 20, 30))))
        renderer.poll()
        assert results[0].getpixel((0, 0)) == (10, 20, 30)
        assert len(jobs) == 2 and jobs[1][0][1][0]['value'] == '29'
        jobs[1][1].set_result((999, (1, 1), bytes((40, 50, 60))))
        renderer.poll()
        assert len(results) == 2 and not renderer.pending
    finally:
        renderer.close()


def test_actual_preview_render_runs_in_another_process_and_matches_pixels():
    widgets = default_widgets()[:2]
    _, size, expected = render_preview('designer', widgets, 240, 160, 60, 0)
    received = []
    renderer = PreviewRenderer(root_stub())
    try:
        renderer.request('designer', widgets, width=240, height=160, backlight=60, callback=received.append)
        deadline = time.monotonic() + 20
        while not received and time.monotonic() < deadline:
            renderer.poll()
            time.sleep(.01)
        assert received
        assert renderer.worker_pid != os.getpid()
        assert received[0].size == size and received[0].tobytes() == expected
    finally:
        renderer.close()


def test_physical_preview_worker_preserves_orientation_and_brightness():
    from ax206_dashboard.present import dashboard_frame
    from ax206_dashboard.render import frame_image
    widgets = default_widgets()[:2]
    for orientation in (0, 90, 180, 270):
        _, size, rgb = render_preview('physical', widgets, 480, 320, 45, orientation)
        expected = frame_image(dashboard_frame(widgets, backlight=45, orientation=orientation))
        assert size == expected.size and rgb == expected.tobytes()
