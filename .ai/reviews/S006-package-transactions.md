# S006.T003 local installer transactions and boot preparation

2026-11-21. User placed macOS on hold and requested the remaining work.
Windows/Linux local package transactions are implemented and verified. See
[operator guide](../../docs/local-package-updates.md),
[boot procedure](../../docs/windows-boot-verification.md),
[allowlisted evidence](S006-package-transactions.json), and ADRs
[0012](../decisions/ADR-0012-local-service-update-transactions.md)/
[0013](../decisions/ADR-0013-internal-evaluation-distribution.md).

## Real installer/supervisor results

Windows Sandbox build 26100/Python 3.14.3 installed clean `5a7a609`, upgraded to
clean `d56bccb`, explicitly rolled back and automatically recovered from a
deliberately invalid configuration plus an introduced private file. Actual SCM
PIDs: 4112 baseline, 1276 upgraded, 1308 rollback, 1548 failure recovery. Previous
application-code inventory and private config/state/library matched; SCM account,
Manual startup, service SID and recovery policy were preserved. Retained-data
uninstall/reinstall also passed and the guest shut down. No USB exposure.

Fresh AlmaLinux 10.3 nspawn/Python 3.12.16 under WSL2 performed the same engine
transaction with `d56bccb`: PIDs 229/253/300. Original systemd policy and exact
previous application-code inventory/private bytes were preserved. The retained marked guest then
tested combined and paired telemetry/output agent roles against a real private
TLS peer. An initial inactive/disabled unit start exposed systemd collection:
reset-failed can return failure after the unit is unloaded. Clean `d0d9033`
fixes this case, retaining refusal for failed or unloadable units.

| Linux role | Candidate PID | Rollback PID | Failed-start recovery PID | Fresh TLS numeric sources |
|---|---:|---:|---:|---:|
| combined | 281 | 307 | 358 | Local engine; no remote assertion |
| telemetry-only agent | 420 | 444 | 493 | 6 in every phase |
| output-capable agent | 552 | 578 | 629 | 6 in every phase; zero physical USB |

Each role retained exact previous application/config/state/library bytes, installation
identity and credential bytes after both rollback routes, with unprivileged
service processes. The packaged Linux `upgrade.py` operator CLI also upgraded and
rolled back an initially stopped/disabled service; it stayed stopped/disabled and
restored exact previous code/private bytes. These extensions used a retained
disposable guest, not another fresh-host claim. All guest services were stopped,
their explicitly created registrations removed, and the guest powered off.
The outer WSL test service and separate legacy telemetry process were untouched.

The native runtime comparison hashes the `ax206_dashboard` application subtree;
the complete previous runtime is retained and restored by directory rename.
Candidate archives additionally verify every packaged runtime/dependency file.
The result key `previous_runtime_and_private_bytes_preserved` in the raw probe
summary has that explicit scope; it is not a hash audit of every previous DLL.

## Regression and negative checks

The initial complete Windows implementation suite passed 667 tests / 5 platform
skips. Final coverage is 677 passed / 8 skips across the full-suite shards and
targeted follow-ups. One shard encountered a Windows access error during fixture
atomic replacement; its entire 13-test file passed using a fresh temporary
directory. After the boot cleanup refinement, all six boot tests passed. Focused
Linux suite: 112 passed / 1 Windows skip. No application failure was reproduced
from the isolated fixture access error; it is recorded rather than hidden.

Disabling private-data restoration causes four failure-recovery tests to fail;
normal code passes. Reverting inactive-unit handling fails its regression, while
failed/unloadable reset-error tests still pass. Removing unconditional boot
restoration causes all four restoration checks to fail; current code passes.
Maintenance exclusion, foreign/stale/pending transaction refusal, corrupt backup
refusal before stopping, and interrupted data restoration retry are covered.

## Production preservation and prepared boot check

The first boot preparation helper exited after writing its offline snapshot,
before finishing setup. No reason was established from the captured output.
The durable recovery record restored the original service; registration and
private data matched exactly and both AX206s acknowledged fresh frames.
Preparation resumed from the verified snapshot without another Stop.

The SYSTEM boot task is registered and verified **disabled**. Its code/runtime
are below protected Program Files; private copied data, task XML and recovery
records are below protected ProgramData. The updated restoration helper was
copied only while the task was disabled and its SHA-256 checked. Current original
service remains Running/Manual. A final audit matches both earlier upgrade-trial
backups, verifies two fresh writes on each physical AX206 and one connected agent.
The live WSL agent's existing restart metadata was retained without credentials.
No workstation shutdown or reboot, no arming and no candidate boot occurred.

## Internal artifacts and remaining work

Two local evaluation archives were built from the exact tested Windows `d56bccb`
and Linux `d0d9033` packages. Every zipped member matches the package inventory;
external SHA256SUMS and a scope README accompany them. Archives contain code/docs
and packaged dependencies only. Private service/transaction/recovery material
was not archived. Packages retain their conservative build-time documentation;
this review is the later qualification record. Public signing requirements were
asked but no response received; keep the existing unsigned internal evaluation
mode, with no public release/tag/feed or production promotion.

Remaining active verification requires a coordinated full Windows shutdown and
manual power-on, plus an independent physical Linux host/panel for cold boot,
USB permissions/transfers and replug. The user subsequently confirmed that no
physical Linux host is available, so those checks are blocked on hardware.
macOS stays on explicit hold. Other architectures/OS versions,
unattended power-loss recovery and public signed production distribution remain
outside the tested internal candidate. !5 targets integration
`codex/s005-browser-authoring`; `main` still contains the old S001 baseline.
