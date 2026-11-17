# Development template authoring and toolbar clarity

Completed S001.T028. Temporary Save as Template · Dev prompts for a name and publishes a new bundled canvas file atomically and exclusively. A UUID filename and non-replacing hard link protect all originals, including forced collisions. It retains the open canvas content/name/saved identity/dirty state. Template chooser discovers the file on next open. Tests use temporary template folders, leaving actual bundled files unchanged.

Reorganized header into canvas identity plus segmented Edit/Preview controls, file actions (Save, Save As, Open Canvas, Choose Template, separated Dev export), and a divider before device/connection/Push/Stop/live status. Moved zoom/grid/snap into the Canvas pane. Reference docs and AGENTS updated.

Verification: existing Designer/workspace/browser tests 11 passed; new UI export/structure check passed after correcting a test-only ancestor assertion. Expected overwrite mutation failed the collision check. Final full suite 152 passed in 194.19s; compileall passed. No current design/UI/device outputs changed by testing. Reload the interface for the new controls. No commit/push: no initial commit/remote and pre-existing untracked work/credentials remain intact.
