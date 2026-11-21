"""A rejected or interrupted boot probe must always restore the original owner."""

from xml.etree import ElementTree as ET

import pytest

from tools.boot_verification_steps import verify
from tools.qualify_windows_boot import task_xml


@pytest.mark.parametrize('phase', ['confirm_boot', 'observe_candidate', 'audit_original', None])
def test_boot_probe_unconditionally_restores_and_audits(phase):
    events = []
    class Backend:
        def __getattr__(self, name):
            def call(*args):
                events.append(name)
                if name == phase:
                    raise ValueError('injected')
                return {'verified': True}
            return call
    report = {}
    if phase:
        with pytest.raises(ValueError):
            verify(Backend(), report)
        assert report['result'] == 'failed'
    else:
        verify(Backend(), report)
        assert report['result'] == 'passed'
    assert events.index('restore_original') < events.index('audit_original') < events.index('finish')
    assert 'persist' in events


def test_failed_restoration_never_claims_boot_success():
    class Backend:
        confirm_boot = lambda self: None
        observe_candidate = lambda self: {'writes': True}
        restore_original = lambda self: (_ for _ in ()).throw(OSError('restore failed'))
    report = {}
    with pytest.raises(OSError, match='restore failed'):
        verify(Backend(), report)
    assert report['result'] == 'failed'


def test_boot_task_is_disabled_system_only_and_uses_protected_program_path(tmp_path):
    root = ET.fromstring(task_xml(tmp_path / 'python.exe', tmp_path / 'boot.py', tmp_path / 'private'))
    ns = {'t': 'http://schemas.microsoft.com/windows/2004/02/mit/task'}
    assert root.findtext('t:Settings/t:Enabled', namespaces=ns) == 'false'
    assert root.findtext('t:Principals/t:Principal/t:UserId', namespaces=ns) == 'S-1-5-18'
    assert root.findtext('t:Principals/t:Principal/t:RunLevel', namespaces=ns) == 'HighestAvailable'
    assert root.find('t:Triggers/t:BootTrigger', ns) is not None
    assert root.findtext('t:Actions/t:Exec/t:Command', namespaces=ns) == str(tmp_path / 'python.exe')
    assert 'after-boot' in root.findtext('t:Actions/t:Exec/t:Arguments', namespaces=ns)
