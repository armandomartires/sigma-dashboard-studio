# S006.T001 Linux systemd evidence

Date: 2026-11-20. This is an implementation/verification record, not a sprint
closeout. [The task](../tasks/S006.T001_LinuxInstallation.md) retains two
physical acceptance gates.

## Tested environment

AlmaLinux 10 under WSL2, Python 3.12.15, systemd 257. A dedicated non-login
service account (UID 997) ran the package without Tk or a desktop session.
The minimal distro required installation of systemd-udev. Final dependency
versions were Pillow 13.0.0, PyUSB 1.3.1 and libusb-package 1.0.30.1.
The package builder copies application/resources and unit/rules from an
allowlist; Linux dependencies are installed into its private venv.

## Native checks

- `systemd-analyze verify` accepted the unit. `udevadm verify` checked one
  rule with zero failures. USB access is group-scoped to 1908:0102.
- The service reached `Engine ready` with zero local/saved panels, published
  loopback Browser Studio and passed atomic data replacement.
- Root-owned service configuration was 0640; the shared root-owned output
  lock was 0660, both in the dedicated service group.
- A separate notify-supervised agent published ten fresh Linux sources.
  Restart changed its process and observation timestamp while retaining its
  installation identity. Its main exit status after Stop was zero.
- Combined startup advertised local output. A second process failed to
  acquire its lock. Stop wrote the stopped verification phase, after which
  another process acquired the same lock successfully.
- Native regression tests: **10 passed**, including sysfs numbering changes,
  unknown topology, faulty/missing channels, valid zero-RPM data, bounded
  telemetry, role isolation and flock release after failure.
- Enable created the multi-user startup symlink. Uninstall removed the unit
  and USB rule, disabled startup, and retained identical state/library/config
  hashes. A second fresh installation of the final bundle started normally
  and was disabled by default.

## Linux engine to physical Windows output

The isolated Linux engine hosted an explicit temporary TLS listener on its
WSL address. Browser operator authority remained on Linux loopback. A new
Windows agent enrolled with a one-use invitation; the existing installed
Windows service paused only for the physical rehearsal.

| Phase | Left 8.1 fresh writes | Right 8.4 fresh writes |
|---|---:|---:|
| Original Windows service before rehearsal | 2 | 2 |
| Linux engine through Windows agent | 3 | 2 |
| Linux engine after systemd restart | 2 | 2 |
| Original Windows service after restoration | 2 | 2 |

Stop cleared both remote assignments. The successful rehearsal revoked its
temporary agent, closed the worker and restored the Linux listener/config and
original Windows service. Earlier helper attempts exposed missing schema
versioning and selection of retained offline test identities; the helper now
selects the current attached agent and cleans up on failure. Private reports
and credentials remain under gitignored `.ai/tmp/`, never in this record.

## Regression suite

All **584 applicable Windows tests passed**, with **two Linux-only skips**,
across isolated processes. The eight engine subprocess tests were run alone
after the mixed Tk group reproduced its existing finalizer/restart timeout;
the remaining 77 tests in that group then passed separately. Other groups
passed 74, 143, 93, 93 and 96 tests. Tk finalizer warnings remain recorded in
the [ad-hoc list](../35.AD_HOC_TASKS.md).

The first monolithic run passed 583 tests but hit the known Windows startup
command-length limit. The 17-test startup/runtime group passed using
`C:/Python314/python.exe` with the venv's site-packages on PYTHONPATH; the
isolated suite used that executable too. All tests used private basetemp
directories under `.ai/tmp/` and disabled the shared pytest cache.

Fails when reverted: replacing only dashboard_art.py with its pre-task version
made `test_raster_import_and_draw_without_tk` fail. Restoring the change made
it pass. The regression blocks all tkinter imports while rendering ordinary,
styled and nested compound artwork.

## Remaining gates and final workstation state

WSL exposes no USB bus here; usbipd is absent. No panel was rebound from its
working Windows driver. Direct Linux AX206 transfer, detach/replug and USB
session recovery are unqualified. Enablement proves boot registration, not
independent physical Linux cold boot or host power-on.

The fresh Linux test installation remains installed at the documented paths,
**stopped and disabled**. The previous test runtime/data are retained with an
`-s006-evidence` suffix. The original S005 Windows service is running on both
panels; its saved assignments and Manual startup policy were retained.
