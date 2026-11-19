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

### S007 · Mobile roles and hardware qualification

Start T001 after S002 contracts are sketched, alongside S003. T002–T004 need the paired-agent contract from S004. Standalone mode also needs the library, rendering and Studio workflows from S005.

| Task | Implementation scope | Acceptance evidence |
|---|---|---|
| T001 · Run feasibility probes | On Android test USB host permission, AX206 frame transfer, hub power, lock/screen-off and detach/reattach. On iOS test foreground telemetry, suspension/resume and available accessory APIs on the intended hardware. Evaluate how the engine and renderer can be embedded, including footprint and compatibility. | Produce a device/OS/role matrix with measured outcomes and a choice of mobile runtime. Mark direct AX206 and background behavior individually. |
| T002 · Android agent and standalone | Pair as an agent and advertise verified metrics/outputs. Embed a local engine for standalone mode, serve Studio locally and persist designs. Enable connected-device operation according to T001 results. | Perform a standalone edit/preview/push without a desktop engine, then switch to paired mode. Test permission loss, screen lock and reconnect on qualified hardware. |
| T003 · iOS agent and standalone | Provide foreground agent operation, embedded standalone engine and local preview. Support output through a paired display agent. Scope direct accessories and background behavior from T001. | Create and reopen a dashboard offline, pair to a desktop engine in agent mode, and drive a remote display from the standalone engine. Suspension and resume report freshness accurately. |
| T004 · Role transitions and release | Define what happens to local designs, credentials and active outputs when switching roles. Document power, network and accessory requirements from real tests. | Repeated switches preserve libraries, release hardware ownership and avoid duplicate agents. Publish the tested capabilities for each platform. |

## Decision gates and release evidence

- **Before S002 implementation:** confirm the existing per-installation restore preference. The first milestone is a saved dashboard that survives closing Studio and restarting the local agent under ADR-0006.
- **Before LAN access:** choose pairing and credential recovery, operator authentication and transport version support. Review the distinction between authorizing one agent and administering an engine.
- **Before mobile implementation:** use the feasibility results to select embedding technology and supported modes. Android documents USB connected-device foreground services. Apple defines specific background execution modes and an MFi accessory framework. Test on target devices before assigning support. [Android service types](https://developer.android.com/develop/background-work/services/fgs/service-types) · [Apple background modes](https://developer.apple.com/documentation/xcode/configuring-background-execution-modes) · [Apple External Accessory](https://developer.apple.com/documentation/externalaccessory/)
- **At each sprint review:** run the existing Python suite and relevant new contract or migration regressions, attach hardware observations where the sprint claims physical support, and record any untested combinations. Use measured performance from S004 to decide whether compression or agent-side rendering deserves its own sprint.
- **Future drivers:** design the capability contract and exercise a fake output with different dimensions/format. Select a second physical model and its acceptance hardware in a later scoped task. AX206 remains the physical reference throughout this plan.
