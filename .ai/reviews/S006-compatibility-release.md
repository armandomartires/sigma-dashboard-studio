# S006.T003 compatibility and release candidate evidence

2026-11-21. **Partial acceptance; release promotion remains open.**
See the [support matrix](../../docs/release-verification.md) and the
[machine-readable summary](S006-compatibility-matrix.json).

## Baseline and scope

User confirmed !2 merged. Refreshed integration head `1b53a8e` contains T002
`2ad3c51`; T003 branches from that integration head, not the obsolete `main`.
Windows 11 build 26300 AMD64, Python 3.14.3 and AlmaLinux 10 x86_64 WSL2 kernel
6.18.58.1, Python 3.12.15 supply the available hosts. No Mac is available.

## Reproduced contracts

`tools/verify_compatibility.py --output NEW_PRIVATE_EVIDENCE --ref 10bb903 --ref
c0629ad --ref 2ad3c51` passed all 16 engine/agent combinations on each host.
The tool exports recorded packages and runs each side in a separate interpreter
with real TLS, ephemeral credentials and fake output. It proves version refusal,
negotiated permissions, telemetry zero/unavailable, reconnect session fencing,
frame poll/claim/result, Stop fencing and revocation. Fake sink delivery is not
a physical AX206 or native macOS qualification.

Each of the four builds read the legacy library and a restored rollback copy on
each host. The candidate converted legacy pushed state to explicit assignments
without replacing the different draft. UUID, pre-snapshot accepted/revoked peers,
nested/secondary bindings and unchanged library/state bytes survived restore.
No new runnable schema or automatic downgrade was introduced. The v2 export
remains an interchange snapshot. Candidate inventories in the two final matrix
reports match after excluding Python bytecode.

The Windows private runtime also completed the full mixed-build rehearsal using
its copied Python/dependencies. Fresh exact-pin Linux venv installation and
`pip check` passed. Final Windows private-runtime and fresh Linux copied-package
smokes started a zero-output engine and browser, stopped cleanly, then backed up
and restored their isolated identities. No SCM/systemd registration was changed.

All three final builders passed file inventory verification. Windows contains a
private runtime and resolved dependency record; Linux/macOS are source bundles.
Provenance correctly marks builds made before the task commit as dirty; rebuild
from the clean commit before distribution. Checksums and version pins do not
establish signing or dependency authenticity.

## Regression and mutation

- Full Windows collection: **636 tests**. Consolidated result after isolated
  reruns and final new tests: **632 passed, 4 skipped**.
- The suite was divided into six file groups plus independent engine and Windows
  service modules, using base Python with the venv's packages to avoid the known
  workstation startup-command length issue. Mixed Tk/background-engine groups
  initially failed one macOS wrapper readiness timeout and one assignment-engine
  timeout, accompanied by Tk deallocator/main-loop warnings. Complete affected
  groups were rerun without those engine modules: **78 passed** and **99 passed**.
  The affected modules passed separately: macOS candidate plus release checks
  initially **47 passed/1 skipped**, engine assignments plus paired service
  **9 passed**. No product timeout was weakened.
- Final `tests/test_release.py`: **24 passed/1 POSIX fixture skipped** on Windows,
  **25 passed** on Linux. Linux's other focused platform/legacy tests previously
  passed; unique focused Linux coverage totals **64 passed**. This is not a full
  Linux desktop/Tk suite or Mac-native testing.
- Temporarily restoring the loose pre-task schema checks caused **2 failures**
  (`true` and `1.0` accepted as schema 1). Restoring the candidate returned
  **4 passed**. Original files were restored in `finally`; no mutation remains.
- Backup tests cover offline confirmation, no overwrite, internal TLS rebasing,
  source changes, tampering/missing/extra files, unknown backup versions, OS
  mismatch, traversal/nonportable names, size bounds and POSIX link/case collision
  refusal. Existing library/role regressions passed.

Local raw evidence is ignored under `.ai/tmp/t003-*` and WSL `/tmp/ax206-t003-*`.
Those directories contain private temporary keys/state and must not be committed.
Only the allowlisted summary above is publishable.

## Remaining acceptance

No qualified cross-platform release, tag, feed or automatic download is published.
Native macOS install/update/rollback/uninstall, launchd/boot/permissions, live
counters and USB remain unqualified. Independent Linux cold boot/direct USB and
native candidate supervisor replacement/rollback remain open. The Windows S005
service is still Running and owns the two AX206s. The Linux test service remains
stopped/disabled; the separate legacy WSL telemetry installation is untouched.
Post-snapshot revocations must be reconciled before rollback listener exposure.

The task remains in progress until native gates and publication are satisfied.
