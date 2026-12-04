"""Local AX206 frame policy driven by the host clock, input and power events."""

from dataclasses import dataclass
from datetime import datetime
from threading import Event, Lock
from time import monotonic

from ax206_dashboard.present import PHYSICAL_HEIGHT, PHYSICAL_WIDTH, dashboard_frame
from ax206_dashboard.settings import NIGHT_SCHEDULE_DEFAULTS

IDLE_LEVEL = 25
TIMESTAMP_LEVEL = 25
BLACK_FRAME = bytes(PHYSICAL_WIDTH * PHYSICAL_HEIGHT * 2)
TRANSITION_FRAME_MODES = ('sleep-clock', 'sleep-off', 'shutdown-clock')


def _night_active(local, preferences):
    start = preferences.get('night_start', NIGHT_SCHEDULE_DEFAULTS['night_start'])
    end = preferences.get('night_end', NIGHT_SCHEDULE_DEFAULTS['night_end'])
    current = f'{local.hour:02}:{local.minute:02}'
    if start <= end:
        return start <= current < end
    return current >= start or current < end


@dataclass(frozen=True)
class PowerFrame:
    mode: str = 'normal'
    level: int | None = None
    clock: str = ''
    generation: int = 0
    clock_date: str = ''

    def frame(self, panel, render):
        if self.mode in ('sleep-keep', 'shutdown-keep'):
            return None
        if self.mode == 'sleep-off':
            return BLACK_FRAME
        brightness = panel['backlight'] if self.level is None else min(panel['backlight'], self.level)
        if self.mode in ('sleep-clock', 'shutdown-clock'):
            portrait = panel['orientation'] in (90, 270)
            width, height = (320, 480) if portrait else (480, 320)
            label = 'SLEEPING SINCE' if self.mode == 'sleep-clock' else 'SHUT DOWN SINCE'
            widget = {'id': 'power-clock', 'kind': 'CLOCK', 'label': label, 'value': self.clock, 'unit': '',
                      'clock_date': self.clock_date,
                      'accent': '#e8ecef', 'x': 24, 'y': (height - 110) // 2, 'w': width - 48, 'h': 110}
            return dashboard_frame([widget], backlight=min(brightness, TIMESTAMP_LEVEL),
                                   orientation=panel['orientation'])
        return render({**panel, 'backlight': brightness}) if brightness != panel['backlight'] else render(panel)


class DisplayPower:
    def __init__(self, *, local_time=datetime.now, idle_seconds=None, native_sleep=False, native_shutdown=False):
        self.local_time = local_time
        self.idle_seconds = idle_seconds
        self.native_sleep = native_sleep
        self.native_shutdown = native_shutdown
        self.idle_available = False
        self.idle = None
        self.next_idle = 0
        self.state = PowerFrame()
        self.lock = Lock()
        self.generation = 0
        self.transition = None
        self.transition_time = None
        self.sleep_behavior = 'keep'
        self.shutdown_timestamp = False
        self.active = set()
        self.pending = set()
        self.delivered = Event()

    def set_sleeping(self, sleeping, *, wait=0):
        """Used by the Windows SCM handler with a bounded suspend allowance."""
        self._set_transition('sleep' if sleeping else None, wait)

    def set_shutting_down(self, *, wait=0):
        self._set_transition('shutdown', wait)

    def _set_transition(self, transition, wait):
        with self.lock:
            if self.transition in (transition, 'shutdown'):
                return
            self.transition = transition
            self.transition_time = self.local_time() if transition else None
            self.generation += 1
            sends_frame = (transition == 'sleep' and self.sleep_behavior != 'keep'
                           or transition == 'shutdown' and self.shutdown_timestamp)
            self.pending = self.active.copy() if sends_frame else set()
            self.delivered.clear()
            awaiting_frames = bool(self.pending)
        if awaiting_frames and wait:
            self.delivered.wait(wait)

    def update(self, preferences, active):
        with self.lock:
            self.active = set(active)
            self.sleep_behavior = preferences['sleep_behavior']
            self.shutdown_timestamp = preferences.get('shutdown_timestamp', False)
            transition, timestamp, generation = self.transition, self.transition_time, self.generation
            sleep_behavior, shutdown_timestamp = self.sleep_behavior, self.shutdown_timestamp
        now = monotonic()
        if now >= self.next_idle and self.idle_seconds is not None and not transition:
            self.next_idle = now + 1
            self.idle = self.idle_seconds()
            self.idle_available = self.idle is not None
        local = timestamp or self.local_time()
        threshold = preferences['dim_after_minutes'] * 60
        mode, level = 'normal', None
        if threshold and self.idle is not None and self.idle >= threshold and not transition:
            mode, level = 'idle', IDLE_LEVEL
        if preferences['night_schedule'] and _night_active(local, preferences):
            cap = preferences.get('night_brightness_cap', NIGHT_SCHEDULE_DEFAULTS['night_brightness_cap'])
            mode, level = 'night', cap if level is None else min(level, cap)
        if transition == 'sleep':
            mode = 'sleep-' + sleep_behavior
        elif transition == 'shutdown':
            mode = 'shutdown-clock' if shutdown_timestamp else 'shutdown-keep'
        previous = self.state
        clock = clock_date = ''
        if mode in ('sleep-clock', 'shutdown-clock'):
            clock = local.strftime('%I:%M %p' if preferences['time_format'] == '12' else '%H:%M')
            clock_date = local.strftime('%a  ·  %Y-%m-%d').upper()
        self.state = PowerFrame(mode, level, clock, generation, clock_date)
        return (previous.mode, previous.level, previous.generation) != (mode, level, generation)

    def acknowledge(self, key, frame):
        with self.lock:
            if frame.generation == self.generation and frame.mode in TRANSITION_FRAME_MODES:
                self.pending.discard(key)
                if not self.pending:
                    self.delivered.set()

    def should_send(self, key, frame):
        with self.lock:
            return (frame.generation == self.generation
                    and (frame.mode not in TRANSITION_FRAME_MODES or key in self.pending))

    def status(self):
        return {'mode': self.state.mode, 'idle_available': self.idle_available, 'sleep_available': self.native_sleep,
                'shutdown_available': self.native_shutdown}
