# Local browser Studio

The Windows service prefers `http://127.0.0.1:8765/` for the operator screen.
Run `studio.cmd` to open the installed service in your default browser and
start the **AX206 Browser Studio** notification-area icon. The icon stays
available after closing the browser. If Windows groups it with hidden icons,
look under the taskbar's **Show hidden icons** arrow.
Use `studio.cmd --print-url` to report the active loopback address. The
launcher follows the service if it selects a different port. To open the
desktop app explicitly, use `python -m ax206_dashboard ui`.

The tray menu opens **Browser Studio**, **Data Source Settings**, and **Windows
Service Settings**. The browser shortcuts use Studio's normal unlock. Open
**Designer** from Browser Studio's navigation. On older installed browser
builds, use the page navigation if the Data Source Settings shortcut opens at
the top after unlocking. **Open Overlay Controls** opens the Windows overlay
pairing and identify controls. Create and manage screen overlays from
**Displays → Add Screen Overlay**. [Screen overlay workflow](windows-desktop-overlay.md#put-a-dashboard-on-a-monitor)

**Service Status** queries Windows. **Start Service**,
**Restart Service**, and **Stop Service** request administrator approval.
Restart and Stop ask for confirmation when output is running. **Exit Tray**
closes the notification icon while the service and output continue.

To launch the notification icon by itself, run
`.\.venv\Scripts\python.exe -m ax206_dashboard.service_tray` from the repository root.

The imported library supplies saved designs, reusable compounds, defaults and
panel identities. The SIGMAorbital navigation rail opens **Displays**,
**Designer**, **Mosaic**, **Data sources**, and **Settings** in separate views. Use the menu
button to show the rail labels. Browser Back and Forward switch views without
discarding the open draft. The **Data Source Settings** tray shortcut opens
the plugin controls inside Data sources. See the [cutover checklist](browser-cutover.md)
for the remaining desktop workflows and rollback procedure.

## Settings

The browser workspace opens Settings on Appearance. Use **Find a setting**
to search across sections. Enabled controls save automatically, and each
editable section has its own reset. **Export** downloads portable preferences
as JSON. **Import** accepts that format and replaces browser preferences
after confirmation. Preferences are shared by browsers connected to the same
service and live in its private `state/browser-settings.json`.

- **Appearance** applies the theme, density and motion preference to Studio.
  Time format applies to Studio timestamps, temperature units apply to live
  readings in Data sources, and the canvas grid preference applies to new
  drafts. Example or static editor values can be marked on screen.
- **General** controls whether assignments resume on the next service start.
  Starting with restore off clears active session assignments. Update channel
  and automatic downloads require a release feed.
- **Displays & USB** controls reconnect retries and optionally skips identical
  frames on local AX206 panels. While skipping, the next eligible frame at
  least five seconds after the last write checks the connection. The engine
  schedules output once per second. Adjust brightness per panel in Displays.
  Idle dimming caps output at 25% after 1–60 minutes without input on the
  Windows console. Set the interval to 0 to disable it. Keep the Browser
  Studio tray running on the host if Windows does not provide an idle reading
  to the service. Set the night schedule’s start time, end time, and brightness
  cap in the service host’s local time. The time selectors are available while
  the schedule is enabled. It defaults to 23:00–07:00 and 10%.
  An earlier end time runs the schedule overnight. Matching times leave the
  schedule inactive. Brightness respects the lowest active cap and applies to
  individual dashboards and Mosaic slices.
  Default backlight applies to local AX206 panels without an explicit Studio
  brightness override. Choose Per display to use the saved panel brightness.
  The frame rate cap limits scheduled dashboard and Mosaic output to 1–30 FPS.
  Sensor sampling keeps its own cadence, and slow renders or transfers lower
  the actual frame rate.
  Before Windows suspends, the service can send **Sleeping since** with the
  local date and time, send a black frame, or leave the last frame in place.
  **Show ‘Shut down since’** sends the shutdown date and time on a Windows
  shutdown notification. Both timestamps cap brightness at 25% and honor lower
  panel brightness and the night cap. The panel can retain the frozen image
  while USB power is available. Live dashboards resume at their configured
  brightness, subject to normal dimming rules, on wake or when the service
  starts with dashboard restore enabled.
- **Data & privacy** controls outbound Weather fetches and location searches,
  with a choice of system proxy or direct connection. Paired agent connections
  have their own configuration. Browser Studio keeps no dedicated cache or
  removable credential store.
- **Logging** shows a bounded live tail of the service engine log. Use **Copy log**
  to copy the tail. File size and retention apply on the
  next service start. The USB switch records local dashboard transfer sizes
  at Info level. INFO, WARNING, and ERROR are always available. If you turn
  Developer mode off while using DEBUG or TRACE, logging returns to INFO
  until you re-enable Developer mode or choose another level.
- **Developer** unlocks DEBUG and TRACE logging and browser preview diagnostics
  for redraws and widget bounds. Those diagnostics are screen overlays. Export
  diagnostics for build and preference details.
- **About** shows installation facts and licence summaries. **Report a
  problem** downloads the same diagnostic data as Developer for sharing.

The settings and diagnostic downloads omit access codes, machine paths,
logs, canvases and assignments. Unavailable controls show their status,
including update checks, reporting services,
virtual displays, separate automation and firmware actions.

### Browser Studio General

- **Start with the operating system** shows the Windows service startup mode.
  After changing it, choose **Apply Windows Startup Setting** from the Browser
  Studio tray and approve the Windows prompt. On selects delayed automatic
  startup. Off selects manual startup. The request expires after five
  minutes, and applying it leaves the running engine available.
- **Start minimised to tray** opens the tray on the next `studio.cmd` launch.
  If the tray fails to initialize, the launcher opens the browser. The tray’s
  **Open Browser Studio** command opens the browser on demand.
- **Keep tray companion open after Studio closes** controls the Windows tray
  companion. With it off, the companion exits shortly after the last unlocked
  Studio tab closes. Tabs that disappear without a close notification expire
  automatically. Closing Browser Studio leaves the Windows service running and
  active dashboards updating.
- **Library folder name** accepts `default` or a name made of up to 40
  letters, numbers, underscores, or hyphens. Named folders live under the
  protected service library’s `profiles` directory. A new name creates an
  empty folder with access to the bundled templates. Studio displays the
  active path and switches to the selected folder on the next service start.
  Existing library files stay in their respective folders. The engine
  keeps pushed assignments in its canonical session store.

Start the service and run the following from an elevated shell using the
separate service package. The command displays the current URL and the
browser access code. Enter the code into the unlock form at that URL.

`service_manage` is a Python module, not a standalone PowerShell command.
From the repository, use `.\.venv\Scripts\python.exe -m ax206_dashboard.service_manage browser-access`
in PowerShell opened as administrator. The service must already be installed;
see [service installation](windows-service-lifecycle.md). Temporary qualification
engines do not install a persistent browser service.

To install if needed, reuse retained data (or the supplied stage for a first
installation), start the service and print browser access in one step:

```powershell
.\tools\start_browser_studio.ps1 -PackageRoot .ai\tmp\S004-browser-ready -Stage .ai\tmp\S004-browser-ready-stage
```

Run it from the project folder in PowerShell opened as administrator, after
building that package and stage. It keeps Manual startup and stops on errors.

```powershell
& $python -I -B -m ax206_dashboard.service_manage start
& $python -I -B -m ax206_dashboard.service_manage browser-access
```

**Displays** shows the online count, saved device settings and a snapshot of
each connected display's assigned dashboard or Mosaic tile. **Refresh
inventory** reloads those snapshots and the latest discovery results. **Design**
opens Designer with that display selected. Open a saved Mosaic from its table
to load the arrangement as a draft. **Display activity** shows the latest
delivery results and agent connections.

Displays, Designer, Mosaic and Data sources share a page grid with 16 px
gutters. It uses 12 columns above 67 rem, eight above 43 rem, and four at
narrower widths.
Use `page-grid` on a workspace and `page-grid-row` on groups that need
to inherit its column lines. Each workspace sets its own section spans.
Two display cards split the desktop and tablet rows evenly. Larger
inventories fit three cards per desktop row and two per tablet row.
Mobile cards stack at full width.

On a connected local AX206 card, move **Backlight** or choose an **Orientation**
to save the setting and apply it to subsequent frames of the current
assignment. Changes persist across service restarts. Mosaic tiles require a
landscape orientation while assigned. Paired display settings are read-only.

**Firmware** shows the local AX206's USB-reported device release when available.
**FPS** is the number of acknowledged output frames per second over the past five
seconds. Skipped unchanged frames do not count.

**Reconnect** checks detection immediately and retries the selected display's
interrupted dashboard or Mosaic slice. A display that is still absent reports
that it is offline. Other assignments keep running.

Select **Identify** to flash one connected local AX206 white for about a
second. The engine restores that panel's last acknowledged frame and resumes
its regular dashboard or Mosaic output. The other displays keep updating.
Identify becomes available after the panel has received a frame that the
engine can restore.

Select **Include in Mosaic** on two to four connected landscape AX206 cards
and choose **Merge into Mosaic**. Studio opens and previews a new draft
using the current Designer canvas. Check order becomes tile order, left to
right and then top to bottom. Two panels start side by side, three in a
row, and four in a 2 × 2 grid. Existing dashboard output continues until
you choose **Push Mosaic**.

Each display card offers **Choose a saved dashboard** and **Assign dashboard**.
Expand **Saved dashboard output** to preview a design with the selected
display's brightness and orientation before pushing it. Assign and Push both
save the assignment and schedule output. An attached display that fails can retry when discovered.
**Stop all output** clears dashboard and Mosaic assignments. Closing the
browser leaves output running, and a service restart restores the saved
assignment when restore is enabled.

To remove a local or paired display, open **Displays**, select **Remove display**
on its card, and confirm. This clears its assignment and removes it from the
target lists. Other dashboards and Mosaic slices continue updating. Existing
Mosaic calibrations keep their geometry and show the removed tile as unavailable.
Studio remembers the removal by display identity across reconnects and restarts.

The listener uses IPv4 loopback only. `browser_port` in the protected
`config\service.json` changes the preferred port. If that port is occupied,
Windows selects a free loopback port and `browser-access` reports the new URL.
If the listener cannot start, service status reports it unavailable while
output continues. The
browser access code is generated into protected `state\browser-access.json`
and survives restart. Browser session tokens expire after 12 hours or when
the service restarts. Leave the code out of URLs and transcripts.

## Browser regression checks

Run the opt-in Chrome baseline from the project root using the development
environment, Chrome or Chromium, and Node.js 22 or later.

```text
python -m pytest -q tests/browser_studio_chrome.py
```

Set `AX206_TEST_CHROME` to an executable path if Chrome is outside its usual
locations. Chrome runs in its sandbox by default. For a restricted test
environment that cannot start the Chrome sandbox, set
`AX206_TEST_CHROME_NO_SANDBOX=1` for this isolated fixture run.

The check starts a temporary loopback service with two simulated AX206s.
It checks unique document IDs, the saved-output form's accessible name,
workspace focus and reflow, grid gutters on all four workspaces, and the
24 px Mosaic draft seam. It verifies that opening the draft sends no
output commands and that saved assignments match byte for byte.

## Designer and Mosaic

In **Designer**, open a saved canvas or a template, or start a new canvas.
The left column holds Widgets and Layers, the center holds the Canvas, and the
Inspector edits the selected widget's geometry, styling and source bindings.
Add widgets by display type or choose a source from the catalog.
Sparklines accept a second source. Shift-click selects several widgets. Drag
to move, drag the corner to resize, or enter exact dimensions in the
Inspector. Arrow keys move a focused widget by one pixel, or ten with Shift.
Undo and Redo restore recent layout edits. The grid and center guides appear
only in the editor. Device preview expands the Canvas, hides the editing
panels, and uses the selected display's brightness and orientation.

Use **New compound** or select widgets and choose **Make compound**. **Edit
contents** opens a separate draft. Applying a nested draft changes its parent
draft. Applying the outer draft changes the canvas in one undo step. Cancel
discards the current draft and its applied descendants. A saved compound
becomes an independent copy when added from the widget library.

**Save canvas** updates the saved design. **Save as copy** creates an
independent canvas. **Push draft** assigns the current layout to the selected
display while keeping library saves independent. If another tab saves first,
open the current version to reconcile changes or save your draft as a copy.

In **Mosaic**, select a grid, assign saved displays to tiles and set the
bezel gap. The arrangement shows the logical canvas size including the
compensated gaps. Use **Preview draft** to see labeled tile boundaries
across the draft grid. The default 2 × 1 canvas is 984 × 320 px with a
24 px gap, or 960 × 320 px with compensation off.

The engine supplies the supported layouts, tile counts, bezel defaults
and limits. Studio uses the engine's canvas size and tile bounds to place
each preview outline. The geometry request is read-only and allows draft
dimensions to update while tile assignments are still being edited.

Designer and Mosaic both use three sections spanning 3, 6 and 3 columns
on desktop. On tablet, the first two sections span 3 and 5 columns, with
the third across the row below. In **Data sources**, the source list and
reading pane span 4 and 8 columns on desktop and 3 and 5 on tablet.
On mobile, every section spans the page.
**Save calibration** stores the arrangement for reuse. **Push Mosaic**
updates the running output. **Pushed slices** shows delivery status and the
last pushed coordinates while you edit. **Retry slice** reattempts a failed
tile and keeps the other tiles scheduled.

### Data sources

In **Data sources**, choose a host or keep **All hosts**. Search the grouped
source list by name, group, plugin or host, then select a row to inspect its
value, freshness and sample time. **All sources** returns to the readings
overview for the chosen host. Search narrows the source list.
The host filter includes the local service and connected paired hosts that
have supplied telemetry. Pairings and saved bindings are retained while a
host is absent from the source list.

The selected source shows a **Last 60 seconds** trend with the minimum and
maximum of the actual numeric samples in that window. The time axis follows
sample timing, including slower sources. A single sample appears as a point.
Text sources, stale telemetry and readings without a numeric sample in that
window show no trend. Hardware, sensor path and provider are shown when
reported. Older paired agents can supply the trend before they are updated
to report these metadata fields.

For service-host sources, the reading and its editable settings share a
pane. The controls include picker visibility, display name, smoothing and
sampling where supported, as well as plugin controls such as IPv6 or
weather location. Paired-host readings direct you to their host for
configuration. Open **Plugin settings** to manage any service-host plugin,
including disabled ones. See [weather](weather.md) for provider details.

**Used By** lists every saved canvas, pushed dashboard and pushed Mosaic
that uses the selected source. Each entry shows its matching widgets and
the containing widget names for nested elements. Secondary bindings are
marked, and readings from different hosts are tracked independently.
Older pushed dashboards without a recorded canvas name appear under
their display name.

**Agent Health** lists the local service and paired hosts, including
disconnected and output-only hosts that are absent from Source host.
Paired hosts show their session state and the last time the service accepted
a telemetry report. The local service shows its latest sample time.
Report times cover the current service run and remain visible when a
paired host disconnects. Duplicate host names include a short agent ID.

## Version 1 HTTP contract

The server accepts the exact loopback Host and checks the Origin for all
POSTs. JSON POSTs require `Content-Type: application/json`. Every request
except static assets and session creation requires `Authorization: Bearer
<session-token>`. Responses are uncached. The HTTP listener is intended for
this workstation's browser.

| Method and resource under `/api/v1` | Result |
| --- | --- |
| `POST /session` | Exchange `{ "access_code": "…" }` for a session token. |
| `GET /inventory`, `GET /status` | Agent capabilities, qualified display references, attachment, assignments, last writes, revision and event cursor. |
| `POST /remove-display` | Remove a qualified display and clear its output using the current epoch, revision and an idempotency key. |
| `GET /sources` | Qualified readings and catalog definitions. Optional `agent_id`, `plugin_id` and `source_id` add diagnostics for one source. Points contain the age in seconds and the numeric reading in its native unit. |
| `GET /sources/used-by` | Saved and pushed dashboards with matching widget paths for the requested `agent_id`, `plugin_id` and `source_id`. |
| `GET /designs` | Saved design names and opaque IDs tied to their saved content. |
| `GET /library/canvases` | Saved canvases and bundled templates, with opaque IDs and content revisions. |
| `GET /library/canvas?id=…` | One library entry and its version 1 canvas document. |
| `POST /library/canvases` | Create a saved canvas with `document`, or update one with `id`, `revision` and `document`. |
| `GET /library/widgets`, `POST /library/widgets` | List saved compound definitions. Save with `name` and `widget`; updates also carry `id` and `revision`. |
| `GET /library/defaults`, `POST /library/defaults` | Read presets. Update with `revision`, `kind` and `preset`; a null preset restores the factory default. |
| `GET /library/plugins`, `POST /library/plugins` | Read plugin settings and edit one setting with `revision`, `action` and `changes`. Actions are `enabled`, `field`, `ipv6` and `weather`. |
| `GET /library/mosaics`, `POST /library/mosaics` | List calibrations and save with `revision`, `name`, `arrangement` and an explicit `replace` flag. |
| `GET /mosaic/layouts` | Supported layouts and tile counts, suggested merge layouts by display count, and bezel defaults and limits. |
| `POST /mosaic/geometry` | Read-only canvas size, half-open tile bounds and effective gap for a draft's `layout_id`, `compensate` and `bezel_gap`. |
| `GET /preview?design_id=…&device_key=…` | Rendered PNG using the saved panel's settings, without claiming hardware. |
| `GET /display-preview?agent_id=…&driver=…&device_key=…` | Read-only PNG thumbnail of a connected display's current assignment. |
| `POST /configure-display` | Update a connected local AX206 with its qualified `display_ref` and a `changes` object containing backlight (0–100), orientation (0, 90, 180, 270, or legacy 360), or both. Uses the current epoch, revision and idempotency key. |
| `POST /identify-display` | Queue a temporary flash and restore for one connected local AX206, using its qualified `display_ref`, the current epoch and revision, and an idempotency key. Panel status reports progress. |
| `POST /preview-draft` | PNG for a canvas `document`, optional `display_ref` or `arrangement`, or the contents of a `compound`. |
| `GET /weather/places?query=…&country_code=…` | City search with an optional two-letter country filter. |
| `GET /events?epoch=…&after=…` | Bounded status events after a cursor. A missing epoch, service restart or expired cursor returns the latest snapshot with `reset: true`. |
| `POST /push` | Assign one saved design to one `display_ref`. Requires `design_id`, `epoch` and `revision`. |
| `POST /push-draft` | Assign a canvas `document` to one `display_ref`. Requires `epoch` and `revision`. |
| `POST /push-mosaic` | Assign a canvas `document` across an `arrangement`. Requires `epoch` and `revision`. |
| `POST /retry-slice` | Retry a failed pushed tile by `display_ref`. Requires `epoch` and `revision`. |
| `POST /stop` | Clear all scheduled output. Requires `epoch` and `revision`. |

Use an `Idempotency-Key` header of 16–80 URL-safe alphanumeric, underscore
or hyphen characters on output commands. Retrying the same accepted request
with the same key returns its original revision. The service remembers the
last 256 accepted keys until restart. A stale revision, a previous service
epoch or reuse of a key for a different request returns `409`. Fetch current
status before issuing another command. A `503` busy response can be retried
with the same key. Errors contain `error.code` and `error.message`.

The engine processes browser commands from a bounded queue. Preview rendering
and HTTP connections run outside its assignment loop. The browser polls with
one outstanding status request at a time.

### Canvas library

Library IDs stay stable while a saved filename stays in place. The revision
identifies the file contents read by the editor. If a save returns
`409 canvas_conflict`, reopen the current canvas to reconcile the edits or
send the draft with only `document` to create a copy. A creation returns
`201` and an update returns `200`, each with the saved document and new
revision. The canvas save body limit is 8 MiB.

To use a bundled template, read its document and save it as a new canvas.
Only saved canvases have a `design_id` for the existing preview and Push
endpoints. The design ID changes when the saved design content changes.
Saving a library document leaves active output alone until the operator Pushes.

Mosaic arrangements carry a `layout_id`, a row-major `slots` list of
qualified display references or nulls, a `compensate` switch and a
`bezel_gap` in pixels. The pushed Mosaic in status includes its revision,
logical size, half-open tile boxes and current delivery status.
