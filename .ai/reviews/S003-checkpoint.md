# S003-checkpoint

**Date**: 2026-11-19
**Sprint completed**: `S003_WindowsService`

## State of the project

- Both AX206s accepted frames 22 seconds before the first interactive sign-in after a full Windows boot. [Boot audit](../tmp/s003-hardware-coldboot-retry/boot.txt)
- Unplugging each panel left its peer updating. Both panels resumed at the original ports upon reconnection. [Left replug](../tmp/s003-hardware-qualification/left.txt) · [Right replug](../tmp/s003-hardware-coldboot-retry/right.txt)
- The sprint's grouped Windows suite passed 527 tests before the final boot fixes. The affected service, Studio API and weather suite passed 24 tests after those fixes.

## What changed this sprint

The sprint delivered the Windows service and local browser operator. [Roadmap](../30.ROADMAP.md)

- [S003.T001 service state](../tasks/S003.T001_WindowsServiceState.md)
- [S003.T002 service lifecycle](../tasks/S003.T002_WindowsServiceLifecycle.md)
- [S003.T003 local Studio API](../tasks/S003.T003_LocalStudioAPI.md)
- [S003.T004 browser operator](../tasks/S003.T004_BrowserOperator.md)

## Open risks / known gaps

- The saved panel identity follows the USB port path. Moving the cable to a different port still requires rebinding. [R-01](../40.RISK_REGISTER.md#register)

## Confidence assessment

- Verified on the workstation: real USB writes, no-sign-in boot, individual replug, imported data, and local browser output.
- Untested in practice: workstation and hub combinations other than this calibrated pair.
- Needs review: the service installer and browser authorization worktree changes.
