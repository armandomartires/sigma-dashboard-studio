# S004 installed-service qualification

**Date**: 2026-11-19
**Sprint completed**: None; implementation and workstation acceptance are in review.

## State of the project

The installed Windows service is paired with the persistent AlmaLinux 10 WSL2
agent. Both real AX206s are actively updating the saved Windows + Linux canvas,
with independently qualified CPU and RAM readings from both operating systems.
The existing named canvases remain intact. This supersedes the installed-service
qualification gap in the [earlier review](S004-development-review.md).

## What changed this sprint

[Roadmap](../30.ROADMAP.md), [T004 brief](../tasks/S004.T004_TwoHostQualification.md)
and [paired-agent runbook](../../docs/paired-agents.md) own scope and behavior.
The new `tools/pair_wsl_service.py` provisions and verifies the installed path.

Observed and addressed during this session:

- The installed service had no TLS pairing endpoint. A protected one-year
  certificate and service-SID read access were provisioned; the listener runs
  under account SID S-1-5-19 with its dedicated service SID enabled.
- WSL timed out reaching the installed runtime although the earlier developer
  runtime worked. A firewall allowance now names only that executable, local
  WSL gateway, current WSL peer address and pairing port. No LAN-wide rule was added.
- A timed-out enrollment left an unaccepted credential file. The helper verifies
  engine identity and active registry membership, backs up that unaccepted file
  and enrolls safely. Credentials for another engine are left untouched.

Acceptance evidence:

- Both physical panels confirmed 7–8 distinct driver writes in an eight-second
  window. Windows and Linux CPU, RAM, hostname and uptime were fresh; both hosts
  actually report the same hostname and retain distinct UUIDs.
- Pausing only the verified Linux agent made its values unavailable and cleared
  histories, while Windows output continued. Resume restored a one-sample history.
- Restarting the installed service restored both dashboard assignments and
  reconnected the still-running Linux agent without re-enrollment.
- Targeted pairing, telemetry, routing, Studio and service regressions: **51 passed**.
  The helper compiles and was exercised through the real elevated service path.
- Evidence: `.ai/tmp/S004-installed-pairing/report.json` and `recovery-report.json`.
  Those reports exclude credentials; access is restricted. The user-approved
  Windows service and Linux agent remain running with output active.

## Open risks / known gaps

- Separate physical LAN hosts and direct Linux USB remain unqualified. WSL2
  validates an actual Linux provider on this workstation, not separate hardware.
- Agent boot packaging remains S006. The Linux process runs from the checkout
  with private state under `~/.local/state/ax206-dashboard`; the setup does not
  install a distro boot service. A changed WSL network scope needs reconfiguration.
- The combined S002/S003/S004 worktree still awaits commit/release reconciliation.

## Confidence assessment

Confident: LocalService endpoint access, actual WSL enrollment, mixed CPU/RAM
rendering on both AX206s, data-gap recovery and installed-service restart.
Untested: the independent-host/USB cases above. The browser session was expired
by the restart and needs unlocking again with the existing access code.
