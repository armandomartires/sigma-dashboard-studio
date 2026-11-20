# S006.T002 macOS source candidate evidence

Date: 2026-11-20. This records implementation and portable verification, not
native macOS acceptance or sprint closeout. The user confirmed **no Mac is
available**. [T002](../tasks/S006.T002_MacOSInstallation.md) remains in progress.

## Candidate scope

- System-domain launchd plist with dedicated non-login user/group, explicit
  argument arrays, no desktop dependency, restrictive umask and crash throttle.
- Root-owned code/configuration and separate service-owned private data.
  Root-owned supervisor-log namespace prevents service-owned path replacement.
- Runtime releases are built at their final paths from a trusted base Python.
  Update retains previous releases and data, stops the old owner before
  switching, and restores its prior runtime/job when activation fails.
- Stable host/output lock inodes; no kernel extension, blanket USB permission,
  SIP/TCC change, credential enrollment or LAN operator endpoint is installed.
- Shared role dispatch retains Linux coverage. The Mac wrapper records
  initializing/running/connecting/stopped/failed phases and releases its host
  lock on failure. Agent connecting is not a paired-connection assertion.
- Native-reader code covers Mach CPU/VM accounting, sysctl core/thread counts
  and capacity, OS uptime and root-volume statvfs. Unsupported GPU/VRAM,
  temperature/fan and network inventory remain unavailable. The root-volume
  source does not borrow Windows C: identity.

## Portable results

The full Windows suite passed **608 tests**, with **three POSIX/Linux-only
skips**, across isolated processes. Group counts were 82, 139, 76, 99, 113,
78, 8 and 13 passes. Engine and Windows-service subprocess tests ran in their
own processes. The shorter base Python executable and venv dependencies
avoided the previously documented Windows startup command-length limit.

The macOS candidate contributes 25 checks (24 passed/one POSIX skip on
Windows). They cover property-list structure, path spaces, non-root account
selection, unsafe interpreter/account refusal, update activation/metadata
failure rollback, retained credentials/releases, modified job refusal,
unload/lock ordering, mismatched host UID, fixture counter accounting at 4K
and 16K page sizes, unavailable native reads and non-Mac qualification refusal.

WSL ran all **25 candidate checks plus 10 Linux regressions**. This includes
actual POSIX flock exclusion/release and symlink rejection. It does not
execute Mach APIs, Directory Services, launchctl or IOKit. No hardware driver
or installed service configuration was changed during these tests.

A portable zero-panel Mac-wrapper test exercised the real shared engine and
loopback server using the workstation's own telemetry. It initialized,
reported zero saved panels and stopped cleanly. It is explicitly not Mac
engine-hosting qualification.

An initial test used the shared Python time module as a finite mock clock;
background sampling consumed it. The fixture now has a module-local clock;
the complete affected group was rerun successfully. The rollback regression
also fails when its partial-switch recovery path is reverted to ordinary
manifest-validated Stop, and passes after restoration.

The builder produced an inspectable source bundle with application assets,
fonts, installer, qualification tool, documentation and reference plist.
The reference plist parses with plistlib; native plutil/launchd validation is
not claimed. The native tool refuses Windows/Linux and creates no successful
native report there. Boot evidence requires the same installation and a
different valid kernel boot-session UUID; missing/unrelated baselines fail.

## Native gates still open

1. Install on a Mac and verify Directory Services account creation, actual
   filesystem/ACL/base-interpreter permissions, target dependencies and launchd.
2. Verify pre-login cold boot and saved assignment restore; verify restart,
   stopping, retained-data uninstall and real update/rollback failures.
3. Pair/revoke a real peer, verify fresh telemetry and independent remote output.
4. Record actual OS, CPU architecture, Python/dependency versions and source
   availability; qualify Intel and Apple Silicon separately.
5. Verify non-root AX206 discovery/transfer, detach/replug, session release and
   restart on a Mac. USB permission/driver behavior is independent of hosting.

The [guide](../../docs/macos-service.md) and bundled native evidence tool describe
the procedure. Signing/notarization, dependency locking and the cross-version
release matrix remain S006.T003. The Windows service stays the production
output owner; the Linux rehearsal installation remains stopped/disabled.
