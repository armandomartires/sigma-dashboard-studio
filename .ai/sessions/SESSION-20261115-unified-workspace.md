# Unified Designer workspace

Completed S001.T022. Designer now contains Edit and Preview bodies below a shared toolbar; removed Preview from the sidebar. One target variable and zoom apply in both modes. Push, Stop Updates and live status remain available. Preview hides editing controls and blocks deletion shortcuts. Session snapshots include mode; legacy Preview pages/navigation migrate into the workspace.

Verification: 33 focused tests passed; 3 new workspace tests passed; full suite 114 passed in 152.96s; compileall passed. The workspace-retention test fails as expected when switching is disabled in memory. No device writes or user settings changed for testing. Current UI was not restarted; new workspace loads on the next interface launch. Reference: docs/workspace.md.

No commit/push: no initial commit or remote and prior untracked work including credentials remains untouched. Next: reload UI when the current design in the older running window is safe.
