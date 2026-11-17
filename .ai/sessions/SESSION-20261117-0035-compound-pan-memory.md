# SESSION-20261117-0035 — Per-compound pan memory

- Date: 2026-11-17, Europe/Paris
- Agent/model: Codex
- Objective: Reopen each compound at its own previous viewed area without changing shared zoom/grid/snap behavior.
- Context consulted: AGENTS.md, .ai conventions/plan/git workflow, project-workflow skill, compound model/editor/viewport, canvas/session persistence, settings and existing regressions.
- Tasks worked on: S001.T058_CompoundPanMemory.
- Decisions: Optional stable editor_id metadata identifies new compound instances; saved-widget/template copies regenerate it, while normal saves and undo snapshots preserve it. Legacy identity falls back to library/canvas/widget ID without opening-time mutation. Store normalized design centers in a 512-entry recent-use settings map. Debounce navigation for 350 ms, flush on pan end/close, retain in-memory state on error, and defer restoration clamping until actual viewport dimensions are known.
- Commands and validations: Original reopen check failed (263,123 reset to 60,40). Focused pan/preferences/compound/zoom/visual suite 77 passed in 110.00s; template-copy/legacy checks 2 passed in 6.34s. Tests cover fresh settings, independent copies, identity persistence/signature isolation, Apply/Cancel, resizing/first mapping, bounded/invalid data and I/O recovery. Full suite 458 passed in 411.16s (0:06:51); final cache/update validation 7 passed in 0.37s, including oversized integers.
- Problems: Session fixture needed its required zoom field. First-open fallback canvas dimensions could clamp away the saved center; restoration now waits for actual layout. No unresolved implementation issue.
- Commit/push: None; no initial commit or remote. Baseline files remain untracked; credentials and unrelated work untouched. No physical output or real user settings/library writes during verification.
- Next action: Reopen Studio once; each compound resumes its saved pan automatically when zoom permits.
