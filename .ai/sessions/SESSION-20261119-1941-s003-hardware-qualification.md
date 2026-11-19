# SESSION-20261119-1941 — S003 hardware qualification

- Date: 2026-11-19
- Agent/model: Codex desktop, GPT-6.
- Objective: Demonstrate delayed service output before Windows sign-in and isolate each AX206 during a physical replug.
- Context consulted: S003.T002, S003.T004, the Windows service lifecycle runbook and service status API.
- Tasks worked on: S003.T002 and S003.T004.
- Decisions: Use the retained rehearsal copy and compare accepted frame timestamps with the first Windows interactive sign-in. Watch the peer's driver writes while each port is physically absent.
- Commands and validations: The `Arm` phase printed `ARMED. Both assignments are saved and delayed startup is enabled.` Both panels accepted consecutive writes. `Boot` printed `Windows has not completed a new boot since setup.` The Windows Kernel-Boot log independently showed no event after arming.
- Problems: The operator reported seeing both dashboards at sign-in. The boot record did not corroborate a new full boot. Physical replug is pending.
- Commit/push: Worktree changes only.
- Next action: Keep both panels connected through a full shutdown and power-on. Run the `Boot` phase against the same evidence directory, then qualify Left and Right separately and run `Finish`.
