"""Boot evidence is valid only after the original service is restored and audited."""


def verify(backend, report):
    report['result'] = 'failed'
    try:
        backend.confirm_boot()
        report['candidate'] = backend.observe_candidate()
    finally:
        backend.restore_original()
        report['original_restored'] = backend.audit_original()
        backend.finish()
        backend.persist(report)
    report['result'] = 'passed'
    backend.persist(report)
