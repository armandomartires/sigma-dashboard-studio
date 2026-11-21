"""Restoration is mandatory even when native rehearsal stages fail."""

import pytest
import importlib
import os
from pathlib import Path

from tools.service_upgrade_steps import exercise


class Backend:
    def __init__(self, failure=None):
        self.failure = failure
        self.events = []

    def event(self, name):
        self.events.append(name)
        if name == self.failure:
            raise OSError('injected verification failure')
        return {'verified': True}

    def prepare(self): self.event('prepare')
    def observe(self, build): return self.event('observe-' + build)
    def stop(self): self.event('stop')
    def snapshot(self): self.event('snapshot')
    def start(self, build): self.event('start-' + build)
    def reject_startup(self): return self.event('reject')
    def restore(self): self.event('restore')
    def persist(self, report): self.event('persist')


def test_runtime_rehearsal_requires_every_phase_and_verified_restoration():
    backend, report = Backend(), {}
    exercise(backend, report)
    assert report['result'] == 'passed' and report['original_restored']
    assert set(report['checks']) == {'original_before', 'previous_copy', 'upgrade', 'candidate_restart',
                                    'rollback', 'rejected_startup', 'recovery_after_rejection', 'original_after'}
    assert backend.events.count('start-candidate') == 2
    assert backend.events.count('start-previous') == 3
    assert backend.events.index('restore') > backend.events.index('reject')


@pytest.mark.parametrize('stage', ['observe-original', 'snapshot', 'start-candidate',
                                  'observe-candidate', 'start-previous', 'reject'])
def test_failure_always_restores_original_service(stage):
    backend, report = Backend(stage), {}
    with pytest.raises(OSError):
        exercise(backend, report)
    assert 'restore' in backend.events
    assert 'observe-restored' in backend.events
    assert report['original_restored'] is True
    assert report.get('result') != 'passed'


def test_restore_failure_cannot_be_reported_as_success():
    backend, report = Backend('restore'), {}
    with pytest.raises(OSError):
        exercise(backend, report)
    assert report.get('result') != 'passed' and not report.get('original_restored')
    assert backend.events[-1] == 'persist'


@pytest.mark.skipif(os.name != 'nt', reason='Windows copied-data DACL grants')
def test_every_protected_restored_object_receives_service_rights(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'tools'))
    module = importlib.import_module('verify_windows_upgrade')
    layouts = tmp_path / 'library/layouts'
    layouts.mkdir(parents=True)
    assignment = layouts / 'assignments.json'
    assignment.write_text('{}')
    grants = []
    monkeypatch.setattr(module, '_access', lambda path, rights: grants.append((path, rights)))
    backend = module.Windows.__new__(module.Windows)
    backend.grant_tree(tmp_path / 'library', 'F')
    assert (layouts, '(OI)(CI)F') in grants
    assert (assignment, 'F') in grants
    assert set(path for path, _ in grants) == {tmp_path / 'library', layouts, assignment}
