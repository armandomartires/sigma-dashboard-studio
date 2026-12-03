# Package and rehearse the Windows service

For an existing installation, use [local package updates](local-package-updates.md)
to retain the SCM registration and recover the previous runtime/private snapshot
after failed promotion. Run management from the separate candidate package.

This runbook implements the [Windows service contract](windows-service.md).
The service runs the headless engine and the local AX206 adapter. Its
[browser operator screen](browser-studio.md) uses the loopback interface.

## Build and stage

Build from the repository with the existing Windows development environment.
The package carries a private Python runtime, the app, native libraries,
fonts, and dependency license metadata. Build into a new directory. The
installer copies only its runtime into Program Files.

```powershell
.\.venv\Scripts\python.exe tools\build_windows_service.py .ai\tmp\windows-service-package
$python = (Resolve-Path .ai\tmp\windows-service-package\runtime\python.exe).Path
```

For a cutover copy, quiesce Studio and disable its legacy logon startup as
described in the contract. Use the actual desktop working directory below.
The importer resolves the selected library from that installation. Pass
`--library` to use an explicit source copy. Omit `--installation` to stage
empty data. Keep the stage under administrator control once approved.

```powershell
& $python -I -B -m ax206_dashboard.service_data --installation $PWD --output .ai\tmp\windows-service-stage
```

The stage contains absolute final paths in `config\service.json`.
`--destination` can identify the stage itself for a read-only console
configuration check. An SCM install expects the final ProgramData paths.

## Install and control

Run management commands from an elevated shell using the separate built
package. For a first installation, `install --stage <path>` imports the
staged copy; `install` without `--stage` reuses retained data. Installation
sets Manual startup. `start`, `stop` and `restart` wait for SCM status.
`status` prints the SCM state and latest verification report.

The `studio.cmd` launcher reads the active process ID and port from
`discovery\browser.json` under the managed ProgramData directory. The service
writes the record at startup. Local users can read the discovery directory.
The access code and service state retain their separate protected paths.

```powershell
& $python -I -B -m ax206_dashboard.service_manage install --stage .ai\tmp\windows-service-stage
& $python -I -B -m ax206_dashboard.service_manage start
& $python -I -B -m ax206_dashboard.service_manage status
```

Startup acquires machine-wide output ownership before opening panels.
The service restores output while the first telemetry sample runs in the
background. Readings appear as sampling completes.
The updated desktop engine uses the same mutex. A desktop process launched
from an older revision must be closed before cutover. The service uses
the existing driver and its OS binding. It retries assigned output when
the saved port is available, and records driver errors separately from
any unavailable privileged telemetry. Intentional Stop drains admitted
writes and preserves assignment intent. The shutdown limit is 20 seconds
before a forced process exit releases device handles.

## Verify the service token and AX206 output

After reaching Running, inspect `status` from the elevated shell. Confirm
`account_sid` is `S-1-5-19`, `service_sid_enabled` is true and
`read_write_check` is true. The service reads the account SID directly from
its Windows access token and checks for enabled membership in the dedicated
service SID. The paired output listener uses the same account SID query for
its credential permissions. The engine loads the imported data, replaces a
throwaway layout file, and writes the report in `state\service-verification.json`.
Verify the expected draft, display and active assignment counts. Check the engine log and
Application events from source `AX206DashboardEngine`.

With the desktop engine closed, choose one calibrated saved key. Then repeat
with both keys to record actual frame writes. A probe draws an identity plate
on each explicitly selected panel, releases that session, then proceeds with
ordinary assignment scheduling. The report records discovery, driver write
and release separately for each key. The keys below are for the calibrated
workstation. Verify the visible frames and record any driver binding, busy
or permission error for the affected panel.

For a first-install rehearsal on the calibrated workstation, an elevated
PowerShell can run `tools/rehearse_windows_service.ps1` with the built
`-PackageRoot`, staged `-Stage`, and a writable `-Report` transcript path.
Use a stopped Studio session and a staged copy with zero active assignments.
The script checks the imported identity and Stop intent, runs both probes,
reinstalls using the retained data, and removes the service at the end.
The staged import remains in ProgramData. Use the commands below for an
existing installation or another set of saved panel keys.

```powershell
& $python -I -B -m ax206_dashboard.service_manage stop
& $python -I -B -m ax206_dashboard.service_manage probe --panel port:2:8.1
& $python -I -B -m ax206_dashboard.service_manage start
& $python -I -B -m ax206_dashboard.service_manage status
& $python -I -B -m ax206_dashboard.service_manage stop
& $python -I -B -m ax206_dashboard.service_manage probe --panel port:2:8.1 --panel port:2:8.4
& $python -I -B -m ax206_dashboard.service_manage start
& $python -I -B -m ax206_dashboard.service_manage status
```

For replug qualification, use a saved active assignment, unplug its panel,
and reconnect to the same calibrated port. Check that the healthy panel
continues and the affected panel resumes. An imported Stop is expected
to produce zero writes outside the explicit probe.

Clear the selected probes before promotion. After passing the Manual
checks, enable delayed startup and qualify a cold boot without signing in.
`uninstall` disables startup, waits for shutdown, removes the service and
its installed runtime, and preserves ProgramData and historical event
metadata. Run it from the separate build package. Reinstall without
`--stage` and verify the original UUID and data are reused.

```powershell
& $python -I -B -m ax206_dashboard.service_manage stop
& $python -I -B -m ax206_dashboard.service_manage probe
& $python -I -B -m ax206_dashboard.service_manage delayed-start
```

## Qualify cold boot and physical replug

Run `tools/qualify_windows_service.ps1` from an elevated Windows shell with
the built `-PackageRoot` and one writable `-Evidence` directory. Keep the
same evidence directory across phases. Use the retained rehearsal copy
with output stopped, the service uninstalled and legacy Studio closed.

1. Run `-Phase Arm`. It installs the service, assigns a saved design to
   both calibrated ports, checks consecutive writes and enables delayed startup.
2. Save other work and run `shutdown.exe /s /t 0`. Power the workstation on.
   Wait at the sign-in screen for both dashboards to appear. Sign in and
   run `-Phase Boot` to compare the first driver writes for this boot with
   the first interactive sign-in recorded by Windows.
3. Run `-Phase Left` or `-Phase Right`. After `READY`, unplug only the selected
   panel from its calibrated hub port. Wait until the script reports a new
   write to the connected panel, then reconnect the removed panel to its
   original port. The phase passes when the driver accepts a new frame on
   the reconnected panel. Repeat for the other side. If a monitoring window
   ended after the baseline was recorded and the selected panel is already
   unplugged, rerun that phase with `-AlreadyUnplugged`.
4. Run `-Phase Finish` to stop the test assignments, remove the service,
   and keep the imported data and evidence.
