# 0004 — Flat compound widgets and independent element bindings

<!-- FILL: Status: proposed, accepted, superseded by ADR-NNNN, or deprecated. -->

**Status**: accepted; flat-only scope superseded by [0005](0005-bounded-nested-compounds.md)
**Date**: 2026-11-16
**Sprint / task**: `S001_DisplayClient / S001.T053`

## Context

The compound-widget request needs multiple independent bindings now, while a
larger visual authoring tool is still future work. Existing six widget kinds
already own formatting, clipping, histories, network and weather presentation.
Nested live fields would otherwise enter edit history and stale values could
cross between plugins with similarly named sources.

<!-- FILL: The concrete event that forced a decision: commit, incident or report, and when. -->

## Decision

Represent a compound as a versioned flat list of ordinary leaf widgets in a
local design area, with plugin-qualified bindings per leaf and a separate
reusable definition library. Parent resizing scales that area. Reuse existing
renderers/style controls and recursively separate transient readings from
layout/history. See `../../docs/compound-widgets.md` for the normative schema.

<!-- FILL: The decision in one sentence, or numbered clauses. Link `AGENTS.md` or the
     normative doc rather than restating it: this file says why, that one says what. -->

## Alternatives considered

- Flat canvas groups: preserve arrangement but provide neither an independent
  compound identity nor a reusable definition and do not bound internal content.
- New drawing primitives and a full visual editor immediately: duplicate the
  existing six renderers and freeze authoring decisions before user feedback.
- Arbitrary recursive compounds: complicate selection, clipping and runtime
  limits. Version 1 deliberately permits 32 leaf elements and no nesting.
- Live links to saved definitions: edits would silently change existing canvases
  and pushed layouts; independent copies preserve explicit Push behavior.

<!-- FILL: Each option not chosen, and why, including the ones that now look obvious. -->

## Consequences

The new type is additive to existing saved canvas/session formats. Element IDs
are local and stable; presentation and bindings remain independently editable.
The focused editor uses list selection and exact geometry with a shared raster
preview; direct manipulation/nesting can follow separately. Plugin-qualified
snapshots carry through existing engine pipes without adding a new sampler or
USB boundary. Catalog-only plugins still need their own reader to supply values.

<!-- FILL: What this makes easier, and what it makes harder or rules out. -->
