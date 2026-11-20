"""One advisory USB owner across Linux engine and agent installations."""

from contextlib import contextmanager
from pathlib import Path


@contextmanager
def linux_output(path=Path('/run/lock/ax206-dashboard.lock')):
    import fcntl
    # Provisioned by tmpfiles; never unlink it (which could split ownership).
    with path.open('a') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError('AX206 output already belongs to another engine or agent.') from exc
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)
