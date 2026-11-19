# ADR-0007 — Windows service identity and state

**Status**: proposed
**Date**: 2026-11-19
**Sprint / task**: `S003_WindowsService / S003.T001`

## Context

Studio's engine runs as a child of the desktop user. Its state spans the
working directory and a per-user library. A Windows service needs to start
before sign-in with its own permissions, a stable identity and a single
writer for assignment state.

## Decision

Use the built-in LocalService logon account with a service-specific SID,
machine-local state and a separate administrator-owned configuration tree.
An administrator stages the import and transfers output ownership from
desktop Studio at cutover. The import preserves the local agent UUID and
uses the latest acknowledged assignment state. See the
[Windows service contract](../../docs/windows-service.md).

## Alternatives considered

- LocalSystem would give the engine broad machine privileges for routine
  file and device I/O.
- A named local user would add account provisioning, password lifecycle and
  service-logon administration.
- Running from the desktop user's library would couple the service to that
  user's profile and let two processes write the same assignments.
- A virtual service account can present machine credentials on the network.
  LocalService's anonymous network identity fits the initial local service.
  [Microsoft LocalService](https://learn.microsoft.com/en-us/windows/win32/services/localservice-account)
  [Microsoft virtual accounts](https://learn.microsoft.com/windows/security/identity-protection/access-control/service-accounts)

## Consequences

- The SCM can start the engine before a desktop session. ACL grants identify
  this specific service, and backups can cover the whole machine data tree.
- Packaging must verify the effective service token and AX206 driver access.
  Optional elevated sensor collection needs a separate operator-authorized
  path. User-specific network mappings and credentials need explicit
  configuration for any future service integration.
