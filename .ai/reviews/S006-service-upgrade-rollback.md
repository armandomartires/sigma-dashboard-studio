# S006.T003 native supervisor upgrade / rollback

2026-11-21. User authorized Windows and WSL verification with preservation and
restoration of the current Windows service and dashboards. The follow-up branch
starts at merged !3 (`f88e197`); the tested clean application candidates are the
T003 `e2ee51f` packages. Application code was not changed for these rehearsals.

See [operator procedure and limits](../../docs/service-upgrade-verification.md)
and [allowlisted results](S006-service-upgrade-rollback.json).

## Windows SCM

Original registration: LocalService with its dedicated SID, Manual start. Two
active assignments for `port:2:8.1` and `port:2:8.4`, no active Mosaic. The
original Program Files runtime and ProgramData config/state/library were retained;
only the service's executable/configuration command was temporarily switched.

The initial trial stalled in the previous runtime's atomic replacement probe.
A timed diagnostic stack identified Python 3.14 `tempfile.mkdtemp` retrying
access denial under the cloned library's protected nested DACL. It was a copied
installation permission error. Top-level inheritable grants did not reach
restored nested directories created with mode 0700. An elevated exact-SCM-PID
fallback recovered the original command and output; no source data or original
runtime payload was overwritten. The tool now grants the dedicated SID on every
restored object. It does not widen access to Users or unrelated LocalService
processes. Regression coverage checks nested directory and file grants.

The second complete trial passed with fresh SCM PIDs for each phase:

| Phase | PID | Both AX206 writes | Durable state |
|---|---:|---|---|
| Original before | 51380 | At least two per panel | Captured offline after Stop |
| Previous runtime / copied data | 43668 | At least two per panel | Exact copy baseline |
| Candidate upgrade | 9444 | At least two per panel | Preserved |
| Candidate restart | 52624 | At least two per panel | Preserved |
| Previous runtime rollback | 47212 | At least two per panel | Preserved |
| Invalid candidate startup | — | No successful phase claimed | SCM rejected and stopped |
| Previous runtime recovery | 18368 | At least two per panel | Preserved |
| Original runtime / original data restored | 25384 | At least two per panel | Original baseline matched |

Each successful phase verified actual executable identity, LocalService/SID and
read/write readiness. Final registration comparison includes ImagePath, account,
start mode, delayed-start presence, SID type and recovery configuration. Original
config/state/library bytes matched exactly. A final read-only audit compares both
trials' offline baselines and rechecks fresh writes on each physical panel.

## WSL systemd

AlmaLinux 10 WSL2, Python 3.12.15. A fresh root-owned pinned candidate venv and
private data clone were tested in a uniquely named systemd unit as UID 997.
The existing Linux service remained inactive/disabled throughout.

Previous copied baseline, candidate upgrade, candidate restart, previous rollback
and rejection recovery ran as PIDs 76429, 76486, 76543, 76599 and 76699. Every
phase restored the same installation UUID, browser, independent draft and pushed
single-panel/Mosaic fixture state. Invalid configuration startup failed with no
remaining main PID. Fixture panels stayed unattached; no Linux USB claim is made.

The temporary unit was stopped/removed. Original unit hash, enablement, active
state, configuration ownership/mode and data matched the pre-rehearsal snapshot.
The separate legacy WSL agent and original test installation were untouched.

## Regression / remaining gates

Native sequences passed. Full Windows regression: **641 passed, 4 skipped**
across 12 isolated file groups, all successful; **645 tests collected**. Engine,
macOS wrapper, paired-service and new tool tests ran separately from preceding Tk
UI tests to avoid the known interpreter/finalizer interference. Focused Linux
platform, legacy, backup and tool coverage: **72 passed, 1 Windows-only skip**.
The new recovery-order/ACL tests passed **9/9** on Windows.

Fails when reverted: omitting the unconditional original-service restoration
made all **6** injected-failure cases fail. Restoring the implementation returned
**9 passed**. This mutation used fake backends only; it did not touch live service
state. Original source bytes were restored in a finally block.

No clean candidate installer replacement,
independent physical Linux cold boot/direct USB, native macOS, or automatic
installer rollback qualification follows from these runtime handovers. No
release is promoted. S006 remains in progress with those gates explicit.
