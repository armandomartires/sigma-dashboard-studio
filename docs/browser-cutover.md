# Browser Studio cutover rehearsal

The workstation cutover is complete. `studio.cmd` opens Browser Studio on
the registered LocalService engine. The installed service retains Manual
startup. This checkout's legacy desktop sign-in entry was disabled to avoid
starting a second engine at sign-in.

Run the rehearsal against a fresh copy of the desktop installation and
selected library. The service import copies named canvases, saved compounds,
defaults, allowed plugin settings, calibrations, display identities and
supported session state. The earlier version 2 [library export](library-migration.md)
is an inspection snapshot. The rehearsal restores from the service import tree.

```powershell
.\.venv\Scripts\python.exe -m tools.rehearse_browser_cutover --installation . --stage .ai\tmp\s005-rehearsal
```

This run uses fake displays. For a physical pass, run the same command
from elevated PowerShell with a fresh stage path and `--physical`. Both
calibrated AX206s must be present, and the installed Windows engine must
already be running with both output assignments. The rehearsal records
original driver writes, stops the installed service, runs the copied engine
under console ownership and checks both panels for repeated dashboard and
Mosaic writes. It then restarts the copy, verifies restored Mosaic output,
releases USB, restarts the installed service and checks both original
assignments. The report records before and after library hashes as a match
result. Keep the copied stage private because it contains an access code and
installation metadata.

## Workflow checks and disposition

| Desktop workflow or setting | Browser or service disposition |
| --- | --- |
| Display identity, name, brightness and orientation | Import the saved display catalog. Browser displays show the saved name, attachment, assignment and last write. Verify that each qualified reference selects its calibrated port. Identifying or editing the saved physical catalog remains a desktop operation. |
| Designer canvases, templates, style and source bindings | Open, edit, save and Push in Browser Studio. Template copies and existing qualified bindings keep their original files and identities. |
| Compound widgets and creation defaults | Import both library types. Apply nested edits to the outer draft, save reusable compounds and copy them into new layouts. |
| Mosaic calibration, Push and Retry | Import named calibrations. Adjust the draft, then Push. Pushed coordinates and per-slice results stay visible during edits. |
| Dashboard restore, startup and service logs | Map restore to the service bootstrap configuration. Manage startup and logs through the Windows service lifecycle. |
| Weather and source settings | Import weather location, enablement, display names, per-field sampling and picker settings. Browser settings can change these after import. |
| Plugin packages | Import validated manifests from the selected library. Install or remove zip packages in Desktop Studio before staging another copy. |
| Privileged hardware sensors | Keep the explicit desktop UAC workflow for the isolated helper. The Windows service reports privileged sensors as unavailable. |
| Appearance, tray, desktop window geometry, compound pan and other view preferences | Keep desktop preferences in the desktop installation. Browser view controls apply in the open page. Save named canvases before reloading. |
| Prototype update, developer and privacy switches | Keep inactive controls with their desktop settings. |

## Rollback

Close staged Browser Studio, stop the copied engine and confirm that it has
released both display sessions. Restart the installed service with its
original configuration. Check two fresh writes on each display, then reopen
the original library in Desktop Studio to continue editing.

For installed-runtime rollback, stop the Windows service from an elevated
shell. Move the current runtime aside and move the retained rollback runtime
back to the managed Program Files `runtime` path. Start the service and check
both saved outputs. Keep ProgramData in place so the original assignments and
pairing configuration remain available. The deployment evidence records the
rollback runtime path. Use `python -m ax206_dashboard ui` for explicit
desktop access. Stop the service first if Desktop Studio needs USB ownership.
