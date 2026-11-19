"""Remote frame fencing and independent delivery with fake driver sinks."""

from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
import time
from uuid import uuid4

import pytest

from ax206_dashboard.compatibility import DisplayRef
from ax206_dashboard.remote_output import RemoteOutputs, output_key, output_ref
from ax206_dashboard.studio_api import StudioError


def wait_for(check):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(.01)
    pytest.fail('Expected remote output state did not arrive.')


def test_independent_newest_frames_stop_reassignment_and_reconnect(tmp_path):
    broker = RemoteOutputs(tmp_path)
    agent = str(uuid4())
    outputs = [{'driver': 'fake', 'device_key': key, 'width': 2, 'height': 1, 'pixel_format': 'rgb565-be'}
               for key in ('one', 'two')]
    broker.advertise(agent, outputs)
    keys = [output_key(DisplayRef(agent, 'fake', name)) for name in ('one', 'two')]
    assert output_ref(keys[0]) == DisplayRef(agent, 'fake', 'one')
    broker.reconcile(dict.fromkeys(keys, 1))
    bodies = [{'driver': 'fake', 'device_key': row['device_key']} for row in outputs]
    with ThreadPoolExecutor(3) as pool:
        slow = pool.submit(broker.submit, keys[0], b'aaaa', 1, lambda: False)
        healthy = pool.submit(broker.submit, keys[1], b'bbbb', 1, lambda: False)
        first = wait_for(lambda: broker.poll(agent, bodies[0])['frame'])
        second = wait_for(lambda: broker.poll(agent, bodies[1])['frame'])
        claim = {**bodies[1], **second}
        broker.claim(agent, claim)
        broker.acknowledge(agent, {**claim, 'written': True})
        healthy.result(timeout=2)
        assert not slow.done()
        # Stop while the first panel has not claimed its frame.
        broker.reconcile({keys[1]: 1})
        with pytest.raises(OSError):
            slow.result(timeout=2)
        with pytest.raises(StudioError):
            broker.claim(agent, {**bodies[0], **first})
        broker.reconcile({keys[0]: 2})
        current = pool.submit(broker.submit, keys[0], b'cccc', 2, lambda: False)
        replacement = wait_for(lambda: broker.poll(agent, bodies[0])['frame'])
        assert replacement['revision'] == 2
        broker.fence(agent)
        with pytest.raises(OSError):
            current.result(timeout=2)
        with pytest.raises(StudioError):
            broker.acknowledge(agent, {**bodies[0], **replacement, 'written': True})
        broker.advertise(agent, outputs)
        assert broker.poll(agent, bodies[0])['frame'] is None
    retained = RemoteOutputs(tmp_path)
    assert len(retained.panels()) == 2
    assert not retained.connected


def test_missing_outputs_retain_identity_but_not_connectivity(tmp_path):
    broker = RemoteOutputs(tmp_path)
    agent = str(uuid4())
    output = {'driver': 'ax206', 'device_key': 'port:2:8.1', 'width': 480, 'height': 320,
              'pixel_format': 'rgb565-be'}
    broker.advertise(agent, [output])
    broker.advertise(agent, [])
    assert len(broker.panels()) == 1 and not broker.connected
    with pytest.raises(ValueError, match='capabilities changed'):
        broker.advertise(agent, [{**output, 'width': 320}])


def test_newest_pending_frame_replaces_old_frame(tmp_path):
    broker = RemoteOutputs(tmp_path)
    agent = str(uuid4())
    broker.advertise(agent, [{'driver': 'fake', 'device_key': 'test', 'width': 1, 'height': 1,
                              'pixel_format': 'rgb565-be'}])
    key = output_key(DisplayRef(agent, 'fake', 'test'))
    broker.reconcile({key: 1})
    body = {'driver': 'fake', 'device_key': 'test'}
    with ThreadPoolExecutor(2) as pool:
        old = pool.submit(broker.submit, key, b'aa', 1, lambda: False)
        wait_for(lambda: broker.poll(agent, body)['frame'])
        new = pool.submit(broker.submit, key, b'bb', 1, lambda: False)
        with pytest.raises(OSError, match='newer frame'):
            old.result(timeout=2)
        frame = wait_for(lambda: broker.poll(agent, body)['frame'])
        assert b64decode(frame['pixels']) == b'bb'
        broker.acknowledge(agent, {**body, **frame, 'written': True})
        new.result(timeout=2)
