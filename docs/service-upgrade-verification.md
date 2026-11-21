# Native supervisor upgrade and rollback verification

The S006 candidate passed **Windows SCM runtime handover with both physical
AX206s** and **AlmaLinux 10 WSL2 systemd runtime handover** on this workstation.
These checks exercise actual supervised processes, accounts and private data.
They do not establish an automated installer upgrade, independent Linux boot or
USB, or any native macOS support.

## Windows procedure and results

Run the checked-out tool from an elevated Windows administrator process:

```text
python -B tools/verify_windows_upgrade.py --package CLEAN_WINDOWS_PACKAGE --output NEW_PRIVATE_EVIDENCE_DIRECTORY
```

This tool is specific to the existing managed workstation service and calibrated
keys `port:2:8.1` and `port:2:8.4`. It requires the original service to be Running
as LocalService, checks its registered command, verifies a clean candidate package,
and retains both runtime payloads. It never uninstalls the original service or
overwrites its runtime. Output is briefly interrupted during handovers.

Before changing the service command it writes a private recovery record. After
stopping the service, it hashes and backs up config/state/library, restores a
separate private copy, and explicitly grants the dedicated service SID rights
to **every restored object**. Restored Windows directories created with mode
0700 have protected DACLs; a grant on the top directory alone is insufficient.
Configuration is read-only to the service; copied state/library/logs/discovery
are writable. No broad Users or shared LocalService write grant is added.

The same SCM registration then runs these phases using the copied configuration:

1. Previous installed runtime against the copied data.
2. Candidate runtime upgrade.
3. Candidate stop and fresh process restart.
4. Previous runtime rollback against the same data.
5. Deliberately invalid candidate configuration: startup is rejected.
6. Previous runtime recovery after that rejection.
7. Original runtime **and original configuration** restored unconditionally.

Every successful phase checks the SCM PID and executable, LocalService plus its
enabled dedicated SID, service data-write readiness, exact durable data hashes,
and at least two distinct acknowledged frame writes on each AX206. Final checks
compare the original service command, account, Manual startup, SID/recovery
settings and config/state/library bytes against the offline baseline. A separate
final audit also matched the backup from the initial failed trial.

The initial trial found a copied-data permission error: protected nested
directories lacked the dedicated SID, and Python 3.14's temporary-directory
creation retried access denial while SCM stayed StartPending. The original
service was recovered and both outputs verified before retrying. Explicit grants
on all copied objects fixed the rehearsal. The complete second trial passed.
This did not require changing the installed application or its original ACLs.

If startup is stuck, Windows can refuse Stop while the service is StartPending.
The elevated helper enables process access only in its own token, verifies the
SCM-reported PID and recorded executable twice, and bounds termination to that
service process in StartPending/StopPending. It restores the original registered
command before recovery. A forced rehearsal shutdown is a failed check, not a
successful phase. The original restoration has priority over continuing tests.

For interrupted-process recovery, use the private record from that run:

```text
python -B tools/verify_windows_upgrade.py --output PRIVATE_EVIDENCE_DIRECTORY --restore-only
```

Recovery validates the recorded original command, restores it, verifies preserved
registration/private bytes and fresh writes on both panels. Keep recovery records
private and trusted. The helper requires administrator elevation; any Windows
consent prompt is handled by the workstation operator.

## WSL systemd procedure and results

Run inside the existing isolated Linux test host as root, using a Python runtime
with the project's dependencies and a checkout containing the legacy fixtures:

```text
python -B tools/verify_linux_upgrade.py --bundle CLEAN_LINUX_SOURCE_BUNDLE --summary NEW_SUMMARY_JSON
```

The tool refuses an active existing Linux test service. It records the original
unit hash, enabled/active states, configuration owner/mode and durable data. It
builds a fresh pinned candidate venv under a new root-owned verification runtime,
backs up and clones the Linux data, and seeds only the clone with the legacy
draft plus separate pushed single-panel/Mosaic fixture assignments.

A uniquely named, non-enabled systemd unit runs as the existing non-login
`ax206-dashboard` account (UID 997 here), with read-only runtime/configuration,
restricted capabilities and writable private data paths. The previous/candidate
upgrade, restart, rollback, invalid-start rejection and recovery sequence matches
Windows. Each phase verifies a new actual systemd PID, runtime command, non-root
UID, engine/browser readiness and unchanged copied identity/draft/assignments.
The unit runs engine-only; fixture panels remain unattached and no local USB
transfer is claimed.

Finally the verification unit is stopped and removed, daemon state is reloaded,
and the original installation's files/unit/settings are compared exactly. Its
service remains inactive/disabled. The separate legacy WSL telemetry installation
is untouched. Private evidence and retained runtimes remain available for audit;
only the explicitly owned temporary unit file is removed.

## Qualification boundary

These are supervised runtime and data compatibility rehearsals. They do not
exercise uninstall/re-registration of the existing Windows service, a fresh
candidate installer on a clean Windows/Linux host, an automatic installer
upgrade transaction, a power cycle, physical replug, Linux USB passthrough, or
macOS. They do not promote the candidate into the workstation's normal service.
The original S005 Windows runtime remains installed and running with its saved
assignments and Manual startup policy.

Both tools retain private snapshots, TLS/credential copies and recovery data.
Do not publish those directories. The sibling summary JSON and the committed
allowlisted qualification summary contain counts/statuses rather than secrets.
After rollback, reconcile any post-snapshot revocations before exposing a restored
listener. See [the release matrix](release-verification.md) for remaining gates.
