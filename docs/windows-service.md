# Windows service installation contract

Target for S003 packaging. The existing Studio installation runs a
supervised desktop engine. This contract specifies the service and its
installation data for the first Windows deployment. See the
[packaging and lifecycle runbook](windows-service-lifecycle.md).

## Account and permissions

Register an own-process SCM service named `AX206DashboardEngine` with the
display name **AX206 Dashboard Engine**. Use `NT AUTHORITY\LocalService`
(`S-1-5-19`) as the logon account, with no password and with
`SERVICE_SID_TYPE_UNRESTRICTED`. Grant application resources to
`NT SERVICE\AX206DashboardEngine`, the service SID in that token. This
uses LocalService's limited local privileges and anonymous network identity.
The SID setting adds an identity for ACLs without elevating the logon account.
[Microsoft LocalService](https://learn.microsoft.com/en-us/windows/win32/services/localservice-account)
[Microsoft service SIDs](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-service_sid_info)

The installer runs as an administrator and provisions files, ACLs, service
registration and the event source. The service runs headlessly in Session 0.
Operators use Studio to interact with the engine. The service token does not
receive an administrator membership or an extra device-wide privilege.
[Microsoft service sessions](https://learn.microsoft.com/en-us/windows/win32/services/interactive-services)

## Paths and owners

Use the Windows known folders for Program Files and ProgramData. Resolve
them at install time and register the absolute, quoted service executable
and configuration path with SCM. The runtime tree for the first release is
on a local NTFS volume under `%ProgramData%\SigmaRecon\AX206 Dashboard`.
The service uses absolute paths from the installation and can start from
any current directory. The launcher passes the explicit state directory to
the engine. If the engine needs its legacy working-directory lookup during
packaging, set its working directory to that state directory explicitly.
User profiles, drive mappings and UNC paths are outside the initial service
layout. [Microsoft known folders](https://learn.microsoft.com/en-us/windows/win32/shell/knownfolderid)

| Path | Contents | Service SID access |
|---|---|---|
| `%ProgramFiles%\SigmaRecon\AX206 Dashboard\` | Packaged service host, Python runtime, app, native libraries and bundled templates | Read and execute |
| `config\service.json` under the data root | Administrator-managed bootstrap configuration. Version 1 contains absolute `state_directory`, `library_directory` and `log_directory` paths and boolean `restore_assignments`. Defaults resolve to the sibling directories below. | Read configuration and traverse the directory |
| `state\` | `agent-identity.json`, `displays.json`, `plugins.json` and `settings.json` for supported app data such as named Mosaics | Full control within this data tree |
| `library\` | `layouts\last-session.json`, `layouts\assignments.json`, named canvases, saved compounds, widget defaults and installed plugin manifests | Full control within this data tree |
| `logs\` | Service and engine diagnostics | Full control within this data tree |

Set explicit ACLs on the product's ProgramData tree. Administrators and
SYSTEM administer the tree. The service SID can traverse its parents and
write only its three mutable trees. Give it directory create and replace
rights through full control of its data trees so atomic saves, private-file
protection and log rotation work. Inheritable Owner Rights entries grant only
permission inspection to the owner, suppressing the implicit permission-editing
right shared LocalService ownership would otherwise provide. The dedicated
service SID and Administrators/SYSTEM retain their explicit rights. See
[Microsoft Owner Rights semantics](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/understand-security-identifiers). Keep binaries
and bootstrap configuration writable by administrators and SYSTEM. Ordinary
desktop users and unrelated LocalService processes receive no direct grants
to the machine data. Create staged files with the destination ACLs. Moves
and renames can retain source ACLs, so check the final effective ACLs after
promotion. [Microsoft file access rights](https://learn.microsoft.com/en-us/windows/win32/fileio/file-security-and-access-rights)

## Startup, recovery and logging

- Install as **Manual** during staging and the first rehearsal. After a
  successful cutover set **Automatic (Delayed Start)**. SCM starts the
  service at boot independently of sign-in. The legacy user's HKCU Run
  value is removed through **Start with the operating system** in Studio
  before cutover. [Microsoft delayed automatic startup](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-service_delayed_auto_start_info)
- Initialize storage and the engine before reporting ready. Start with
  zero panels and unavailable optional sensors when necessary. Report
  missing, busy or access-denied devices per panel. When restore is enabled,
  resume the last acknowledged engine assignments for matching keys as
  panels become available. A persisted Stop means zero writes until a new
  Push. A fresh install defaults to restore enabled and empty assignments.
  Import the source's restore preference. A launch with restore disabled
  starts with no output. Invalid or foreign persisted state must surface
  an error and preserve the input file.
- On intentional SCM Stop, stop scheduling, drain admitted writes with
  the packaged host's bounded shutdown, release USB and report
  `SERVICE_STOPPED`. Preserve assignment intent for normal service
  shutdown. On an unexpected process exit, restart after 5 seconds, then
  30 seconds, then take no further action. Reset the count after 24 hours
  without failure. Handle invalid bootstrap configuration as a reported
  stopped startup error. Configure recovery for crashes only.
  [Microsoft SCM recovery actions](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-service_failure_actionsa)
  [Microsoft non-crash recovery flag](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-service_failure_actions_flag)
- Keep one rotating UTF-8 writer for `logs\ax206-engine.log`. Default to
  INFO, 10 MB per file, three backups, and prune backups older than 14
  days on startup and rotation. Route host and any child diagnostics through
  that writer. Log startup, imports, state failures, USB open/write errors
  and recovery. Rate-limit repeated device errors. Provision
  `AX206DashboardEngine` as a Windows Application event source during
  install for lifecycle events and fatal startup errors when file logging
  is unavailable. Keep credentials, raw USB payloads and full sensor sweeps
  out of the logs. [Microsoft event sources](https://learn.microsoft.com/en-us/windows/win32/eventlog/event-sources)

## AX206 and sensor access

Verify actual open, frame write and release under the service token on
each supported AX206 port. USB device access is checked separately from
the ProgramData ACL. Diagnose discovery, driver binding, device access
and an existing claimant separately. If a device ACL blocks access,
qualify a device-specific grant through the supported driver installation
mechanism. Keep the service on LocalService and report affected outputs
as unavailable until that device configuration is verified.
[Microsoft WinUSB access](https://learn.microsoft.com/en-us/windows-hardware/drivers/usbcon/using-winusb-api-to-communicate-with-a-usb-device)
[Microsoft device access controls](https://learn.microsoft.com/en-us/windows-hardware/drivers/kernel/controlling-device-access)

Service startup runs ordinary telemetry and USB output without UAC or
interactive sensor activation. PawnIO installation and a privileged reader
require separate, explicit operator authorization. The desktop helper and
its session-scoped channel are not a service credential or a boot
dependency. Show unavailable privileged readings with a reason while
ordinary counters and working outputs continue. See the
[current sensor setup](system-monitor.md#enabling-hardware-access).

## Import an existing Studio installation

1. Identify the old installation by its actual working directory and the
   library selected in **Settings → General**. Record the restore and
   logon-start preferences, local UUID, port mappings and current assignment
   state. When taking the cutover copy, turn off the legacy logon start in
   Studio, then save and quit through the tray **Quit** action. Confirm the
   desktop engine has stopped and released the panels.
2. Stage a same-volume copy next to the final ProgramData tree. Copy the
   old root's `agent-identity.json`, `displays.json` and supported plugin
   configuration from `plugins.json` into `state\`. Preserve the identity
   on this machine. If a legacy installation has no identity file,
   initialize one in the staged state using the existing identity helper.
   Reuse that staged ID for any first assignment import.
3. Map the old `restore_dashboards` preference to service
   `restore_assignments`. Copy named `mosaics` into the staged
   `state\settings.json`. Stage current plugin fields `enabled`,
   `fields`, `include_ipv6` and `weather` with the plugin reader's
   validation. Limit field overrides to `display`, `smoothing`,
   `sample_ms` and `picker`. Write final absolute destination paths in
   the bootstrap file and pass staging paths directly to validation.
   Keep the new logging and boot policy. Leave desktop appearance and tray
   settings in the source. Copy only supported data. Desktop tokens, proxy credentials,
   `.env`, helper credentials, executables, logs and temporary files stay
   outside the import.
4. Copy `layouts/last-session.json`, `layouts/assignments.json` if
   present, named `canvases/*.canvas.json`, saved `widgets/*.widget.json`,
   `widget-defaults.json` and installed `plugins/*/plugin.json` from the
   selected library. Preserve filenames so canvas references resolve.
   Materialize ordinary destination files under the new ACL, skipping
   links and reparse points. Use the service release's bundled templates.
5. Validate the staged catalog, named layouts, plugin manifests and
   session with the app's readers. Check the assignment file's version,
   installation ID and target keys. A present assignment file is
   authoritative, including its stopped state. If it is absent, the
   engine can seed assignments from version 1 on the first restore-enabled
   launch. Keep draft and pushed layouts separate. Treat any mismatched
   display key as unresolved and require an explicit Push after
   reassignment. The existing `migrate-library` export can inspect a staged
   copy's legacy bindings. It is a rehearsal snapshot outside the service
   data and does not supersede `assignments.json`.
   [Legacy export procedure](library-migration.md)
   [Engine restore rules](engine-assignments.md)
6. Cut over while both engines are stopped. Confirm the old installation's
   logon startup is disabled, promote the validated tree, then verify the
   final ACLs.
   Use the packaged service's ownership guard to prevent concurrent USB
   drivers in distinct Windows sessions. Keep the legacy launcher closed
   during service ownership. Start the service manually for acceptance
   before enabling delayed boot startup.
7. Roll back by disabling service startup, stopping the service and
   confirming USB release. Reopen the original desktop installation with its original
   library. Reapply its recorded logon preference if needed. Keep the
   service copy for diagnosis. Edits made after cutover stay with that copy
   and require an explicit transfer.

## Service-account rehearsal

Use the packaged own-process service under SCM in Manual mode. Check its
effective token for LocalService and the enabled service SID. From that
process, read the imported files and prove a temporary write plus atomic
replace under `library\layouts\`. Confirm log creation and the event
source, then verify the imported agent ID, draft, pushed layout, Mosaic
mapping and Stop precedence. Use one AX206 and then both, recording the
driver binding, port keys, open/write/release results, and output after
stop and replug. Repeat with privileged telemetry unavailable and record
the reported status alongside a successful basic display write. Confirm a
boot without sign-in with delayed SCM startup during S003.T002.
