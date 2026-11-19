# ADR-0008 - Agent enrollment and transport

**Status**: accepted
**Date**: 2026-11-19
**Sprint / task**: `S004.T001`

## Context

S003 qualified a loopback browser operator and a Windows service with durable
installation identities. S004 introduces a second machine. Hostnames cannot
identify agents, and possession of an agent credential must not authorize
administration of the engine.

## Decision

Use an opt-in, separate HTTPS agent endpoint with out-of-band PEM trust and
normal certificate/hostname verification. A loopback-authorized operator issues
a short-lived one-use invitation. Enrollment binds a random agent-generated
credential to its existing UUID; the engine persists only its hash and revocation.
Connections negotiate protocol 1 and grant only connection presence in T001.
New sessions fence old ones; revocation is checked on every request.
The normative contract and recovery procedure are in [paired agents](../../docs/paired-agents.md).

## Alternatives considered

- Exposing the browser endpoint on the LAN would mix operator and agent trust.
- Trust on first use would allow endpoint substitution during initial pairing.
- Mutual TLS would require an additional client certificate issuance and rotation
  lifecycle. Verified server TLS and high-entropy per-agent credentials meet this
  enrollment scope without a runtime certificate-generation dependency.
- Hostname-based identities would merge the required same-name agent pair.

## Consequences

Operators provision certificates and distribute invitations through a trusted
channel. Certificate replacement requires explicit trust reprovisioning.
Registry writes serialize with enrollment and revocation. Restart preserves
revocation but expires invitations and sessions. Existing service deployments
remain loopback-only until configured. Remote telemetry, frame permissions and
assignment reconciliation remain subsequent S004 tasks.
