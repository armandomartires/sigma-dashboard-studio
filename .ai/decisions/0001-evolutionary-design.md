# 0001 — Grow by evolutionary design

**Status**: accepted
**Date**: 2026-11-13
**Sprint / task**: `S001_DisplayClient / S001.T001_OnePanelFill`

## Context

On 2026-11-13 the client had rules and this planning layer, and no code.
The product needs API data, a Windows/Linux/macOS GUI, and more than one
USB panel. A full design before the prototype was set aside: the hardware
protocol and the panel geometry are still being learned on this machine.

## Decision

The client grows by evolutionary design. Each requirement is one task that
designs, builds, and tests only what that requirement needs. An ADR is
written when a choice would be expensive to reverse. `AGENTS.md` stays the
rules that already hold, including the driver boundary.

## Alternatives considered

- A design document for the whole application before any code. It would
  freeze USB scheduling, the GUI toolkit, and the API model while the
  panels are still unproven.
- Feature-driven development as a full method, with an upfront domain
  model and a feature list. The feature is the unit of work here; the
  rest of that method is more process than this prototype needs.

## Consequences

- Easier to change the shape of a later feature when a panel or an API
  shows the earlier guess was wrong.
- Harder to see the whole application in one document. The current shape
  is the set of accepted tasks plus any ADR.
- A choice such as the language or the USB scheduling rule waits for the
  task that would make it costly to change, and is recorded then.
