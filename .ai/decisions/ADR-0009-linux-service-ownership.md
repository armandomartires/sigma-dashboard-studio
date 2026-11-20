# ADR-0009: Linux service ownership and roles

**Status**: accepted
**Date**: 2026-11-20
**Sprint / task**: S006.T001

## Context

Linux must host an engine without panels, act as an outgoing agent, or own
local output with an engine. Runtime code and pairing credentials must not
depend on an interactive user's home. Two USB owners must not race.

## Decision

Use one system unit and an explicit `engine`, `agent` or `combined` role.
Run as the dedicated non-login `ax206-dashboard` account, with root-owned
runtime in `/opt/ax206-dashboard`, root-owned configuration under
`/var/lib/ax206-dashboard/config`, and separate service-owned state, library,
logs and discovery directories. Reuse the existing version 1 service path
contract rather than introduce a second persistence schema.

Engine-only has local telemetry but no local USB implementation. Combined
adds local USB; agent-only connects outward with telemetry and optional USB
output. It does not expose operator authority. Enrollment/listener exposure
remains explicit, independently of installation.

Use a group-scoped 0660 udev rule matching only USB 1908:0102 and a
tmpfiles-provisioned `/run/lock/ax206-dashboard.lock`. Linux desktop/CLI,
combined and outgoing output agents use the same flock through the existing
output boundary. Engine-only does not acquire output ownership. Never unlink
the lock during normal operation.

The unit uses systemd readiness notification and bounded SIGTERM shutdown,
with filesystem hardening and no ambient capabilities. Journal captures
startup/agent failures; the engine also keeps its existing rotated file logs.
Uninstall unregisters service/udev while retaining runtime, account and data.

## Consequences

The system unit can start without desktop login. USB requires explicit
service-group access and actual Linux hardware verification. Retained data
prevents accidental fresh reinstall over existing credentials. Native package
formats, pinned releases and cross-version upgrade gates remain S006.T003.
WSL systemd evidence cannot qualify independent-host boot or physical USB.
