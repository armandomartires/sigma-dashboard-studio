# Restartable engine

Task: `../tasks/S001.T018_EngineProcess.md`.

Studio retains UI and desired dashboard state while a supervised headless child owns sampling, rendering and USB work. Backend source saves and Restart Engine replace the child and replay layouts; crash recovery is automatic. Normal UI startup routes device commands and source sampling through private JSON IPC. No networking or new dependency added.

Full suite: 82 passed. Disabling replay fails the restart regression after the initial frame succeeds. Engine-process tests verify the actual Tk design/selection/zoom/target survive restart. Child lifetime and per-panel removal/error cases are covered. UI-owned code and drawing helpers still require a UI reload for changes to appear in the UI itself.

No initial Git commit or remote exists; no commit/push made. Existing untracked files and credentials remain untouched. Next: restart Studio once to load this split, then leave it open during backend edits. Details in `docs/engine.md`.
