# ADR-0010: macOS launchd ownership and runtime updates

**Status**: accepted for implementation; native qualification pending
**Date**: 2026-11-20
**Sprint / task**: S006.T002

## Context

Headless roles must run independently of desktop login without granting the
whole engine root access. A venv depends on its base Python. Mutable private
state and service-owned logs must not become writable code or root-opened
path redirection opportunities. No Mac is available for acceptance today.

## Decision

Use a system LaunchDaemon with explicit `_ax206dashboard` user/group,
foreground execution, bounded termination and throttled crash restart.
Reuse the shared engine/agent/combined runtime role contract.

Keep everything under `/Library/Application Support/SigmaRecon/AX206 Dashboard`,
with root-owned runtime/configuration and private service-owned state,
library, logs and discovery. Launchd's stdout/stderr use a separate
root-owned directory so the service cannot replace their paths with links.
Keep host/output lock inodes in the root-owned namespace across versions.

Build each runtime at its final versioned release path on the target Mac.
Require a root-owned, non-writable base interpreter and preserve previous
releases/data through update and rollback. Never relocate an existing venv.
Uninstall unregisters/disables the job but retains data, account and runtimes.
Fresh install is stopped/disabled; pairing and listener exposure are explicit.

Native telemetry uses unprivileged Mach/sysctl and statvfs. Unsupported GPU,
SMC/fan/temperature and network inventory remain unavailable. Root volume has
its own identity rather than borrowing the Windows C: binding.

## Consequences

Portable checks can validate generated plist structure, role/state behavior,
accounting fixtures and update failure handling. They cannot qualify launchd,
native account/ACL behavior, boot, TLS peer behavior, actual sensor results or
unprivileged IOKit/AX206 access. Native evidence tooling refuses other OSes.
Signing/notarization and the release matrix remain S006.T003.
