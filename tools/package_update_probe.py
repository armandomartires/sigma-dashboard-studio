"""Exercise real package transactions only after a disposable guest guard passed."""

import json
from pathlib import Path
import subprocess

from ax206_dashboard.integrity import inventory
from ax206_dashboard.release import check
from ax206_dashboard.service_backup import _files
from ax206_dashboard.service_data import read_json
from ax206_dashboard.service_update import Update


def exercise(backend, package, observe, *, wheelhouse=None):
    def code():
        if backend.platform == 'Windows':
            site = backend.runtime / 'Lib/site-packages'
        else:
            site = Path(subprocess.check_output([str(backend.runtime / 'bin/python'), '-I', '-B', '-c',
                'import sysconfig; print(sysconfig.get_path("purelib"))'], text=True).strip())
        return inventory(site / 'ax206_dashboard')

    original = _files(backend.data)
    previous_code = code()
    update = Update(backend)
    update.upgrade(package, wheelhouse=wheelhouse)
    upgraded = observe()
    if update.record['phase'] != 'committed' or code() == previous_code:
        raise ValueError('A different candidate runtime was not committed.')
    Update(backend, update.identifier).rollback(restore_snapshot=True)
    rolled_back = observe()
    if code() != previous_code or _files(backend.data) != original:
        raise ValueError('Explicit package rollback did not restore runtime/data bytes.')

    class FailedStartup(type(backend)):
        fail_once = True

        def start(self):
            if self.fail_once:
                self.fail_once = False
                config = self.data / 'config/service.json'
                config.write_text(json.dumps({**read_json(config), 'version': 999}))
                (self.data / 'state/injected-upgrade-failure.json').write_text('{}')
            return super().start()

    failed = Update(FailedStartup())
    try:
        failed.upgrade(package, wheelhouse=wheelhouse)
    except (OSError, ValueError, subprocess.CalledProcessError):
        if failed.record['phase'] != 'rolled-back':
            raise
    else:
        raise ValueError('Injected invalid candidate configuration unexpectedly started.')
    recovered = observe()
    if code() != previous_code or _files(backend.data) != original:
        raise ValueError('Automatic failure rollback did not restore runtime/data bytes.')
    return {'candidate_commit': check(package)['source_commit'], 'upgrade': upgraded,
            'explicit_rollback': rolled_back, 'failed_start_automatic_recovery': recovered,
            'previous_runtime_and_private_bytes_preserved': True}
