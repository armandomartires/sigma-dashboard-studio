# Distributed Dashboard Studio implementation plan

**Status** Proposed on 2026-11-18. See the [active plan](../20.PLAN.md) for scheduled work and current task status. Sprint numbers describe delivery order. Calendar estimates depend on the first migration rehearsal and access to test hosts. Promote tasks to individual implementation briefs as each sprint is scheduled.

## Product and ownership

A single desktop installation supplies an engine, a local agent and a browser Studio. Adding a machine pairs another agent. A telemetry-only server, a display-only host and a machine doing both participate in the same installation. An operator can place a Linux metric and a Windows metric on either AX206 regardless of where the engine runs.

| Owner | Durable state and work |
|---|---|
| Engine | Serve Studio and its API. Own libraries, plugin configuration, named designs, draft recovery, last pushed assignments and restore policy. Aggregate agent samples and their freshness, fetch network sources such as weather, keep bounded histories, render previews and frames, and crop Mosaic tiles. |
| Agent | Keep its installation identity and pairing credential. Discover local sources and displays, report capabilities, sample native providers and own per-panel driver sessions. Advertise telemetry and output independently. Report delivery success after the driver call completes. |
| Studio | Configure the engine, agents, plugins and displays. Edit widgets, canvases and arrangements. Keep selection, gestures and undo local to an editing session. Save drafts and explicitly Push or Stop through the engine API. |

Keep the current one-second dashboard cadence and a single shared raster implementation initially. Give each output a bounded queue with only the newest pending frame. A blocked panel must never delay sampling or another panel. Frames identify their assignment revision so a late frame cannot reactivate stopped or replaced output. Distinguish requested output, last successful driver write and current connectivity in Studio.

The engine marks disconnected outputs stale. The accepted [agent disconnect and reconnect decision](../decisions/0006-agent-disconnect-and-reconnect.md) defines frame retention, assignment recovery and Stop behavior.

## Starting point and migration path

Today Tk launches the engine over inherited JSON pipes. Studio retains editable and pushed layouts, the engine samples and drives USB, and the desktop preview has its own render process. Start from `engine.py`, `engine_client.py`, `session.py`, `live.py`, `driver.py` and `present.py` in `ax206_dashboard/`. Use the existing fake driver for repeatable failure tests and the workstation for physical acceptance. The current Tk workflow is the reference during migration.

Persist an agent ID independently of hostname or address. Qualify a metric by agent, plugin and existing source ID, and qualify a physical output by agent and driver-local device key. Keep human names editable. The two local AX206 panels can report the same serial. Use their calibrated port paths and require explicit reassignment if movement makes identity ambiguous. Introduce a default local agent when reading legacy layouts, including nested compound bindings, secondary graph sources and Mosaic tiles. Rehearse on a copy of the library, preserve originals, and exercise rollback before changing the default launch path.

## Implementation backlog

Within each sprint, tasks run top to bottom unless a dependency below allows parallel work. Each row describes a reviewable deliverable and the evidence required to close it.

### S002 · Local engine and agent boundary

| Task | Implementation scope | Acceptance evidence |
|---|---|---|
| T001 · Capture the baseline | Inventory Tk-owned state, engine commands/events, provider privileges and USB call sites. Build representative legacy fixtures and record the current raster, panel mapping, Push, Stop and restore behavior. Include the ADR-0006 reconnect cases. | Baseline includes a compound, a dual-source graph, distinct draft and pushed layouts, and a calibrated Mosaic. Expected results are recorded before migration. |
| T002 · Define identity and compatibility | Version source and display references, create persistent local agent identity, and add a legacy reader plus reversible migration. | Reopen the same library twice. Bindings stay stable, both panels remain distinct, draft B and pushed A stay separate, and the original library still opens with the old client. |
| T003 · Extract local capabilities | Introduce a local agent adapter for discovery, samples, driver writes, status and release. Move native system providers and USB ownership behind it. Keep network providers on the engine. | Fake telemetry-only and output-only agents work. Unplugging a panel or disabling a sensor leaves the other capabilities usable. |
| T004 · Transfer output ownership | Put active assignments, revisions, Stop and restore decisions in the engine. Make Tk attach through the adapter and exercise agent restart independently. | With one panel and then both, push A, edit B, close Studio and restart the local agent. A resumes when restore is enabled, B stays editable, and stopped output stays stopped. |

### S003 · Windows service and first browser workflow

Depends on S002. The browser workflow can use the fake agent while the service installer is being exercised.

| Task | Implementation scope | Acceptance evidence |
|---|---|---|
| T001 · Define installation and state ownership | Select service account, explicit data/library paths, log destination, startup policy and import procedure for the current working-directory installation. Separate operator-authorized sensor setup from service startup. | A rehearsal under the service account can read the imported library, persist changes and open USB. Missing sensor permission is visible and basic output works. |
| T002 · Package the Windows lifecycle | Implement install/start/stop/restart, graceful driver release, crash recovery and uninstall with data retention. Prevent the old launcher and service from claiming the same panel. | Cold boot without logging in, reconnect the two panels, restart the service and uninstall/reinstall against retained data. Record outcomes for each panel. |
| T003 · Serve a local Studio API | Add versioned inventory, source readings, saved designs, preview, Push, Stop and status events. Define request errors, duplicate command handling, browser session authorization and origin checks. Default to loopback. | Contract tests exercise reconnect, repeated Push, stale revisions and unauthorized writes. A slow browser cannot stall output. |
| T004 · Deliver the browser operator screen | List agents and panels, show fresh/stale metrics, preview a saved dashboard, target one panel and observe the last write. | After reboot, open a fresh browser, see restored output, push a saved design and close the tab. The panel continues refreshing. |

### S004 · Paired agents and mixed-host dashboards

Depends on S003 for the service and API. Use a second desktop agent for protocol fixtures and a real Linux host for the sprint demonstration.

| Task | Implementation scope | Acceptance evidence |
|---|---|---|
| T001 · Pair and revoke | Design agent-initiated authenticated encrypted connections, explicit enrollment, local credential storage and revocation. Define version negotiation and separate operator authority from agent permissions. | Pair two agents with identical hostnames, reject an expired invitation, revoke one and prove only the remaining agent can reconnect. |
| T002 · Ingest remote telemetry | Carry agent identity, source capability, units, timestamps, sample sequence and availability. Define stale thresholds and history reset on agent restart. Add a minimal Linux metrics provider. | Display two CPU sources simultaneously. Simulated duplicate, late and missing samples preserve source ownership and expose gaps correctly. |
| T003 · Route frames and reconcile reconnects | Negotiate dimensions, pixel format and output capabilities. Send frames and per-output results over the paired connection. Fence old sessions and reconcile the current assignment after reconnect. | Exercise slow writes, dropped connections, Stop while offline and reassignment before reconnect. Healthy panels continue and superseded frames never resume. |
| T004 · Prove a two-host deployment | Add agent/source selection and per-target status to Studio. Measure frame bandwidth, latency, memory and recovery at the existing one-second cadence with one and two panels. | One Windows-attached panel shows Linux and Windows readings. Removing Linux marks only its readings unavailable. A display-agent outage and recovery are visible from the engine host. |

### S005 · Browser authoring and migration parity

Depends on S004 identities and S003 API. Deliver each workflow against the engine renderer and a copied existing library.

| Task | Implementation scope | Acceptance evidence |
|---|---|---|
| T001 · Engine-backed library and sources | Support canvases, templates, saved widgets, defaults, plugin enablement/configuration and source inspection. Version edits to handle simultaneous browser sessions. | A migrated library round-trips. Concurrent saves surface a recoverable conflict. Editing a template copy preserves the original. |
| T002 · Single-canvas Designer | Port catalog placement, geometry, selection, undo/redo, style controls, source binding and live preview. Reuse engine-rendered artwork beneath editing overlays. | Reopen a legacy canvas, edit a styled value and a dual-source graph, undo, save and push. Preview pixels match the frame submitted to the driver. |
| T003 · Compound and Mosaic editors | Port nested draft editing, saved-widget copies, arrangement calibration, bezel cropping, independent retry and pushed-slice status. | Outer Cancel discards nested edits. Editing an arrangement leaves pushed coordinates intact until Push. One failed slice can recover independently. |
| T004 · Cutover rehearsal | Compare existing desktop workflows against browser equivalents, including display identification, settings, weather, plugin management and sensor setup. Assign each desktop-only preference a migration or retirement decision. | Restore an exported installation, run the parity checklist on both panels and demonstrate rollback. Review the results before making browser Studio the default. |

### S006 · Desktop service portability

Depends on S003 service ownership and S004 contracts. Packaging and provider work can overlap S005. Reuse the same compatibility fixtures across hosts.

| Task | Implementation scope | Acceptance evidence |
|---|---|---|
| T001 · Linux installation | Package engine-only, agent-only and combined roles with systemd, scoped USB access, explicit config/data paths and logs. Extend the Linux provider inventory. | Boot without desktop login. A Linux engine runs with zero attached panels and drives a paired Windows agent. Verify Linux AX206 access on physical hardware. |
| T002 · macOS installation | Package the same roles under launchd, establish install/update permissions and implement supported local metrics. Qualify AX206 separately from engine hosting. | Verify boot, service restart, pairing and uninstall on a Mac. Record physical USB and sensor results against the tested OS and hardware. |
| T003 · Compatibility and release | Exercise supported engine/agent version combinations, schema upgrades, backup/restore and rollback. Publish the tested matrix by OS, role, metric and output driver. | A clean install and an upgrade pass on each supported platform. Unsupported capabilities have explicit availability states. |

### S007 · Mobile displays

Reuse S004's authenticated output protocol and S005's Browser Studio. The operator selects a dashboard in Studio and pushes it to a paired phone or tablet. The server owns rendering, assignments and any AX206 connection. Each mobile app presents the assigned frames on its own screen and offers a persistent Always On setting while the display view is visible.

| Task | Implementation scope | Acceptance evidence |
|---|---|---|
| T001 · Prototype a mobile display | Build an Android app with embedded CPython for enrollment and frame delivery. Use the native Android idle-timeout API for Always On. | Select a dashboard in Studio and receive its live frames over TLS. Check normal timeout with Always On off and live output past the timeout with it on. |
| T002 · Qualify Android display | Verify output on intended phones and tablets, including resize, background/resume, pairing recovery and stale frames. | Confirm fresh assigned frames after reconnect, and clear output after Stop or loss. Record tested devices and Android versions. |
| T003 · Deliver iOS display | Use the same output protocol and a native iOS dashboard view with a persistent `isIdleTimerDisabled` preference while visible. | Pair, show the Studio-selected dashboard, and measure screen timeout with the setting off/on, Stop, suspension and recovery on target devices. |
| T004 · Mobile release | Document server, invitation, power and network requirements. Verify pairing revocation and app upgrades on both platforms. | Publish device and OS results, restore behavior and release limitations. |

### S008 · Desktop dashboard outputs (proposed)

Reuse the engine renderer and its Push, Stop and restore behavior. Target Windows, macOS and Linux. Feasibility can run alongside S007 and uses the existing desktop output contracts.

| Task | Implementation scope | Acceptance evidence |
|---|---|---|
| T001 · Verify desktop output feasibility | Test an overlay in the signed-in session and a dedicated dashboard on a directly attached secondary monitor. Check what each OS permits during a normal lock, including the tested Linux desktop environment and X11 or Wayland session. Where the workstation cannot keep the attached monitor showing live content under its normal lock policy, test an independently driven second screen using a paired display agent. | Record the OS, session type, display connection and whether fresh frames remain visible. Verify that the workstation still requires its normal authentication to unlock. Treat screen power-off and system sleep as separate cases. |
| T002 · Deliver desktop overlay | Add an assignable dashboard overlay within the signed-in desktop, with monitor selection and show/hide controls. | Push an existing dashboard, close Studio and confirm live updates. Verify Stop and recovery after monitor changes on each tested OS. |
| T003 · Deliver lock-visible second screen | Add an assignable full-screen dashboard for the qualified display setups. Keep lock-visible output opt-in and show only the assigned dashboard while the workstation is locked. | Lock the workstation and observe changing readings on the second screen throughout the lock. Verify that the primary desktop stays protected and that unlock, Stop and display reconnect behave correctly. Publish the supported connection and session types per OS. |

## Decision gates and release evidence

- **Before S002 implementation:** confirm the existing per-installation restore preference. The first milestone is a saved dashboard that survives closing Studio and restarting the local agent under ADR-0006.
- **Before LAN access:** choose pairing and credential recovery, operator authentication and transport version support. Review the distinction between authorizing one agent and administering an engine.
- **Before claiming mobile support:** verify foreground output and automatic screen timeout on target devices. Manual locking and app backgrounding follow the OS lifecycle. [Android keep screen on](https://developer.android.com/develop/background-work/background-tasks/awake/screen-on) · [Apple idle timer](https://developer.apple.com/documentation/uikit/uiapplication/isidletimerdisabled)
- **At each sprint review:** run the existing Python suite and relevant new contract or migration regressions, attach hardware observations where the sprint claims physical support, and record any untested combinations. Use measured performance from S004 to decide whether compression or agent-side rendering deserves its own sprint.
- **Future drivers:** design the capability contract and exercise a fake output with different dimensions/format. Select a second physical model and its acceptance hardware in a later scoped task. AX206 remains the physical reference throughout this plan.
