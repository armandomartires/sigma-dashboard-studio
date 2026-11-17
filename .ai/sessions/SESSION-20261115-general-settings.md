# General settings runtime

Completed S001.T021 after auditing the pictured General section. Reference behavior: `docs/general-settings.md`.

- Implemented per-install HKCU login startup, a real pystray icon with Open/Restart engine/Quit, minimized launch, close-to-tray, and single-instance activation.
- Atomic editor/pushed-layout snapshots restore per saved panel. Restore-off starts fresh. Invalid sessions are backed up and leave Studio visible.
- General changes, imports and reset apply runtime transactions with preference rollback on failure. Plugin library switches immediately without moving existing files or replacing the current design.
- Updater controls are disabled/unavailable; no feed/installer exists. Added pystray dependency and installed it for this workstation's Python.
- Verification: full suite 111 passed in 85.37s; final recovery patch focused suite 13 passed in 6.44s; compileall passed. Regression test failed as expected with close-to-tray disabled in memory. Native tray appeared/stopped, temporary Run value read back then removed, duplicate native mutex requested activation. No logout or reboot performed.
- Existing older Studio left open; new lifecycle loads on next UI launch. No real settings/startup entry changed by verification. Do not close the older window assuming this newly added autosave was already running in it.
- Git has no commit/remote and all prior work is untracked, including a local credentials file. No staging, commit or push; no secret contents read.

Next: UI reload when the current older-window design is safe; release feed/installer needed for actual update delivery. Other Settings sections are outside this General-settings task.
