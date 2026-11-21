# S006 clean-installer continuation

The user requested autonomous completion where possible. Clean Windows Sandbox
install/restart/retained-data reinstall and a fresh signed AlmaLinux 10.3 nspawn
installer/lifecycle passed. Linux verification exposed Windows-imported 0777
application modes; the installer now protects runtime ownership/modes without
following interpreter symlinks. The retained stopped WSL runtime was hardened
with identical code/data bytes and unchanged inactive/disabled unit state.

Implementation is a separate clean candidate commit; evidence and the HTTP 201
probe correction are a second review unit. The normalization regression fails
when reverted and passes restored. Real Browser Studio session creation and
invalid-code refusal are covered. See [review](../reviews/S006-clean-install-verification.md)
and its allowlisted JSON for final regression counts and native results.

Production Windows registration/private data match both earlier offline backups;
both AX206s acknowledge fresh frames and one paired agent remains connected.
All task guests are shut down. No workstation or WSL distro reboot occurred.
No native Mac or independent Linux USB host is available. S006 remains in progress
for physical/native gates, automatic installer upgrades and signing/distribution.
Integration is codex/s005-browser-authoring; main remains the old S001 baseline.
Changes are on codex/s006-clean-install-verification, awaiting review and merge.
