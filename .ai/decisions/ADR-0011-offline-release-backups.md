# ADR-0011: Offline backups and explicit candidate qualification

**Status**: accepted · 2026-11-21

## Context

Runtime updates must preserve draft/pushed separation and private identities,
credentials and revocation state. The available workstation cannot establish a
native macOS release or direct Linux USB qualification. All development builds
still carry application version 0.1.0.

## Decision

Keep the existing runnable version-1 schemas and protocol. Test exact source
builds in separate processes. Reject non-integer schema versions. Version-2 agent
library exports remain interchange snapshots, not runnable replacement sessions.

Provide a version-1 offline private directory backup of config/state/library with
bounded file sizes/hashes and portable paths. Require explicit confirmation that
all writers are stopped; never infer online consistency. Restore only into a new
same-OS staging tree, rebase fixed configuration paths, preserve identity/private
bytes, validate formats and never start or register a service. Administrators
restore platform ownership and registrations separately. Keep the previous full
runtime for rollback. Backups are trusted local artifacts, not signed/encrypted
imports or a cross-OS migration mechanism.

Emit candidate package inventories and exact headless version pins. They describe
artifact contents and provenance, not authenticity or native qualification.
Publish platform/role/metric/driver evidence and open gates separately; no tag,
automatic update feed or qualified cross-platform release follows from portable
tests alone.

## Consequences

Offline backup requires downtime and additional private disk space. Failed
operations can leave private incomplete staging trees; existing installations are
never overwritten. Restore does not widen service permissions or run duplicate
identities. Candidate native service replacement, signing/distribution and missing
physical/native qualification remain explicit release gates.
