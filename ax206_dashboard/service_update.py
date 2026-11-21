"""Explicit local service updates with private snapshots and recoverable rollback."""

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
from uuid import UUID, uuid4

from ax206_dashboard.integrity import ordinary, verify
from ax206_dashboard.service_backup import backup, restore, _files
from ax206_dashboard.service_data import read_json, write_json


TERMINAL = {'committed', 'rolled-back', 'refused'}


@contextmanager
def maintenance_lock(path):
    """A separate admin-only lock; never hold the engine's output lock at startup."""
    if path.exists():
        ordinary(path)
    with path.open('a+b') as stream:
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            if stream.read(1) == b'':
                stream.write(b'0')
                stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                yield
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)


def transaction_id(value):
    if not isinstance(value, str) or UUID(value).hex != value:
        raise ValueError('Use the exact transaction identifier printed by upgrade.')
    return value


class Update:
    def __init__(self, backend, identifier=None):
        self.backend = backend
        self.identifier = transaction_id(identifier) if identifier is not None else uuid4().hex
        self.directory = backend.history / self.identifier
        self.runtime = backend.runtime_history / self.identifier
        self.journal = self.directory / 'transaction.json'
        self.record = None

    def save(self, phase):
        self.record['phase'] = phase
        write_json(self.journal, self.record)

    def _restore_data(self):
        snapshot = self.directory / 'snapshot'
        manifest = read_json(snapshot / 'backup.json')
        verify(snapshot, manifest['files'], exclude=('backup.json',))
        # A fresh attempt directory makes interrupted partial restoration retryable.
        attempt = self.directory / ('restore-' + uuid4().hex)
        restored = restore(snapshot, attempt / 'data', offline=True)
        # restore() rebases a staging copy. The installed root has not moved.
        shutil.copyfile(snapshot / 'config/service.json', restored / 'config/service.json')
        displaced = attempt / 'displaced'
        displaced.mkdir()
        for name in ('config', 'state', 'library'):
            target = self.backend.data / name
            if target.exists():
                ordinary(target)
                target.rename(displaced / name)
            (restored / name).rename(target)
        self.backend.permissions()
        if _files(self.backend.data) != manifest['files']:
            raise ValueError('Restored private data does not match the offline snapshot.')

    def _rollback(self):
        if self.record['snapshot_ready']:
            snapshot = self.directory / 'snapshot'
            verify(snapshot, read_json(snapshot / 'backup.json')['files'], exclude=('backup.json',))
        self.save('rolling-back')
        self.backend.stop()  # Failure here never permits replacing a live runtime.
        self.backend.restore_runtime(self.runtime)
        if self.record['snapshot_ready']:
            self._restore_data()
        if self.record['was_running']:
            self.backend.start()
            self.backend.ready(self.record['identity'])
        self.save('rolled-back')

    def upgrade(self, package, *, wheelhouse=None):
        backend = self.backend
        backend.guard()
        backend.secure(backend.history)
        backend.secure(backend.runtime_history)
        with maintenance_lock(backend.history / 'maintenance.lock'):
            for directory in backend.history.iterdir():
                if directory.is_dir():
                    ordinary(directory)
                    journal = directory / 'transaction.json'
                    if journal.exists() and read_json(journal).get('phase') not in TERMINAL:
                        raise ValueError(f'Recover pending transaction {directory.name} before upgrading.')
            backend.secure(self.directory, new=True)
            backend.secure(self.runtime, new=True)
            self.record = {'version': 1, 'platform': backend.platform, 'identifier': self.identifier,
                           'data': str(backend.data), 'runtime': str(backend.runtime),
                           'was_running': backend.running(), 'snapshot_ready': False,
                           'identity': read_json(backend.data / 'state/agent-identity.json')}
            self.save('preparing')
            stopped = False
            try:
                release = backend.prepare(Path(package), self.runtime, wheelhouse)
                self.record['candidate_commit'] = release['source_commit']
                self.save('prepared')
                backend.stop()
                stopped = True
                self.save('snapshotting')
                backup(backend.data, self.directory / 'snapshot', offline=True)
                self.record['snapshot_ready'] = True
                self.save('promoting')
                backend.promote(self.runtime)
                backend.permissions()
                backend.start()
                backend.ready(self.record['identity'])
                if not self.record['was_running']:
                    backend.stop()
                self.save('committed')
            except BaseException:
                if stopped:
                    try:
                        self._rollback()
                    except BaseException as recovery_error:
                        self.save('recovery-required')
                        raise RuntimeError(f'Upgrade failed; recovery required for {self.identifier}.') from recovery_error
                else:
                    # Preparation/stop failed before runtime or private-data replacement.
                    self.save('refused')
                raise
        return self.identifier

    def rollback(self, *, restore_snapshot=False):
        backend = self.backend
        backend.guard(recovery=True)
        ordinary(backend.history)
        ordinary(self.directory)
        with maintenance_lock(backend.history / 'maintenance.lock'):
            self.record = read_json(self.journal)
            if (type(self.record.get('version')) is not int or self.record['version'] != 1
                    or type(self.record.get('was_running')) is not bool
                    or type(self.record.get('snapshot_ready')) is not bool
                    or self.record.get('platform') != backend.platform
                    or self.record.get('identifier') != self.identifier
                    or self.record.get('data') != str(backend.data)
                    or self.record.get('runtime') != str(backend.runtime)):
                raise ValueError('The transaction does not describe this managed installation.')
            if self.record['phase'] in ('rolled-back', 'refused'):
                return
            if self.record['phase'] == 'committed' and not restore_snapshot:
                raise ValueError('Rollback restores older private data; explicitly pass --restore-snapshot.')
            # Never roll back an old transaction across a newer update.
            for directory in backend.history.iterdir():
                other = directory / 'transaction.json'
                if directory != self.directory and directory.is_dir() and other.exists():
                    if other.stat().st_mtime_ns > self.journal.stat().st_mtime_ns:
                        raise ValueError('A newer transaction exists; recover the latest update first.')
            self._rollback()
