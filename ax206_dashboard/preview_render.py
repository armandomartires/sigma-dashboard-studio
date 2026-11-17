"""Coalesced UI raster work in a process separate from Tk and USB sampling."""

from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from copy import deepcopy
import logging
import multiprocessing
import os
from tkinter import TclError

log = logging.getLogger(__name__)


def render_preview(mode, widgets, width, height, backlight, orientation):
    from ax206_dashboard.render import render_dashboard, frame_image
    from ax206_dashboard.present import dashboard_frame, scale_brightness
    if mode == 'physical':
        image = frame_image(dashboard_frame(widgets, backlight=backlight, orientation=orientation))
    else:
        image = frame_image(scale_brightness(render_dashboard(widgets, width, height), backlight), width, height)
    return os.getpid(), image.size, image.tobytes()


class PreviewRenderer:
    def __init__(self, root, executor=None):
        self.root = root
        self.executor = executor or ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context('spawn'))
        self.pending = {}
        self.future = None
        self.current = None
        self.closed = False
        self.worker_pid = None
        self.timer = root.after(15, self.poll)

    def request(self, key, widgets, *, width, height, backlight, callback, mode='designer', orientation=0):
        if self.closed:
            return
        self.pending[key] = ((mode, deepcopy(widgets), width, height, backlight, orientation), callback)
        self._dispatch()

    def _dispatch(self):
        if self.future is not None or not self.pending or self.closed:
            return
        key = next(iter(self.pending))
        args, self.current = self.pending.pop(key)
        self.future = self.executor.submit(render_preview, *args)

    def poll(self):
        if self.closed:
            return
        if self.future is not None and self.future.done():
            future, callback = self.future, self.current
            self.future = self.current = None
            try:
                self.worker_pid, size, rgb = future.result()
                from PIL import Image
                callback(Image.frombytes('RGB', size, rgb))
            except BrokenProcessPool:
                self.executor.shutdown(wait=False, cancel_futures=True)
                self.executor = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context('spawn'))
                log.exception('Preview worker stopped; replacing it')
            except Exception:
                log.exception('Preview rendering failed; retaining the last complete frame')
        self._dispatch()
        self.timer = self.root.after(15, self.poll)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.pending.clear()
        try:
            self.root.after_cancel(self.timer)
        except TclError:
            pass
        self.executor.shutdown(wait=False, cancel_futures=True)
