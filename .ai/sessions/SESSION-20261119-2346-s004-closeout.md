# SESSION-20261119-2346 - S004 closeout

- Date: 2026-11-19–2026-11-20 (Europe/Paris).
- Agent/model: Codex desktop.
- Objective: Review and close S004, then stop without starting S005.
- Context consulted: Project conventions, S004 briefs, development and installed-service reviews, risk register, code and native evidence.
- Tasks worked on: S004.T001–T004 closeout.
- Decisions: Accept the documented Windows/WSL2 workstation scope; defer independent-host and Linux USB qualification. Preserve the previously uncommitted S002/S003 snapshot with the complete protocol foundation, then record telemetry/output acceptance gates and qualification/closeout in task-labelled commits.
- Commands and validations: Full suite 571 passed. Final Owner Rights hardening: 33 affected tests passed; the old ACL snapshot fails the new Owner Rights assertion. Python compilation, JavaScript syntax, credential scan and artifact checks pass. Native installed ACL verification confirms owner restrictions and restored dashboards/WSL readings.
- Problems: Final review identified implicit shared-account owner permission editing. Added inherited Owner Rights restrictions and explicit dedicated-SID control of service data. A corrected icacls advanced-rights argument was verified before completing the native update. All native checks then passed.
- Commit/push: Four task-labelled commits on codex/s004-closeout. After the initial approval-review rejection, the user explicitly authorized the configured GitLab destination. Closeout includes push and remote-head confirmation; runtime credentials, logs and private evidence remain excluded.
- Next action: Stop after confirming the GitLab push. Running service, WSL agent and dashboards remain active; S005 is not started.
