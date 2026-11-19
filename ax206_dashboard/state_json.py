"""Atomic JSON state helpers shared by agents and the service."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import time


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write_json(path, value):
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, suffix='.json.tmp',
                                delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, indent=2, allow_nan=False)
            stream.write('\n')
        deadline = time.monotonic() + .5
        while True:
            try:
                temporary.replace(path)
                break
            except PermissionError as exc:
                # A concurrent Windows reader can briefly deny delete sharing.
                if getattr(exc, 'winerror', None) not in (5, 32, 33) or time.monotonic() >= deadline:
                    raise
                time.sleep(.025)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
