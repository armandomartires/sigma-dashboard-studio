# Local Windows/Linux package updates

Run these operations as administrator/root from a **separate trusted candidate
package**, with other service managers and desktop writers closed. Stop remote
operator edits during maintenance. No automatic download/feed is enabled.
Check the selected package inventory and provenance first; a checksum is not
a signature. Unknown data/protocol contracts and dirty packages are refused.

## Upgrade

Windows, using the separate candidate's private Python:

```text
CANDIDATE\runtime\python.exe -I -B -m ax206_dashboard.service_update_cli upgrade --package CANDIDATE
```

Linux, using system Python and the separate candidate source bundle:

```text
python3 -B CANDIDATE/upgrade.py upgrade --package CANDIDATE
```

For offline Linux installation, add `--wheelhouse ABSOLUTE_WHEEL_DIRECTORY`.
The installer downloads/resolves exact wheels before stopping the service, then
builds the new venv at its final location so entry-point scripts remain valid.
System Python and the installed runtime must have the same major/minor version.
The current Linux unit must match the managed registration without overrides.

The command prints a transaction identifier before changes. It privately records
the original running/stopped state and installation identity, stops the service,
backs up config/state/library, retains the previous runtime, installs the candidate
and validates actual supervisor readiness and identity. It restores the original
running/stopped policy. SCM/systemd registration, startup mode and account are
preserved. Failed startup triggers runtime **and private-data** restoration,
with explicit per-object service permissions on restored data. A stop failure
never permits runtime replacement. The operation exits unsuccessfully even when
its automatic rollback succeeds, so failed promotion is not reported as success.

## Rollback and interrupted management

Use the same separate candidate management tool:

```text
python -B -m ax206_dashboard.service_update_cli rollback --transaction IDENTIFIER --restore-snapshot
python -B -m ax206_dashboard.service_update_cli recover --transaction IDENTIFIER
```

On Windows use the candidate private Python with `-I`; on Linux use
`python3 -B CANDIDATE/upgrade.py` instead of the module command. `recover` retries
an unfinished transaction. For a committed upgrade, `rollback --restore-snapshot`
explicitly accepts older private data. Newer revocations and edits are absent
from that snapshot: reconcile them before exposing the restored listener.
Failed/replaced data and runtimes are retained privately for audit. Interrupted
partial directory restoration can be retried; a pending transaction blocks a
new upgrade, and an older transaction cannot supersede a newer one.

Private journals/snapshots live in `.AX206-updates` beside the Windows ProgramData
installation, and `.AX206-runtime-updates` beside its Program Files payload.
Linux uses `/var/lib/.ax206-updates` and `/opt/.ax206-runtime-updates`.
These directories are not release artifacts. They contain credentials and
installation identities; never publish them. Cleanup is deliberate administrator
work after accepting the upgrade and reconciling backups. Uninstall retains them.

This supports explicit local package transactions. It does not claim unattended
power-loss recovery, public artifact authentication, a release feed, physical
Linux boot/USB qualification or macOS support. macOS is on hold by user request.
See [release verification](release-verification.md) for actual platform results.

## Recorded qualification

Windows Sandbox build 26100/Python 3.14.3 passed actual package upgrade, explicit
rollback and injected-start-failure automatic recovery, preserving the SCM policy
and exact previous application-code/private bytes. The whole previous runtime is
retained by directory rename. Linux engine passed in fresh AlmaLinux
10.3 nspawn userspace under WSL2; combined, paired telemetry-only and paired
output-capable agent roles also passed with unprivileged PIDs and six fresh numeric
sources over real TLS in every agent phase. The packaged Linux operator CLI
preserved an initially stopped/disabled service through upgrade and rollback.
The latter exercises the disabled/inactive unit collection edge case fixed in
the installer. Neither guest exposed a physical USB panel.

These results qualify explicit local installer transactions on the tested x64
environments. Independent Linux cold boot/direct USB and the coordinated Windows
candidate power cycle remain pending. macOS is on hold. Private transaction data
stays local; see [allowlisted evidence](../.ai/reviews/S006-package-transactions.json).
