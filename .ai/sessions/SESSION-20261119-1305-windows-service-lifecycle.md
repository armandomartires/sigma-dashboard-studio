# SESSION-20261119-1305 — Windows service lifecycle

- Date: 2026-11-19
- Agent/model: Codex desktop, GPT-6.
- Objective: Package the native SCM lifecycle and verify the actual Studio import and AX206 output under the service token.
- Context consulted: `.ai/00.CONVENTIONS.md`, `docs/windows-service.md`, S003.T001, and the local agent and assignment implementations.
- Tasks worked on: S003.T002 and S003.T001 service-token acceptance.
- Decisions: Ship a private Windows Python runtime with a native SCM adapter. Use explicit Manual probes for the captured stopped installation and retain data on uninstall.
- Commands and validations: The focused pytest selection printed `33 passed in 43.93s`. The [elevated SCM transcript](../tmp/ax206-service-S003.T002-scm-report.txt) recorded `LocalService, import, file replacement, AX206 probes and retention checks passed.`
- Problems: The first shell lacked elevation. Windows RunAs enabled the SCM rehearsal. Physical replug, forced crash recovery and boot without sign-in are pending.
- Commit/push: Worktree changes only.
- Next action: Qualify replug and delayed startup during a workstation maintenance window.
