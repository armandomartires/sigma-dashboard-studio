# Local browser Studio

The Windows service prefers `http://127.0.0.1:8765/` for the operator screen.
The imported library supplies saved designs and panel identities. The desktop
Studio remains the editor for creating and changing designs.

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
| `GET /sources` | Qualified source references, labels, units and values with fresh, stale or unavailable state and a sample timestamp. |
| `GET /designs` | Saved design names and opaque IDs tied to their saved content. |
| `GET /preview?design_id=…&device_key=…` | Rendered PNG using the saved panel's settings, without claiming hardware. |
| `GET /events?epoch=…&after=…` | Bounded status events after a cursor. A missing epoch, service restart or expired cursor returns the latest snapshot with `reset: true`. |
| `POST /push` | Assign one saved design to one `display_ref`. Requires `design_id`, `epoch` and `revision`. |
| `POST /stop` | Clear all scheduled output. Requires `epoch` and `revision`. |

Use an `Idempotency-Key` header of 16–80 URL-safe alphanumeric, underscore
or hyphen characters on Push and Stop. Retrying the same accepted request
with the same key returns its original revision. The service remembers the
last 256 accepted keys until restart. A stale revision, a previous service
epoch or reuse of a key for a different request returns `409`. Fetch current
status before issuing another command. A `503` busy response can be retried
with the same key. Errors contain `error.code` and `error.message`.

The engine processes browser commands from a bounded queue. Preview rendering
and HTTP connections run outside its assignment loop. The browser polls with
one outstanding status request at a time.
