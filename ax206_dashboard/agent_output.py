"""Independent pull/claim/write/result workers for agent-owned panels."""

from base64 import b64decode
from http.client import HTTPException
from threading import Event, Thread
import time

from ax206_dashboard.protocol_error import StudioError


class AgentOutput:
    def __init__(self, client, session, agent):
        self.client, self.session, self.agent = client, session, agent
        self.stopped = Event()
        self.workers = {}
        try:
            self.refresh()
        except BaseException:
            self.agent.close()
            raise

    def refresh(self):
        outputs = []
        for display in self.agent.discover_displays():
            if display.reference is None:
                continue
            ref = display.reference
            outputs.append({'driver': ref.driver, 'device_key': ref.device_key,
                            'width': 480, 'height': 320, 'pixel_format': 'rgb565-be'})
        if len(outputs) > 16:
            raise ValueError('Agent output supports at most 16 panels.')
        self.client.call('outputs', {'agent_id': self.agent.agent_id, 'outputs': outputs}, self.session)
        current = {(row['driver'], row['device_key']) for row in outputs}
        for key in tuple(self.workers):
            if key not in current:
                self.workers[key][0].set()
        for key in current:
            existing = self.workers.get(key)
            if existing and existing[1].is_alive():
                continue
            stop = Event()
            worker = Thread(target=self._run, args=(key, stop), daemon=True)
            self.workers[key] = (stop, worker)
            worker.start()

    def _run(self, key, stopped):
        body = {'agent_id': self.agent.agent_id, 'driver': key[0], 'device_key': key[1]}
        last = None
        while not self.stopped.is_set() and not stopped.is_set():
            try:
                frame = self.client.call('frame-poll', body, self.session)['frame']
                if frame is not None and frame['frame_id'] != last:
                    pixels = b64decode(frame['pixels'], validate=True)
                    if len(pixels) != 480 * 320 * 2:
                        raise ValueError('Frame size does not match the AX206 output.')
                    claim = {**body, 'frame_id': frame['frame_id'], 'revision': frame['revision']}
                    self.client.call('frame-claim', claim, self.session)
                    if self.stopped.is_set() or stopped.is_set():
                        return
                    success = False
                    try:
                        self.agent.show(self.agent.display_ref(key[1]), pixels,
                                        cancelled=lambda: self.stopped.is_set() or stopped.is_set())
                        success = not self.stopped.is_set() and not stopped.is_set()
                    except (OSError, RuntimeError, ValueError):
                        pass
                    last = frame['frame_id']
                    self.client.call('frame-result', {**claim, 'written': success}, self.session)
            except StudioError as exc:
                if exc.status in (401, 403):
                    return
            except (OSError, HTTPException):
                pass
            except (ValueError, KeyError, TypeError):
                return  # A malformed engine frame cannot reach the driver.
            stopped.wait(.1)

    def close(self):
        self.stopped.set()
        deadline = time.monotonic() + 5
        for stopped, worker in self.workers.values():
            stopped.set()
            worker.join(max(0, deadline - time.monotonic()))
        self.agent.close()
