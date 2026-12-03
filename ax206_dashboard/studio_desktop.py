"""Publish browser launcher preferences and short-lived Windows startup requests."""

import os
import re
from threading import Lock
from time import monotonic
from uuid import uuid4

from ax206_dashboard.protocol_error import StudioError
from ax206_dashboard.state_json import write_json
from ax206_dashboard.windows_service import SERVICE_NAME


TAB_ID = re.compile(r'[0-9a-f]{32}\Z')
LEASE_SECONDS = 90
STARTUP_REQUEST_SECONDS = 300


def windows_startup_mode():
    if os.name != 'nt':
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf'SYSTEM\CurrentControlSet\Services\{SERVICE_NAME}') as key:
            value, _ = winreg.QueryValueEx(key, 'Start')
    except OSError:
        return None
    return {2: 'automatic', 3: 'manual', 4: 'disabled'}.get(value)


class StudioDesktop:
    def __init__(self, path, preferences, *, startup_mode=windows_startup_mode, clock=monotonic):
        self.path = path
        self.preferences = preferences
        self.startup_mode = startup_mode
        self.clock = clock
        self.lock = Lock()
        self.tabs = {}
        self.pending = None
        self.last = None
        self._publish()

    def _active_request(self, mode):
        pending = self.pending
        if pending and (self.clock() >= pending['expires_at'] or
                        pending['enabled'] == (mode == 'automatic') and mode is not None):
            self.pending = None
        return self.pending

    def _publish(self):
        document = {'version': 1, 'pid': os.getpid(),
                    'start_minimized': self.preferences['start_minimized'],
                    'keep_in_tray': self.preferences['keep_in_tray'],
                    'browser_until': max((until for _, until, opened in self.tabs.values() if opened), default=0),
                    'startup_request': self.pending}
        if document != self.last:
            write_json(self.path, document)
            self.last = document

    def update_preferences(self, preferences):
        with self.lock:
            self.preferences = preferences
            self._publish()

    def presence(self, request):
        tab, opened, sequence = request.get('tab'), request.get('open'), request.get('sequence')
        if (set(request) != {'tab', 'open', 'sequence'} or not isinstance(tab, str) or not TAB_ID.fullmatch(tab)
                or type(opened) is not bool or type(sequence) is not int or not 1 <= sequence <= 2**53 - 1):
            raise StudioError(400, 'invalid_presence', 'Provide a browser tab identifier and open state.')
        with self.lock:
            now = self.clock()
            self.tabs = {ident: state for ident, state in self.tabs.items() if state[1] > now}
            if tab not in self.tabs or sequence > self.tabs[tab][0]:
                self.tabs.pop(tab, None)
                if len(self.tabs) >= 32:
                    self.tabs.pop(next(iter(self.tabs)))
                # Retain close records briefly to reject a late heartbeat.
                self.tabs[tab] = (sequence, now + LEASE_SECONDS, opened)
            self._publish()
        return {}

    def startup(self, request=None):
        with self.lock:
            mode = self.startup_mode()
            pending = self._active_request(mode)
            previous = pending
            if request is not None:
                enabled = request.get('enabled')
                if set(request) != {'enabled'} or type(enabled) is not bool:
                    raise StudioError(400, 'invalid_startup', 'Choose automatic or manual Windows startup.')
                if mode is None:
                    raise StudioError(503, 'startup_unavailable', 'Windows startup status is unavailable.')
                if enabled == (mode == 'automatic'):
                    pending = None
                elif not pending or pending['enabled'] != enabled:
                    pending = {'id': uuid4().hex, 'enabled': enabled,
                               'expires_at': self.clock() + STARTUP_REQUEST_SECONDS}
                self.pending = pending
            try:
                self._publish()
            except OSError:
                self.pending = previous
                raise
            return {'mode': mode, 'pending': pending}
