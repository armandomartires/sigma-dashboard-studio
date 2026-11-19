# ADR-0006 · Display behavior across an agent disconnect

**Status** Accepted on 2026-11-18

## Context

An operator can change a display's assignment or issue Stop while its agent is offline. The engine owns the current assignment for each display.

## Decision

During a disconnect, the agent may leave the last successfully written frame on the panel for as long as the hardware retains it. On reconnect, the agent must obtain the engine's current state for each display before sending another frame.

If the display has an active assignment, resume with that assignment. If its current state is stopped, keep updates stopped. Discard queued frames from the previous connection. Stop ends frame delivery and allows the existing image to remain visible.

## Acceptance

Push dashboard A and disconnect the agent. Assign B while offline and reconnect. The first new frame must belong to B. Repeat with Stop as the final action while offline. Reconnection must produce zero frame writes until a subsequent Push.
