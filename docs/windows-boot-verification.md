# Candidate pre-sign-in Windows boot verification

This workstation rehearsal retains the installed S005 runtime and original
private data. It prepares a separate candidate and private copied data, plus a
**disabled** SYSTEM startup task. Preparation is not boot qualification and does
not initiate shutdown. Keep the original Manual startup policy until explicitly
arming a scheduled power cycle.

From an elevated administrator shell, using a separate clean candidate Python:

```text
CANDIDATE\runtime\python.exe -I -B tools\qualify_windows_boot.py prepare --package CANDIDATE
```

The helper captures an offline backup, restores a private copy with dedicated
service SID access, resumes the original service and verifies both AX206s. It
copies the startup/recovery helpers below administrator-owned Program Files.
The recovery record/task XML live below the protected ProgramData
`SigmaRecon/AX206 Boot Verification/IDENTIFIER` directory. Task Scheduler runs
the copied code as SYSTEM at boot, rather than using user-writable workspace
code. Registration is disabled in the XML and confirmed through Task Scheduler.

If preparation is interrupted after its offline snapshot, restore the original
service first, compare registration/data, and use `resume-prepare --package
CANDIDATE --output PRIVATE_DIRECTORY`. It verifies the retained clean runtime
and snapshot, creates a fresh private copy, and finishes preparation without
another Stop. Do not overwrite a partial copy or treat it as a boot result.

## Power-cycle procedure

Save all work and schedule a full shutdown/power-on before proceeding. Arming
changes the next service command to the copied candidate and temporarily sets
Automatic startup, while the current original process continues running:

```text
CANDIDATE\runtime\python.exe -I -B tools\qualify_windows_boot.py arm --output PRIVATE_DIRECTORY
shutdown.exe /s /t 0
```

Turn the workstation back on and leave it at the sign-in screen for two to
three minutes. The task requires lower kernel uptime than at arming and checks
Windows session usernames through WTS before and after fresh frame writes.
A user signing in early rejects pre-sign-in qualification. The candidate must
run as LocalService with its service SID and acknowledge two fresh writes on
each calibrated AX206. This records the kernel restart and operator-scheduled
full power-cycle procedure; a mere engine/service restart cannot pass it.

Whether candidate verification passes or fails, the helper restores the original
command, exact Manual/delayed-start policy and original private data paths, then
restarts and audits the original service and both outputs. After restoration it
removes its startup task. A restoration failure retains private recovery data;
use the explicit recovery action from an elevated shell:

```text
CANDIDATE\runtime\python.exe -I -B tools\qualify_windows_boot.py restore --output PRIVATE_DIRECTORY
```

Reports are retained privately in that directory. Only the allowlisted sibling
summary is suitable for sharing; never publish snapshots, copied configuration,
browser access or pairing credentials. The live WSL telemetry agent is a per-user
process: a host power cycle stops it. Its existing state and restart metadata
are retained. After sign-in, resume that same agent and verify fresh remote
readings; do not re-pair or broaden TLS/firewall trust to hide a reconnect error.

## Current state

On 2026-11-21, the task was registered and verified disabled. The first preparation
helper exited after its offline snapshot; explicit recovery restored exact
registration/private data and both panels. Resuming from that verified snapshot
succeeded without another service Stop. The workstation remains on the original
runtime, Running/Manual. No shutdown, arming or candidate boot has occurred.
macOS remains on hold; physical Linux boot/USB requires a separate host and panel.

Windows APIs follow Microsoft's [startup task reference](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/schtasks-create)
and [WTS session information reference](https://learn.microsoft.com/en-us/windows/win32/api/wtsapi32/nf-wtsapi32-wtsquerysessioninformationw).
