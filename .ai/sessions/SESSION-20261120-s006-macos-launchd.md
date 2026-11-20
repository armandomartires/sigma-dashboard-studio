# SESSION-20261120 — macOS launchd candidate

- Objective: Start S006.T002 and autonomously implement/verify macOS packaging.
- Context: S006 plan, merged T001, shared service/pairing contracts and Apple
  launchd/XNU primary references. The user confirmed no Mac is available.
- Work: Source-only launchd bundle, dedicated ownership, versioned runtime
  updates/rollback, retained-data uninstall, stable locks, shared role host,
  Mac metric readers and native-only evidence tooling.
- Decision: [ADR-0010](../decisions/ADR-0010-macos-launchd-ownership.md).
- Verification: [Candidate evidence](../reviews/S006-macos-launchd.md): full
  Windows suite, POSIX candidate/Linux regressions, zero-panel wrapper and a
  failing-when-reverted partial-switch rollback test. No Mac results claimed.
- Deviations: Artifact generator absent; brief authored directly. Native Mac
  boot, account/ACL, lifecycle, pairing, live metrics, updates and USB remain open.
- Handover: Supply actual Mac hardware and execute the task's native gates.
  T002 stays in progress; T003 release qualification has not started.
- Publication: On 2026-11-21, the user explicitly approved publishing this
  macOS branch to the configured GitLab repository; see the task's Status notes.
