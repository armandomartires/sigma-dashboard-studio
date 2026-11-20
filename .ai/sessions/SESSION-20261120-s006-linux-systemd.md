# SESSION-20261120 — Linux systemd packaging

- Objective: Start S006.T001 and autonomously implement/verify Linux packaging.
- Context: Project conventions, distributed Studio plan, S005 installed service
  baseline and paired-agent contracts.
- Work: Three Linux roles, scoped permissions, private explicit paths, shared
  output lock, signal handling, headless rendering and sysfs inventory.
- Decisions: [ADR-0009](../decisions/ADR-0009-linux-service-ownership.md).
- Verification: [Evidence record](../reviews/S006-linux-systemd.md): native
  lifecycle/retained-data reinstall, both physical Windows panels from the
  Linux engine, 584 Windows passes/two skips, ten Linux passes and a mutation
  regression. Windows service restored; test Linux service stopped/disabled.
- Deviations: Artifact generator absent; brief authored directly. Physical
  Linux cold boot and direct USB remain unqualified; no USB bus/passthrough
  exists in this WSL setup. Task stays in progress.
- Handover: Qualify a physical Linux host against the remaining task criteria.
  Package/dependency release hardening remains S006.T003, not this task.
- Publication: The user explicitly approved pushing this branch to the
  configured GitLab repository; see the task's Status notes.
