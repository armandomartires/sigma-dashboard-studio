"""Independent pull/claim/write/result workers for agent-owned panels."""

from base64 import b64decode
from http.client import HTTPException
from threading import Event, Thread
import time

from ax206_dashboard.protocol_error import StudioError
from ax206_dashboard.screen_overlay import DRIVER as OVERLAY_DRIVER, MAX_OVERLAY_PNG, valid_overlay_raster


class AgentOutput:
    def __init__(self, client, session, agent):
        self.client, self.session, self.agent = client, session, agent
        self.stopped = Event()
        self.workers = {}
        self.overlay_peer_version = None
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
        body = {'agent_id': self.agent.agent_id, 'outputs': outputs}
        monitor_inventory = getattr(self.agent, 'overlay_inventory', None)
        if monitor_inventory is not None:
            from ax206_dashboard.screen_overlay import OVERLAY_VERSION, overlay_settings_for_version

            monitors = monitor_inventory()
            version = min(self.overlay_peer_version or 1, OVERLAY_VERSION)
            body['overlay_monitors'] = {key: overlay_settings_for_version(values, version)
                                        for key, values in monitors.items()}
            body['overlay_version'] = OVERLAY_VERSION if self.overlay_peer_version is None else version
        result = self.client.call('outputs', body, self.session)
        current = {(row['driver'], row['device_key']) for row in outputs}
        if monitor_inventory is not None:
            from ax206_dashboard.screen_overlay import DRIVER

            self.overlay_peer_version = result.get('overlay_version', 1)
            policies = result.get('overlays', {})
            if type(self.overlay_peer_version) is not int or self.overlay_peer_version < 1:
                raise ValueError('The server returned an invalid overlay version.')
            if not isinstance(policies, dict) or policies.keys() - body['overlay_monitors'].keys():
                raise ValueError('The server returned settings for an unknown monitor.')
            self.agent.set_overlay_policy(policies)
            for key, policy in policies.items():
                if policy is not None:
                    if policy['enabled']:
                        current.add((DRIVER, key))
                    else:
                        current.discard((DRIVER, key))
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
                    size = frame.get('image_size')
                    if size is not None:
                        if key[0] != OVERLAY_DRIVER or not valid_overlay_raster(size) or not 1 <= len(pixels) <= MAX_OVERLAY_PNG:
                            raise ValueError('Invalid overlay image.')
                    elif len(pixels) != 480 * 320 * 2:
                        raise ValueError('Frame size does not match the RGB565 output.')
                    claim = {**body, 'frame_id': frame['frame_id'], 'revision': frame['revision']}
                    self.client.call('frame-claim', claim, self.session)
                    if self.stopped.is_set() or stopped.is_set():
                        return
                    success = False
                    try:
                        reference = self.agent.display_ref(key[1])
                        cancelled = lambda: self.stopped.is_set() or stopped.is_set()
                        if size is None:
                            self.agent.show(reference, pixels, cancelled=cancelled)
                        else:
                            self.agent.show_overlay_frame(reference, pixels, tuple(size), cancelled=cancelled)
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
