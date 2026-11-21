# S006 compatibility and release candidate

This is a tested **candidate**, not a qualified cross-platform release. No
release feed, signed installer, release tag or automatic update is published.
Native macOS testing is pending because no Mac is available. Independent Linux
cold boot and direct Linux USB remain pending. Application version `0.1.0` is
shared by these development builds; compatibility below refers to exact builds,
not an inferred range of semantic versions.

## Engine and agent builds

The reproducible `tools/verify_compatibility.py` rehearsal runs each side in a
separate process with its own package source. It uses real localhost TLS and a
fake two-pixel output sink, with no production credentials or physical USB.

| Engine / Agent | S004 `10bb903` | S005 `c0629ad` | T002 `2ad3c51` | T003 candidate |
|---|---|---|---|---|
| S004 `10bb903` | Pass | Pass | Pass | Pass |
| S005 `c0629ad` | Pass | Pass | Pass | Pass |
| T002 `2ad3c51` | Pass | Pass | Pass | Pass |
| T003 candidate | Pass | Pass | Pass | Pass |

All 16 combinations passed on Windows Python 3.14 and AlmaLinux 10 WSL2 Python
3.12. Checks cover enrollment, unsupported-protocol refusal, separately granted
telemetry/output permissions, old-session fencing, zero as valid telemetry,
explicit unavailable readings, frame poll/claim/result, Stop fencing and
revocation. This establishes wire compatibility for those builds on those hosts;
it does not establish macOS execution, direct USB or arbitrary future versions.

Each historical build also reopened the legacy nested/secondary-binding library,
and reopened an offline restored copy. Candidate migration created explicit
assignments from the old pushed session while preserving its different draft.
Restored installation UUIDs, accepted/revoked pairing records and library bytes
survived rollback reads. There is no new runnable data schema in T003.

## Platform, role, metric and output matrix

| Host | Engine / agent / combined | Metrics | Output driver | Install and upgrade evidence |
|---|---|---|---|---|
| This Windows workstation, x64 | Installed S005 LocalService engine/combined and paired WSL agent previously qualified; T003 isolated processes pass | Native CPU, RAM, uptime, drives and network; optional hardware-provider values require its supported sensors | Two physical AX206s qualified; initial wire checks use fake sinks, while the native follow-up verified candidate SCM writes on both panels and restored S005 | SCM runtime handover/restart/rollback and rejected-start recovery passed with both AX206s; original service restored. Fresh Windows 11 build 26100 Sandbox installer, Manual registration, LocalService/SID, restart, retained-data uninstall and reinstall passed. Candidate cold boot and automatic installer upgrade/rollback remain pending |
| AlmaLinux 10 WSL2, x64 | T001 systemd engine/agent/combined lifecycle qualified in WSL; T003 isolated processes pass | Native Linux CPU, memory, uptime and root-volume inventory; optional values depend on exposed sysfs | Linux engine to both Windows AX206s previously qualified. Direct Linux AX206 USB **unqualified** | Isolated WSL systemd runtime handover/restart/rollback and rejected-start recovery passed with fixture assignments. Fresh AlmaLinux 10.3 nspawn userspace installer, protected runtime, engine/combined lifecycle, unpaired-agent rejection, lock and retained-data uninstall passed. Shared WSL kernel, no USB; physical cold boot, direct USB and automatic installer upgrade/rollback remain pending |
| macOS Intel / Apple Silicon | Source candidate for launchd engine/agent/combined; **native unqualified** | CPU, memory, uptime and root-volume readers tested with fixtures only. GPU/VRAM, temperatures, fans and native network inventory unavailable | AX206 implementation packaged; native permissions, transfers, detach/replug **unqualified** | Source bundle/plist and rollback fixtures pass; native install, update, rollback, uninstall, boot and real counters all pending |

Unavailable metrics stay unavailable rather than borrowing another host's value.
Remote sources publish `fresh`, `unavailable` or `stale`, with absent numbers and
empty histories for unavailable/stale readings. Missing local devices and
unqualified platforms are not evidence of supported output. Other brands,
architectures and OS versions have no qualification in this matrix.

## Schema and rollback boundaries

| Data | Current contract | Upgrade / rollback rule |
|---|---|---|
| Agent wire | Protocol 1 | Unsupported negotiation is refused before enrollment |
| Service config, identity, pairing credential/authority | Version 1 | Preserve UUID, private credentials and revocations; reject unknown versions |
| Session, assignments, canvas, saved widget, style/defaults | Version 1 | Preserve nested compounds and qualified primary/secondary bindings. Session, assignment and canvas versions now reject booleans/floats |
| Remote output catalog | Validated unversioned bounded catalog | Preserve output identity; reconnect does not restore expired sessions or pending frames |
| Agent library export | `ax206-agent-library` version 2 | Read-only interchange snapshot; **not** a runnable service config/session or automatic v2 importer |
| Offline backup | `ax206-service-backup` version 1 | Same OS, trusted local data, staged restore only; no service/account registration |

Keep the previous runtime and a pre-upgrade offline backup. Stop the candidate
before rollback. Use a fresh restored tree with the previous runtime, validate
it, restore supervisor ownership/paths explicitly, then start one owner. An old
runtime must never be pointed at an unrecognized future schema. These tests do
not authorize destructive downgrade of an installed service.

## Offline private backup and restore

Run with the installation's administrator/root authority, after stopping **every**
service, desktop engine and agent that writes these directories. `--offline` is
the operator's confirmation, not an automatic stop or a distributed lock. The
tool detects file changes while copying; this does not replace stopping writers.

```text
python -B -m ax206_dashboard.service_backup backup ABSOLUTE_DATA_ROOT NEW_PRIVATE_BACKUP --offline
python -B -m ax206_dashboard.service_backup restore NEW_PRIVATE_BACKUP NEW_STAGING_ROOT --offline
```

The new destination is protected with the caller's private Windows ACL or POSIX
0700 directories/0600 files. It contains `config`, `state` and `library`, including
private credentials and browser access material. Keep it private and local.
Listener TLS certificate/key files must be inside `config`; external trust files
are refused. Logs, discovery records and transient host/verification reports are
excluded. File sizes and SHA-256 hashes, source stability, portable paths and
missing/changed/extra files are checked. Links, reparse points, special files and
case collisions are refused; inventories are bounded to 30,000 entries/2 GiB.
Checksums detect accidental corruption; they are not signatures or encryption.

Restore refuses an existing destination or a different OS. It preserves private
state/library bytes, rebases the fixed service paths and internal TLS paths,
validates the runnable library/configuration, and never starts anything. It does
not recreate SCM/systemd/launchd registrations, users, runtime binaries, ACL owners,
udev permissions or global output locks. Those require the platform lifecycle
guide and administrator review before promotion. A failed restore may leave an
incomplete private staging directory: discard it, never start it. Never run a
restored installation alongside its original UUID/credentials.
Revocations made after the snapshot are absent from a rollback: reconcile them
before exposing the restored listener to agents.

## Candidate packages and reproduction

Headless packages use exact candidate dependencies: Pillow 13.0.0, pyusb 1.3.1,
libusb-package 1.0.30.1 and importlib_resources 7.1.0. Windows builds reject a
different installed set; Linux/macOS installers request these exact versions.
This is version pinning, not a signed or hash-locked dependency supply chain.
macOS wheel installation remains untested. Python and native library provenance
are specific to the tested host/runtime, not universal binary portability.

The three builders create `release.json` with application version, source commit,
dirty-worktree marker, build host/Python, contract versions, dependency pins and
all packaged file hashes. The source commit plus dirty flag alone is not an
immutable build identity: use the file inventory, and rebuild from a clean task
commit before distribution. Windows also records the actual resolved dependency
versions in `runtime-versions.txt`; macOS retains `versions.txt` per native release.

```text
python -B tools/build_windows_service.py NEW_WINDOWS_PACKAGE
python -B tools/build_linux_service.py NEW_LINUX_BUNDLE
python -B tools/build_macos_service.py NEW_MACOS_BUNDLE
python -B -m ax206_dashboard.release NEW_PACKAGE
python -B tools/verify_compatibility.py --output NEW_PRIVATE_EVIDENCE --ref 10bb903 --ref c0629ad --ref 2ad3c51
```

Verify inventories before installation/execution; runtime bytecode or additional
files change an inventory. Linux/macOS bundles are source packages and include
Python code that must be trusted before executing the verifier or installer.
Keep the complete previous runtime as well as the data snapshot for rollback.
Rehearsal directories contain temporary keys and private copies; publish only
the allowlisted summary report, never those directories wholesale.

Actual Windows SCM and WSL systemd runtime upgrade, restart, rollback and
rejected-start recovery subsequently passed; see
[native supervisor verification](service-upgrade-verification.md). The original
Windows service and assignments were restored. This closes runtime handover on
these hosts. Subsequent [disposable clean-installer verification](clean-install-verification.md)
passed in Windows Sandbox and a fresh AlmaLinux 10.3 nspawn userspace under WSL2.
The latter exposed and fixed writable application modes imported from Windows.
It does not establish physical Linux boot or USB support. Windows retained-data
reinstall passed; the Linux fresh installer correctly refuses retained data.

Release promotion remains gated on native macOS acceptance, independent Linux
boot/direct USB, native macOS clean installer/platform/architecture coverage,
candidate cold boot and automatic installer upgrade/rollback, and a
signing/distribution decision. Passing the available supervisor and portable
checks does not close those gates.
