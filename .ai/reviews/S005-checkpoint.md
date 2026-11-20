# S005-checkpoint

**Date**: 2026-11-20
**Sprint completed**: `S005_BrowserAuthoring`

## State of the project

The workstation exercise passed for both AX206s. The copied console engine
imported two canvases and two calibrations. Both port paths accepted repeated
Designer and Mosaic writes and resumed the Mosaic after restart. Rollback
returned output to the original Windows service, which recorded two fresh
writes per panel. The original desktop library matched its preflight hashes
and reopened with the desktop readers. See the [rehearsal guide](../../docs/browser-cutover.md).

## What changed this sprint

| Task | Evidence |
|---|---|
| [T001](../tasks/S005.T001_EngineLibrary.md) | Versioned authoring saves, imported formats, live plugin application and conflict coverage. |
| [T002](../tasks/S005.T002_BrowserDesigner.md) | Chromium workflow and matching device preview raster. |
| [T003](../tasks/S005.T003_CompoundMosaicEditors.md) | Nested cancel, pushed slice coordinates and recovery while a peer remains active. |
| [T004](../tasks/S005.T004_CutoverRehearsal.md) | Both physical ports, staged restore, installed rollback and package check. |

The full regression run passed 574 tests. The 64-test targeted run also
included the subsequently added failed-slice retry regression. Negative
controls rejected the canvas revision, preview pixel and retry regressions
at their expected assertions. The Windows service package built successfully
and its embedded Python resolved every browser asset.

## Open risks / known gaps

The new browser code ran in a copied console engine for S005 physical acceptance.
The installed LocalService instance after rollback is the original S004
installation. Deploy and requalify the new package under LocalService before
making Browser Studio the default. The workflow matrix records desktop
operations that still use the existing application.

## Confidence assessment

Accepted for the workstation and both documented port paths. Device write
acknowledgements back the physical claims. Loopback and Chromium checks back
authoring, library and draft handling. The default launcher decision remains
separate from rehearsal acceptance.
