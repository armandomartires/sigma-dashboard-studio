# Disposable clean-installer verification

These tools exercise the real installers without replacing this workstation's
service or private data. They refuse existing installations and require a marked
disposable environment. Publish only the allowlisted summary JSON, never private
guest data, browser credentials or staging trees.

## Windows Sandbox

Build a clean Windows runtime package, then prepare a new rehearsal directory:

```text
python tools/prepare_clean_windows_sandbox.py --package NEW_WINDOWS_PACKAGE --output NEW_REHEARSAL
```

Open `NEW_REHEARSAL/verify.wsb` using Windows Sandbox. The configuration disables
network, clipboard, device redirection and vGPU. Only the copied input is mapped
read-only and the new output directory is writable. The guest verifies its
identity and empty service/data paths before installing. It tests Manual SCM
registration, LocalService/service SID, imported draft/identity, authenticated
loopback Browser Studio, restart, retained-data uninstall and reinstall, then
removes its registration and shuts down. Read `output/summary.json` and
`output/runner.log`; a closed guest window alone is not proof of success.

## Fresh Linux userspace

Provision a new signed-distribution systemd-nspawn root with systemd, udev,
Python/venv/pip, useradd and OpenSSL. Boot its own PID 1 with private networking
and private `/run`. Stage these files inside the guest:

- `/s006-input/bundle`: clean verified Linux source bundle.
- `/s006-input/wheels`: exact target-platform headless dependency wheels.
- `/s006-input/verify_clean_linux.py`: the repository probe.
- `/s006-input/guard.json`: purpose `ax206-s006-clean-nspawn`, a fresh nonempty
  `nonce`, exact guest `machine` hostname and different outer `host_name`.
- `/s006-evidence`: a private output directory.

Run the probe as guest root with `--input /s006-input --output
/s006-evidence/summary.json`. It verifies the fresh account/runtime/data state,
then tests the unmodified installer, protected runtime/configuration, engine
and combined readiness, restart, loopback browser, output lock, unpaired-agent
refusal/recovery and retained-data uninstall. Installation over retained data
must be refused; Linux does not currently provide an automatic reinstall path.

The nspawn guest uses a read-only `/sys`. For the isolated test, its own udev
daemon needs a guest-only drop-in clearing `ConditionPathIsReadWrite` so its
control socket can accept rule reloads. This does not expose USB or qualify
physical kernel boot, device permissions or transfers. Under WSL the probe
checks `/run/systemd/container`, since generic virtualization detection can
report the outer WSL environment instead of the nested container.

Native macOS, physical Linux cold boot/direct USB and automatic installer
upgrade/rollback remain separate qualification requirements. See
[release verification](release-verification.md).

## Recorded result, 2026-11-21

Both disposable lifecycle checks passed. Windows Sandbox build 26100/Python
3.14.3 used clean integration candidate `5a7a609`. Fresh AlmaLinux 10.3/Python
3.12.16 under WSL2 used corrected candidate `16267b1`. Its PID 1 was systemd 257;
the shared kernel was WSL2 6.18.58.1. No USB devices were exposed to either guest.
The workstation Windows registration and private data still match both earlier
offline baselines; both AX206s acknowledged fresh frames and the paired agent
remained connected. The stopped/disabled outer Linux test runtime was separately
hardened from imported 0777 modes to root-owned non-writable code; runtime/data
bytes and its inactive/disabled unit state were preserved.

See [allowlisted evidence](../.ai/reviews/S006-clean-install-verification.json)
and [qualification review](../.ai/reviews/S006-clean-install-verification.md).
The configuration follows Microsoft's [Windows Sandbox configuration reference](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-configure-using-wsb-file).
The Linux isolation/boot limits follow the [systemd-nspawn manual](https://www.freedesktop.org/software/systemd/man/latest/systemd-nspawn.html).
