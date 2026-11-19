# Local agent capabilities

The desktop engine hosts an in-process local agent. It uses the working
directory's `agent-identity.json`, the same installation identity used by
the [legacy library export](library-migration.md). The first production
engine launch creates the file if needed. The identity survives engine
replacement. Fake engine processes use a test-only identity.

| Capability | Local agent behavior |
|---|---|
| Discovery | Qualifies a routable display sighting with the agent ID, driver ID and saved USB key. An unaddressable sighting retains its diagnostic information. The AX206 path uses the port-derived key when available. |
| Native samples | Reads System Monitor through the existing native collector, including Windows interface counters. Samples identify each reading by a version 1 source reference with plugin `system-monitor` and the saved source ID. The agent's telemetry capability remains available when an individual sensor reports unavailable. |
| Panel I/O | Paints or writes one RGB565 frame through the device session for the qualified target. Foreign agent IDs, driver IDs and empty keys are rejected. Successful return means the driver operation has completed. A failed transfer releases that panel's session. |
| Status and release | Reports the installation ID and independent telemetry and output capabilities. Releases an individual panel or all sessions on agent close. The agent owns the normal-user LibreHardwareMonitor reader and accepts the fresh rows forwarded by Studio's optional elevated helper. |

The engine still schedules samples and output, renders panels and Mosaic,
and owns the weather feed. Its Studio IPC projects discoveries and readings
into the existing format and qualifies legacy output keys before writing.
The engine's private `agent_status` command exposes the capability status.
Studio sends Push and Stop over those pipes. The engine owns
[assignments and restore](engine-assignments.md) and can replace the agent
independently. Engine shutdown drains current output, stops shared sampling
and closes the agent. The standalone `fill` command is a direct one-shot diagnostic.

[Capability tests](../tests/test_local_agent.py) exercise telemetry-only and
output-only agents through engine IPC. They also compare migrated references
with discoveries, reject foreign targets and simulate a panel disconnect and
an unavailable sensor while the other capability remains usable.
