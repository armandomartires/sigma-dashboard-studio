# SESSION-20261116-2210 — Compound widgets with independent source bindings

<!-- FILL: A record of one working session, written as it ends. Fill every field; a
     blank field and a field answered "none" mean different things. -->

- Date: 2026-11-16 (Europe/Paris).
- Agent/model: Codex desktop, GPT-6.
- Objective: Combine independently bound elements from the same/different plugins in one reusable compound widget.
- Context consulted: AGENTS.md; .ai conventions/active plan; Designer/style model, rendering, live/engine feeds, session/history/autosave and source Used By paths.
- Tasks worked on: S001.T053.
- Decisions: ADR-0004. Versioned flat leaf composition in local design pixels, plugin-qualified snapshots, existing renderers with scoped clips, draft editor and independent named saved definitions. No nested compounds or direct canvas manipulation in this phase.
- Commands and validations: Final full suite command recorded in the brief printed `390 passed in 248.91s (0:04:08)`. Reverting recursive history only in an isolated interpreter made the sensor-noise regression fail (`1 failed in 0.35s`); nested autosave signature test also failed before fixing desktop projection (`1 failed in 0.34s`). Tests exercise real fake-USB engine restart. Inspected shared-raster `.ai/tmp/compound-preview.png` combining CPU gauge, RAM and weather/location.
- Problems: None remaining. Final review found desktop autosave also needed recursive projection; fixed and retested. Existing data-source readers are reused; catalog-only plugins remain unavailable. No hardware Push or user's saved-library modifications performed.
- Commit/push: None; repository has no baseline commit or configured remote and all existing files remain untracked. Unrelated work and credentials untouched.
- Next action: Reopen Studio; Make Compound/New Compound, Edit Contents and Save Widget expose the new workflow. Advanced direct visual editing remains future work.
