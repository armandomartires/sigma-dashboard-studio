"""macOS process-independent advisory ownership; lock files are installer-owned."""

from contextlib import contextmanager
import os
import stat

from ax206_dashboard.macos_paths import OUTPUT_LOCK


@contextmanager
def macos_output(path=OUTPUT_LOCK):
    import fcntl
    # Never create, follow a symlink or unlink the shared installer-owned inode.
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('The service lock must be an ordinary file.')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError('AX206 ownership already belongs to another engine or agent.') from exc
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
