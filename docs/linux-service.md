# Linux systemd service

Python 3.11+, venv/pip, systemd, udev and OpenSSL are prerequisites. The
source bundle installs Pillow, PyUSB and libusb-package into a private venv;
it does not require Tk, a desktop login or a privileged sensor helper.
Dependency downloads require package-index access. Dependency locking and
distribution-native RPM/DEB release packages belong to S006.T003.

Build from the checkout with `python tools/build_linux_service.py OUTPUT`,
copy OUTPUT to a Linux filesystem, then run as root:

```sh
python3 /path/to/bundle/install.py install --role engine
systemctl enable --now ax206-dashboard
systemctl status ax206-dashboard
journalctl -u ax206-dashboard
```

Roles are `engine` (local telemetry, Browser Studio and optional paired
agents, no local USB), `agent` (outgoing paired telemetry; add `--agent-output`
to own local AX206s), and `combined` (engine plus local AX206 output).
Combined does not start a second outgoing agent against itself.
Installation leaves the service stopped/disabled until explicitly enabled.
The system unit is ordered after network-online; it uses bounded restart
and stop timeouts, readiness notification and SIGTERM-driven cleanup.
See [systemd service semantics](https://www.freedesktop.org/software/systemd/man/252/systemd.service.html).

Runtime is root-owned `/opt/ax206-dashboard`. Explicit configuration is
`/var/lib/ax206-dashboard/config/service.json`, root-owned and group-readable.
State/credentials, library, rotated engine logs and discovery are sibling
directories owned by the dedicated non-login `ax206-dashboard` user. No
desktop library or Windows credentials are imported automatically. Protect
backups of state as credentials. Browser Studio binds loopback only; retrieve
its access code from `state/browser-access.json` as an administrator. Read
`state/service-verification.json` for actual URL, readiness and shutdown phase.
Engine logs are `logs/ax206-engine.log`; agent connection errors go to journal.

The udev rule grants group access only to USB `1908:0102`, mode 0660. Replug
existing panels after install. No blanket USB permissions or kernel driver
installation is performed. Engine/agent USB owners share the tmpfiles-created
`/run/lock/ax206-dashboard.lock`; do not delete this file while output runs.
Manual USB commands must run with membership in the service group. Each
panel continues to use its own bus/port identity and driver session.

For `agent`, stop the unit and enroll as the service account using an explicit
one-use invitation from the engine (see [paired agents](paired-agents.md)):

```sh
runuser -u ax206-dashboard -- /opt/ax206-dashboard/venv/bin/python -I -B -m ax206_dashboard.agent_manage pair --installation /var/lib/ax206-dashboard/state --invitation /path/readable/to/invitation.json
systemctl enable --now ax206-dashboard
```

No TLS listener, certificate, invitation, LAN firewall rule or credentials are
created by installation. An engine's optional `pairing` configuration follows
the existing paired-agent contract; keep key/certificate files under its
protected config directory. Browser operator authority stays on loopback.

Native Linux telemetry includes CPU load/logical threads, memory, hostname,
uptime, aggregate traffic, physical core topology and readable hwmon
temperature/fan channels. Hardware discovery runs in the existing background
poller. Stable parent-device identities survive hwmon numbering changes;
absent channels become unavailable and zero RPM remains valid. WSL may
expose no hwmon or physical USB. Per-interface IP/traffic inventory, GPU and
mount inventory remain Windows-specific or unavailable; do not infer support.

Restart with `systemctl restart ax206-dashboard`; state and identities persist.
For upgrade/rollback, stop first, back up private data and the runtime,
replace only the application package inside the venv using a verified bundle,
then restart and check the verification report. Never overwrite data/config
with a fresh installer. Cross-version upgrade qualification is S006.T003.
Unregister with `python3 /path/to/bundle/install.py uninstall`; runtime,
account and all data are retained. It removes the unit and USB rule, reloads
systemd/udev and disables startup. Replug devices to clear old node permissions.
Revoke paired credentials at their engine before disposing of retained data.

WSL startup tests establish systemd behavior when the distro starts, not host
power-on or physical Linux USB support. Physical Linux AX206 and a separate
Linux computer must be qualified separately before claiming those capabilities.

## Runtime permissions

The installer makes the private runtime root-owned and removes group/other write
access from every imported directory and file, including bundles built on
Windows. Interpreter symlinks retain their targets; normalization does not
change the system Python. Runtime directories and executables use 0755 and
non-executable files use 0644. Mutable service data remains separate.

Explicit administrator-run package upgrade, failure rollback and recovery use
the [local update transaction](local-package-updates.md). Keep other writers
quiesced and retain the printed transaction identifier for recovery.
