# Engine output assignments

Studio sends Designer and Mosaic Push, Retry and Stop through the private
engine connection. The engine confirms each change after atomically saving
its assignment state to `layouts/assignments.json` in the selected library.
Push captures the requested layout. Studio keeps editing and saving its
draft in `layouts/last-session.json`, including the legacy session fields
for compatibility. Assignment revisions identify newer pushes independently
of draft changes.

With **Restore last dashboards** enabled, a fresh engine attaches to the
assignment file and Studio opens the saved draft. If the assignment file
doesn't exist, the engine imports previously pushed layouts and the Mosaic
from the version 1 session. The stopped state takes precedence over older
pushed data in the session. With restore disabled, a
fresh Studio launch starts with the default draft and empty assignments.
Restart Engine within a running Studio resumes the current assignments.
Switching library folders carries the current assignments to the new folder.

The assignment file belongs to one local installation. Restore verifies that
identity and matches a saved panel by its name and driver-local key. A
missing panel or a changed key never silently inherits the older assignment.
Push to explicitly assign a replacement. The Mosaic stores its pushed
arrangement, bezel settings and exclusions independently of the draft.

The browser service stores per-device Backlight and Orientation overrides in
the same atomic state document as the output assignments. Overrides are keyed
by the local display's device key and survive Stop and service restart.
When a setting returns to its catalog value, the corresponding override is
cleared. The engine applies the setting to the scheduled output and keeps the
assigned widgets and Mosaic geometry.

Browser Identify uses the display session's last acknowledged frame. The
scheduler reserves the selected device for a temporary white frame and its
restore, then resumes normal output. Identify has no effect on the persisted
assignment state or revision.

## Restart Agent

**Restart Agent** in the Studio header releases the local adapter and creates
another instance with the same installation identity and engine process.
When the agent disconnects, the engine stops scheduling for that connection.
An admitted USB transaction can finish. The engine discards frames that are
still rendering or waiting to be admitted. On reconnect, it schedules fresh
frames from the current assignments. A Push during the disconnect replaces
the old assignment. Stop during the disconnect clears the assignments and
leaves the last image on the panels until a later write.

Closing Studio to the tray keeps the supervised engine running. Quitting
Studio closes the engine and releases its device sessions. On reopening,
the engine restores the saved assignments according to the launch preference.

The [engine assignment tests](../tests/test_engine_assignments.py) use
simulated panels to verify byte-for-byte first writes after reconnect, stale
render rejection, and restoring pushed A while draft B remains editable
with one and two panels. See the [disconnect decision](../.ai/decisions/0006-agent-disconnect-and-reconnect.md).
