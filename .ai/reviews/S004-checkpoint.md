# S004-checkpoint

**Date**: 2026-11-20
**Sprint completed**: `S004_PairedAgents` — documented workstation scope accepted and closed.

## State of the project

All four S004 acceptance scopes are implemented, reviewed and locally committed. The installed
Windows service and persistent AlmaLinux 10 WSL2 agent drive the saved Windows +
Linux CPU/RAM dashboard on both calibrated AX206s. The approved acceptance tier
is this workstation; independent physical hosts and Linux USB are not certified.

## What changed this sprint

[Roadmap](../30.ROADMAP.md): encrypted enrollment/revocation, agent-qualified
telemetry, revisioned remote frames and browser host/source/target selection.

| Task | Accepted evidence |
|---|---|
| [T001](../tasks/S004.T001_PairAndRevoke.md) | Same-name identities, invitation expiry/replay, private credentials, revocation and operator/agent permission separation. |
| [T002](../tasks/S004.T002_RemoteTelemetry.md) | Native Windows/Linux metrics, ordering and gap handling, bounded histories and persisted nested/secondary bindings. |
| [T003](../tasks/S004.T003_RemoteOutput.md) | Independent sinks, negotiated frames, newest-only queues, session/revision fences, offline Stop and retained identity. |
| [T004](../tasks/S004.T004_TwoHostQualification.md) | Real WSL telemetry and both AX206s under LocalService; interruption and installed-service restart recovery. |

The [development review](S004-development-review.md) owns the resolved code
findings and measurements. The [installed-service review](S004-installed-service.md)
owns the actual service-account and persistent-pairing qualification observations.

Final closeout verification:

- Full suite: **571 passed**. After final Owner Rights hardening, the affected
  pairing/service/remote-panel suite passed **33 tests**. The prior ACL snapshot
  fails the required Owner Rights assertion; the superseded-frame negative
  control also fails at the expected assertion. Normal sources remain intact.
- Python compilation, browser JavaScript syntax, staged whitespace and credential
  checks pass. Runtime secrets, libraries, logs, certificates and private reports
  remain outside version control.
- The previously recorded negative controls fail at revocation, sample ordering
  and superseded frame claims, with normal source restored in each test process.
- Final review fixed implicit shared-account owner rights: explicit service
  access remains, while owner permission editing is restricted. The installed
  pairing module and data ACLs were updated, then both dashboards and fresh WSL
  telemetry recovered after restart. Native evidence is in the ignored
  `.ai/tmp/S004-closeout-owner-deploy/report.json`.

Repository reconciliation: the prerequisite S002/S003 snapshot was never
committed separately. The T001 closeout commit records that verified baseline
and complete protocol/runtime foundation; T002 and T003 record their acceptance
gates, and T004 records qualification tooling and this closeout. This preserves
the existing working changes without fabricating earlier development history.
Earlier sprint brief statuses are not promoted by the S004 closeout.

## Open risks / known gaps

- [Risk register](../40.RISK_REGISTER.md): port-based USB identity remains an
  operator constraint; the configured WSL network/certificate lifecycle needs
  explicit maintenance when its scope changes.
- Independent-machine LAN, direct Linux USB and Linux boot/service packaging
  remain deferred in the roadmap. These are qualification limits, not claims
  that the workstation milestone is incomplete.
- Browser authoring remains S005 and is not started. No website publication or
  automatic service/agent startup policy is added by this closeout.

## Confidence assessment

Accepted for the documented Windows/WSL2 workstation. Real installed-service
recovery and driver acknowledgements back the physical claims; fake-driver
contracts back routing/fencing cases. Save the reviewed work in task-labelled
commits. The user explicitly authorized publication to the configured GitLab
repository; closeout includes confirming that the remote branch head matches
the final local commit.
The user requested stopping after S004; running dashboards remain untouched.
