# S006.T003 disposable clean-installer verification

2026-11-21. User requested autonomous completion where possible. This follow-up
starts at merged !4 on integration `codex/s005-browser-authoring` (`5a7a609`).
The separate implementation commit `16267b1` permits a clean corrected Linux
candidate; this evidence unit records actual execution, including failed probes.
The task remains in progress because native hardware gates are not available.

See [operator procedure](../../docs/clean-install-verification.md) and
[allowlisted results](S006-clean-install-verification.json).

## Windows

Fresh Windows 11 Sandbox build 26100, private Python 3.14.3, clean candidate
`5a7a609`. Networking, clipboard, vGPU and device redirection disabled; explicit
read-only copied input and new writable output mappings only. No host service,
data, browser profile or USB mapping. The runner requires the fresh guest
account, administrator authority, different host name and absent registration,
runtime and data before modifying anything.

Actual SCM install registered Manual/stopped; duplicate installation was refused.
LocalService plus enabled service SID, one imported draft, stable installation
identity and authenticated loopback Browser Studio passed. Fresh SCM PIDs were
7148, 6624 after restart, and 6724 after retained-data uninstall/reinstall.
Durable config/state/library bytes matched. Final service/runtime removed,
private data retained, guest shut down. A first trial also passed before the
configuration's vGPU tag capitalization was corrected; the recorded second trial
uses the documented `vGPU` spelling. Native GUI capture was unavailable; the
guest-written summary and assertions establish the outcome.

## Linux

Fresh AlmaLinux 10.3 root from signed official packages, systemd 257 and Python
3.12.16; nspawn PID 1/private network/private `/run` under WSL2 kernel 6.18.58.1.
Offline exact dependency wheels. Clean corrected candidate `16267b1`, built on
Windows with `source_dirty=false`. No USB exposure. A guest-only udev condition
override permits its control daemon on read-only `/sys`; this is not physical
udev/device qualification. The WSL host service was never started for this test.

Early probes exposed outer WSL virtualization detection and a missing test-only
utility. The marker check and POSIX subprocess identity drop corrected the
harness. A subsequent fresh guest found application directories/files mode
0777 from Windows bundle copying: the service account could modify code. The
installer now recursively normalizes root ownership and non-writable modes,
without following interpreter symlinks. The test fails when normalization is
reverted and passes after restoration.

The next fresh guest installed protected code and reached readiness but the
probe incorrectly required HTTP 200 for session creation, which correctly returns
201. That assertion was fixed and covered using the real loopback HTTP server.
The final fresh guest passed the entire lifecycle: account/config/paths/scoped
rule, duplicate refusal, exact dependencies, engine PID 190, restart PID 204,
combined PID 219, global output-lock exclusion/release, unpaired-agent refusal
and engine recovery PID 246. All processes ran as UID 998, with no local panels.
UUID stayed stable; uninstall removed unit/udev/tmpfiles registration and retained
runtime/private bytes. Fresh installation over retained data was refused.

All four task guests are powered off; `machinectl list` reports no machines.
The retained outer Linux test runtime also had mode 0777. It was hardened in
place; every runtime/private-data byte and inactive/disabled unit state matched.
Application mode became 0755. No legacy WSL agent was stopped.

## Preservation and remaining gates

Final full Windows suite: **654 passed, 5 platform skips** across all 659 tests
in bounded isolated groups. Focused Linux compatibility/lifecycle/installer suite:
**86 passed, 1 Windows skip**. All group exits were zero. The environment's
auto-loaded anyio plugin emits a pytest deprecation warning; no test failed.
Reverted permission normalization: the Linux runtime regression fails; restored
normalization passes. Sandbox mapping/guest refusal and real HTTP 201/401 paths
are included in the final suite.

Read-only final Windows audit compared registration and config/state/library to
both prior offline backups: exact matches. Each AX206 acknowledged at least two
fresh frames, with one connected paired agent. The production runtime and Manual
startup were not replaced. No workstation/distro reboot occurred.

Remaining: all native macOS launchd/install/boot/metrics/pairing/USB and runtime
upgrade/rollback; physical Linux cold boot/direct USB/replug; candidate Windows
cold boot; automatic installer upgrade/rollback, additional platform/architecture
coverage and signing/distribution. Disposable userspace and manual runtime
handover do not close these gates. No Mac or independent Linux USB host exists
in this environment. No release tag/feed was published. `main` is still the old
S001 baseline; continuing development requires the integration branch, or this
follow-up branch for these changes.
