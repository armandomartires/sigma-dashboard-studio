# 0005 — Bounded recursive compound widgets

**Status**: accepted
**Date**: 2026-11-17
**Sprint / task**: `S001_DisplayClient` / `S001.T060`

## Context

The user requested nested compounds after completing the flat visual editor.
ADR-0004 deliberately excluded nesting; the existing recursive raster and layout
copy paths make a bounded extension possible without introducing a second model.
This decision supersedes only ADR-0004's flat-only scope.

## Decision

Permit bounded recursive children in the existing version-1 compound shape.
Use modal drill-down editors whose Apply updates the enclosing draft; only the
outer Apply edits the canvas. Keep plugin/source bindings on ordinary leaves.
Validate the complete proposed canvas before accepting a nested structural edit.
The normative limits and behavior live in [compound widgets](../../docs/compound-widgets.md).

## Alternatives considered

- Flatten saved compounds on insertion: loses independent reusable compositions.
- Unbounded recursion: makes hostile files and editor/render work unpredictable.
- A separate nested widget kind/version: duplicates an already recursive shape.
- Edit descendants directly on the main canvas: undermines draft cancellation
  and makes overlapping containers and local coordinates ambiguous.

## Consequences

Existing flat files retain their behavior. Older clients reject nested files
rather than partially loading them. Limits bound traversal and rendering costs;
IDs stay local to sibling lists. Copies need fresh editor identities at every
level, while moving/wrapping preserves existing instance navigation memory.
Full ancestry is required in Used By and legacy navigation keys. Separate drafts
cost memory but preserve predictable Cancel/Undo semantics at each level.
