# SESSION-20261204-2102 — Browser source usage

- Date: 2026-12-04
- Objective: Show where the selected source is used in saved and pushed dashboards.
- Context consulted: Browser Studio mockup, canvas library, qualified bindings and assignment store.
- Task: [S009.T008](../tasks/S009.T008_BrowserSourceUsage.md)
- Decisions: Keep saved canvases and pushed copies visible separately. Record the canvas name for future pushes and use the output name for older assignments.
- Verification: Three focused tests passed. The previous installed browser assets failed the new Used By check in an isolated fixture.
- Handover: The workspace contains the update for review. The previous Browser Studio deployment continues serving the workstation.
