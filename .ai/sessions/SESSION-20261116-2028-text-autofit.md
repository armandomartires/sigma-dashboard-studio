# SESSION-20261116-2028 — Fixed and fitted widget text

<!-- FILL: A record of one working session, written as it ends. Fill every field; a
     blank field and a field answered "none" mean different things. -->

- Date: 2026-11-16 (Europe/Paris).
- Agent/model: Codex desktop, GPT-6.
- Objective: Let widget text keep its requested size in compact frames, with independent autofit ON/OFF.
- Context consulted: User screenshots; AGENTS.md; .ai conventions and active plan; widget style model, Inspector and shared raster; engineering debugging skill.
- Tasks worked on: S001.T050.
- Decisions: Optional per-element autofit defaults ON for older records. OFF preserves requested font size and clips its drawing surface; choosing fixed units from AUTO starts fitting OFF. Single-line styled TEXT uses its available height and does not wrap hostnames.
- Commands and validations: Pre-fix compact-frame regression printed `2 failed, 1 passed in 0.36s` because requested 24 PX became 20 and 10. Final full suite command is in the task brief; result `309 passed in 205.98s (0:03:25)`. Inspected `.ai/tmp/text-autofit-preview.png`, showing fixed and fitted text in compact frames.
- Problems: None remaining. No hardware Push or modification of the user's current layout. Reused ignored local .venv dependencies via PYTHONPATH and project-local temporary/cache directories.
- Commit/push: None; repository still has no initial commit or configured remote, with all existing project files untracked. Unrelated files and credentials remain untouched.
- Next action: Reopen Studio, choose PX for the desired text element, enter its size and leave AUTOFIT OFF to retain it independently of frame dimensions.
