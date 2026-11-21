# S006 non-macOS continuation

User placed macOS on hold and requested the rest. Added administrator-run local
Windows/Linux package upgrades with private snapshots, retained runtimes,
supervisor readiness and runtime/data rollback after failure. Windows Sandbox and
fresh Linux engine transactions passed. Linux combined and paired telemetry/output
agent upgrades pass with fresh real TLS samples; a stopped/disabled operator CLI
also passed. Fixed systemd inactive-unit collection discovered by that probe.
See [review](../reviews/S006-package-transactions.md) and its JSON for native PIDs,
exact candidates, regression reruns, negative tests and artifact checksums.

macOS T002 is blocked/on user hold. Physical Linux host availability and public
signing requirements were asked asynchronously, without replies. Keep unsigned
internal evaluation and no release feed/promotion. Windows/Linux evaluation
archives are under ignored `.ai/tmp/s006-internal-candidates` with SHA256SUMS.

Prepared Windows boot check/recovery as a disabled SYSTEM task, with protected
helpers/data. Initial preparation exited after snapshot; durable recovery restored
original registration/data and both panels, and resumption succeeded without
another Stop. Current service remains original Running/Manual, private bytes
match both earlier backups, both AX206s update and one paired agent is connected.
No workstation power cycle or task arming occurred. A coordinated full shutdown,
manual power-on and waiting at sign-in are required next. The per-user WSL agent
will need resuming after host power-on using its retained existing state; restart
metadata contains no credentials. Prepared metadata is in ignored
`.ai/tmp/s006-boot-prepared.json`; ready status is `.ai/tmp/s006-boot-ready.json`.
All task guests are off. Review branch remains codex/s006-clean-install-verification;
integration is codex/s005-browser-authoring, while main is still the old baseline.
