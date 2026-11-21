"""Fail-closed rehearsal order shared by native service verification tools."""


def exercise(backend, report):
    """Return only after restoring and checking the original supervisor state."""
    backend.prepare()
    report['checks'] = {}
    try:
        report['checks']['original_before'] = backend.observe('original')
        backend.stop()
        backend.snapshot()
        for build, phase in (('previous', 'previous_copy'), ('candidate', 'upgrade'),
                             ('candidate', 'candidate_restart'), ('previous', 'rollback')):
            backend.start(build)
            report['checks'][phase] = backend.observe(build)
            backend.stop()
            backend.persist(report)
        report['checks']['rejected_startup'] = backend.reject_startup()
        backend.start('previous')
        report['checks']['recovery_after_rejection'] = backend.observe('previous')
        backend.stop()
        report['rehearsal_passed'] = True
    finally:
        # Never condition restoration on a successful install, snapshot or readiness.
        try:
            backend.restore()
            report['checks']['original_after'] = backend.observe('restored')
            report['original_restored'] = True
        finally:
            backend.persist(report)
    report['result'] = 'passed'
    backend.persist(report)
