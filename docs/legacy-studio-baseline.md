# Legacy Studio baseline

Captured on 2026-11-18 from the desktop client following S001.T068. Use
[the version 1 fixtures](../tests/fixtures/legacy_studio) as input for the
local engine and agent migration. See the [migration rehearsal](library-migration.md)
for the export command. The widget layouts and readings are synthetic.
The saved USB keys and 102 px compensation come from the calibrated workstation.

## State and process ownership

| Owner | State and behavior |
|---|---|
| Tk Studio | Holds the editable Designer widgets, selection, zoom, mode, target, undo history and draft Mosaic controls. Manages saved panels (`displays.json`), app preferences and named Mosaic arrangements (`settings.json`), plugin enablement/configuration (`plugins.json`) and the selected library's canvases, widget definitions/defaults and installed manifests. |
| DesktopRuntime | Saves version 1 `layouts/last-session.json` atomically in the selected library. The file includes the editor draft, view/selection and canvas reference, per-panel pushed layouts, and the Mosaic arrangement and pushed layout with excluded tiles. The active Mosaic persists its pushed geometry. Restore last dashboards gates loading the draft and reissuing active assignments, and was enabled on this workstation. Closing to the tray preserves the engine. Quitting saves before closing it. |
| EngineClient in Studio | Retains copies of requested single-panel and Mosaic designs, panel records, fields and weather configuration. Replays them on engine replacement, filters events by subprocess generation and supplies telemetry to the UI. Studio owns the optional elevated sensor reader and forwards fresh rows to each replacement engine. |
| Headless engine | Samples via `SensorFeed`, owns live sample histories and weather polling, applies source readings to layout snapshots, runs one-second output scheduling and Mosaic retry, and holds per-panel driver sessions. Graceful exit drains output and closes USB sessions and providers. The supervisor falls back to terminating a child that fails to exit. |
| Preview process | Renders immutable Tk-requested snapshots through the shared raster code, with one active job and coalesced pending work. Tk owns preview display and overlays. The preview process has no USB role. |

See [General settings](general-settings.md), [workspace behavior](workspace.md)
and the [engine client](../ax206_dashboard/engine_client.py).

## Private engine IPC

The current transport is newline-delimited JSON over inherited stdin/stdout.
Commands with an `id` receive a corresponding `result` or `error`. Commands
without one normally use asynchronous events.

| Commands | Effect |
|---|---|
| `ping`, `subscribe`, `sample`, `fields` | Readiness, telemetry subscription, current sweep and source configuration. |
| `weather`, `hardware_rows` | Configure engine-owned weather and inject fresh rows from the privileged local reader. |
| `scan`, `paint`, `show`, `present` | Discover panels, fill by USB key, write base64 frame bytes and render a panel plate or saved color. |
| `start`, `stop`, `mosaic`, `retry_mosaic`, `quit` | Start or replace a panel assignment, stop one target or all output, start Mosaic output, retry a tile, and release the child process. |
| Events `telemetry`, `frame`, `mosaic` | Latest sweep, named panel result with readings and values, and revision-tagged Mosaic tile results with active/pending state. |

The push acknowledgment in Studio means output was requested. Frame events
carry results after the rendering and driver call. The current single-panel
frame event carries a display name and has no assignment revision. Mosaic
output tracks revisions and reports outcomes per tile. The current Mosaic
transfer worker writes its slices sequentially within a frame. The scheduler
skips busy ticks. A failed Designer write stops that engine stream while the
supervisor retains the layout for replay. Failed Mosaic tiles are excluded and
have an explicit Retry action.
See the [engine command loop](../ax206_dashboard/engine.py).

## Providers and USB entry points

| Path | Owner and privileges |
|---|---|
| OS counters, uptime, hostname, Windows network counters and inventory, NVIDIA metrics | Engine-owned native/provider reads under the normal user. Slower CIM, external WMI and device discovery run off the one-second sample loop. |
| Accessible temperature, fan and other hardware metrics | The engine can start a normal-user bundled LibreHardwareMonitor reader. Operator setup verifies and installs PawnIO through UAC when needed. A dedicated elevated reader streams output on a private named pipe to Studio; regular Studio and engine processes retain normal permissions. |
| Weather and location | The normal-user engine polls weather and detects approximate public-IP location. Studio runs manual city search and saves the operator's selection. |
| Studio Displays, Designer, Preview and Mosaic output | Normal startup wires scan/paint/show/present to `EngineClient`. Engine `scan` calls `list_attached_panels`. Paint, plate, single-panel and Mosaic transfers use `DisplaySessions` and `AX206Display`, which communicate with the panel through PyUSB/libusb. Regular AX206 writes use the same non-elevated engine process. |
| Direct USB paths | `python -m ax206_dashboard fill` calls `fill_one` on a direct `AX206Display`. The standalone/injected UI and Studio fallback helpers in `ui.py` and `studio.py` can scan or use one-shot `fill_one`/`show_one` without the engine. |

See [System Monitor provider limits](system-monitor.md) and
[AX206 USB identity and transport](displays/ax206/README.md).
USB identity prefers the bus and port path when available. Both panels can
report the same serial, so the calibrated paths carry the left/right identity.

## Fixture and observed behavior

- `last-session.json` represents pushed A and separately edited draft B.
  A is active on Right as a Designer assignment. The saved Mosaic retains both
  ordered slots and uses A on Left while excluding Right. The nested
  status/host element retains the legacy Basic binding and the graph retains
  both System Monitor source bindings. Live history is injected for the raster
  check and is absent from the version 1 fixture.
- The compensated Mosaic measures 1062 × 320. Half-open left/right crop
  coordinates are (0, 0, 480, 320) and (582, 0, 1062, 320). The slices map to
  `port:2:8.1` and `port:2:8.4`, respectively. The fixture uses 80% brightness
  and 180° rotation on Right to exercise both transforms. These are synthetic
  output settings. The shared renderer emits 307,200 big-endian RGB565 bytes
  per physical frame. The [baseline tests](../tests/test_legacy_studio_baseline.py)
  hold the SHA-256 values for the reference Pillow/FreeType toolchain.
- Opening the session with restore enabled loads B into Designer and resumes
  the A assignments. With restore disabled, Studio starts on the factory
  draft with no live targets. Push copies the current draft to the selected
  target. Later draft edits leave that copy intact. Stop clears the active
  Designer and Mosaic assignments from the next session save and stops
  future frames without blanking the panel. A driver write already in progress
  can finish.
- Physical evidence before migration is recorded in
  [S001.T065](../.ai/tasks/S001.T065_AX206Reopen.md). Both panels reported live
  after a full restart with the 102 px calibration and no new Push. The
  fixture runs use fake engine output and did not write to those panels.

## Agent reconnect acceptance to carry forward

| Scenario | Expected observation under ADR-0006 | Legacy evidence |
|---|---|---|
| Push A, disconnect the agent, assign B, reconnect | A may remain visible during the disconnect. The first new successful write belongs to B. No queued A frame can be sent. | Simulated child loss preserves the supervisor. Replacement sends only B and reports a successful frame event. An old-generation result is ignored. |
| Push A, disconnect, optionally assign B, then Stop and reconnect | The last image may remain visible. Zero new writes occur until another Push. | Replacement receives no start command and Studio receives no frame event for the stopped output. |

The legacy exercise replaces the engine child under the same Studio
supervisor. Agent transport, reconnect fencing at the driver-write boundary,
and actual retained panel pixels are acceptance checks for the new boundary.
See [ADR-0006](../.ai/decisions/0006-agent-disconnect-and-reconnect.md).
