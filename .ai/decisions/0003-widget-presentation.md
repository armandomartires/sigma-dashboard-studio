# 0003 — Versioned widget presentation and creation defaults

<!-- FILL: Status: proposed, accepted, superseded by ADR-NNNN, or deprecated. -->

**Status**: accepted
**Date**: 2026-11-16
**Sprint / task**: `S001_DisplayClient / S001.T049`

## Context

The richer-styling request needs persistent per-element controls now, with
compound data bindings and visual internal composition following later.
Existing canvases depend on six hard-coded renderer geometries. Adding flat
fields for every text role would couple future composition to the source
catalog and silently change old artwork when defaults evolve.

<!-- FILL: The concrete event that forced a decision: commit, incident or report, and when. -->

## Decision

Store optional versioned presentation records with stable element IDs on each
widget, separately from source/live fields, and keep library-scoped creation
presets as explicit copies into new instances. The format and behavior are
specified in `../../docs/widget-styling.md`. Preserve the legacy renderer for
widgets with no effective overrides; route edited presentation through the
same canvas protocol used by the shared device raster.

<!-- FILL: The decision in one sentence, or numbered clauses. Link `AGENTS.md` or the
     normative doc rather than restating it: this file says why, that one says what. -->

## Alternatives considered

- Flat per-widget font/padding flags: convenient initially, but each extra
  internal element would require new top-level fields and special validation.
- Live inheritance from mutable defaults: smaller records, but changes to new
  widget defaults would unexpectedly change existing canvases and panel output.
- Re-render every old widget through the new layout immediately: simpler
  renderer maintenance, but changes the appearance of existing saved layouts.
- Implement compound layout/bindings now: exceeds this phase and would freeze
  composition decisions before a visual editor has been designed.

<!-- FILL: Each option not chosen, and why, including the ones that now look obvious. -->

## Consequences

Canvas/session/history boundaries retain validated presentation data and pushed
layouts deep-copy nested records. Future composition can reuse the style
namespace while adding independent binding/placement records. The tradeoff is
maintaining legacy artwork alongside the bounded layout for styled widgets;
editing a widget's style opts it into that layout, while reset restores its
legacy rules.

<!-- FILL: What this makes easier, and what it makes harder or rules out. -->
