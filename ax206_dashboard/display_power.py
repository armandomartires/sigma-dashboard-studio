"""Local AX206 frame policy driven by the host clock, input and power events."""

from dataclasses import dataclass
from datetime import datetime
from threading import Event, Lock
from time import monotonic

from ax206_dashboard.present import PHYSICAL_HEIGHT, PHYSICAL_WIDTH, dashboard_frame

IDLE_LEVEL = 25
NIGHT_LEVEL = 10
BLACK_FRAME = bytes(PHYSICAL_WIDTH * PHYSICAL_HEIGHT * 2)


@dataclass(frozen=True)
class PowerFrame:
    mode: str = 'normal'
    level: int | None = None
    clock: str = ''
    generation: int = 0

    def frame(self, panel, render):
        if self.mode == 'sleep-keep':
            return None
        if self.mode == 'sleep-off':
            return BLACK_FRAME
        brightness = panel['backlight'] if self.level is None else min(panel['backlight'], self.level)
        if self.mode == 'sleep-clock':
            portrait = panel['orientation'] in (90, 270)
            width, height = (320, 480) if portrait else (480, 320)
            widget = {'id': 'sleep-clock', 'kind': 'CLOCK', 'label': 'LOCAL TIME', 'value': self.clock, 'unit': '',
                      'accent': '#e8ecef', 'x': 24, 'y': (height - 110) // 2, 'w': width - 48, 'h': 110}
            return dashboard_frame([widget], backlight=brightness, orientation=panel['orientation'])
        return render({**panel, 'backlight': brightness}) if brightness != panel['backlight'] else render(panel)


class DisplayPower:
    def __init__(self, *, local_time=datetime.now, idle_seconds=None, native_sleep=False):
        self.local_time = local_time
        self.idle_seconds = idle_seconds
        self.native_sleep = native_sleep
        self.idle_available = False
        self.idle = None
        self.next_idle = 0
        self.state = PowerFrame()
        self.lock = Lock()
        self.generation = 0
        self.sleeping = False
        self.sleep_behavior = 'keep'
        self.active = set()
        self.pending = set()
        self.delivered = Event()

    def set_sleeping(self, sleeping, *, wait=0):
        """Used by the Windows SCM handler with a bounded suspend allowance."""
        with self.lock:
            if self.sleeping == sleeping:
                return
            self.sleeping = sleeping
            self.generation += 1
            self.pending = self.active.copy() if sleeping and self.sleep_behavior != 'keep' else set()
            self.delivered.clear()
            awaiting_frames = bool(self.pending)
        if awaiting_frames and wait:
            self.delivered.wait(wait)

    def update(self, preferences, active):
        with self.lock:
            self.active = set(active)
            self.sleep_behavior = preferences['sleep_behavior']
            sleeping, generation = self.sleeping, self.generation
        now = monotonic()
        if now >= self.next_idle and self.idle_seconds is not None and not sleeping:
            self.next_idle = now + 1
            self.idle = self.idle_seconds()
            self.idle_available = self.idle is not None
        local = self.local_time()
        threshold = preferences['dim_after_minutes'] * 60
        mode, level = 'normal', None
        if preferences['night_schedule'] and (local.hour >= 23 or local.hour < 7):
            mode, level = 'night', NIGHT_LEVEL
        elif threshold and self.idle is not None and self.idle >= threshold and not sleeping:
            mode, level = 'idle', IDLE_LEVEL
        if sleeping:
            mode = 'sleep-' + self.sleep_behavior
        clock = local.strftime('%I:%M %p' if preferences['time_format'] == '12' else '%H:%M') if mode == 'sleep-clock' else ''
        previous = self.state
        self.state = PowerFrame(mode, level, clock, generation)
        return (previous.mode, previous.generation) != (mode, generation)

    def acknowledge(self, key, frame):
        with self.lock:
            if frame.generation == self.generation and frame.mode in ('sleep-clock', 'sleep-off'):
                self.pending.discard(key)
                if not self.pending:
                    self.delivered.set()

    def status(self):
        return {'mode': self.state.mode, 'idle_available': self.idle_available, 'sleep_available': self.native_sleep}
