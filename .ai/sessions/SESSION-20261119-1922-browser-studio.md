# SESSION-20261119-1922 — Browser Studio

- Date: 2026-11-19
- Agent/model: Codex desktop, GPT-6.
- Objective: Implement and validate the remaining S003 service and browser workflow.
- Context consulted: `.ai/00.CONVENTIONS.md`, the distributed Studio plan, the Windows service contract, engine assignments and the imported library.
- Tasks worked on: S003.T003, S003.T004 and S003.T002 crash recovery qualification.
- Decisions: Keep the listener on IPv4 loopback, authorize origin-scoped browser sessions and serialize revisioned Push and Stop on the service owner. Prefer port 8765 and report the actual address if that port is occupied.
- Commands and validations: Windows pytest groups printed `175 passed`, `133 passed` and `218 passed`. The final loopback regression rerun printed `2 passed`, including the new port collision test. The [native transcript](../tmp/ax206-service-S003-browser-final.txt) recorded `SCM restarted the Windows service after the controlled exit.`
- Problems: The first native install hit Windows socket error 10048. The package now reports an available loopback address. Cold boot without sign-in and physical replug still need a maintenance window.
- Commit/push: Worktree changes only.
- Next action: Qualify delayed startup and both physical ports during a workstation maintenance window.
