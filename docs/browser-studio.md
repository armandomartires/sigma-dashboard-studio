# Local browser Studio

The Windows service prefers `http://127.0.0.1:8765/` for the operator screen.
Run `studio.cmd` to open the installed service in your default browser.
Use `studio.cmd --print-url` to report the active loopback address. The
launcher follows the service if it selects a different port. To open the
desktop app explicitly, use `python -m ax206_dashboard ui`.

The imported library supplies saved designs, reusable compounds, defaults and
panel identities. Browser Studio provides output, Designer, Mosaic and data
sources. See the [cutover checklist](browser-cutover.md) for the remaining
desktop workflows and rollback procedure.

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

Select a saved design and a display to render a preview with that panel's
brightness and orientation. **Push dashboard** saves the assignment and
schedules output. The display row shows attachment, assignment, last
successful write and any current write failure. An attached display that
fails can retry when discovered. **Stop all output** clears dashboard and
Mosaic assignments. Closing the browser leaves output running, and a service
restart restores the saved assignment when restore is enabled.

The listener uses IPv4 loopback only. `browser_port` in the protected
`config\service.json` changes the preferred port. If that port is occupied,
Windows selects a free loopback port and `browser-access` reports the new URL.
If the listener cannot start, service status reports it unavailable while
output continues. The
browser access code is generated into protected `state\browser-access.json`
and survives restart. Browser session tokens expire after 12 hours or when
the service restarts. Leave the code out of URLs and transcripts.

## Designer and Mosaic

In **Designer**, open a saved canvas or a template, or start a new canvas.
Add widgets by display type or choose a source from the catalog. The
Inspector edits the selected widget's geometry, styling and source bindings.
Sparklines accept a second source. Shift-click selects several widgets. Drag
to move, drag the corner to resize, or enter exact dimensions in the
Inspector. Arrow keys move a focused widget by one pixel, or ten with Shift.
Undo and Redo restore recent layout edits. The grid and center guides appear
only in the editor. Device preview uses the selected display's brightness
and orientation.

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
bezel gap. Use **Preview draft** to see the canvas across the draft grid.
**Save calibration** stores the arrangement for reuse. **Push Mosaic**
updates the running output. **Pushed slices** shows delivery status and the
last pushed coordinates while you edit. **Retry slice** reattempts a failed
tile and keeps the other tiles scheduled.

In **Data sources**, filter readings by host and source. **Plugin settings**
controls availability, picker visibility, sensor labels, smoothing, sampling,
IPv6 presentation and weather location. See [weather](weather.md) for
provider details.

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
| `GET /sources` | Qualified source readings with fresh, stale or unavailable state, a sample timestamp and enabled static catalog definitions. |
| `GET /designs` | Saved design names and opaque IDs tied to their saved content. |
| `GET /library/canvases` | Saved canvases and bundled templates, with opaque IDs and content revisions. |
| `GET /library/canvas?id=…` | One library entry and its version 1 canvas document. |
| `POST /library/canvases` | Create a saved canvas with `document`, or update one with `id`, `revision` and `document`. |
| `GET /library/widgets`, `POST /library/widgets` | List saved compound definitions. Save with `name` and `widget`; updates also carry `id` and `revision`. |
| `GET /library/defaults`, `POST /library/defaults` | Read presets. Update with `revision`, `kind` and `preset`; a null preset restores the factory default. |
| `GET /library/plugins`, `POST /library/plugins` | Read plugin settings and edit one setting with `revision`, `action` and `changes`. Actions are `enabled`, `field`, `ipv6` and `weather`. |
| `GET /library/mosaics`, `POST /library/mosaics` | List calibrations and save with `revision`, `name`, `arrangement` and an explicit `replace` flag. |
| `GET /preview?design_id=…&device_key=…` | Rendered PNG using the saved panel's settings, without claiming hardware. |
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
