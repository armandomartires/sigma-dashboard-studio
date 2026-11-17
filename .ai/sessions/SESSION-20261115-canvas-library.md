# Saved canvases and templates

Completed S001.T023. Designer now has Save/Save As, Load with a rendered preview, and a read-only bundled template browser. User files are validated versioned .canvas.json documents in the selected library/canvases directory; writes are atomic. Essentials, System overview and Load history are checked-in files opened as editable copies. Original templates are protected by type and resolved path checks. Unsaved changes prompt Save/Discard/Cancel; failed/canceled saving prevents replacement. Loading does not change the target or device streams. Session restore retains the named file and newer unsaved edits. Live readings/history do not dirty a canvas.

Verification: 125 full-suite tests passed in 150.58s; focused 24 passed in 35.19s; compileall passed. Preview-before-load regression failed as expected with selection/preview disabled in memory. Actual template raster previews visually checked at 480x320. Tests used temporary libraries and fake hardware, leaving current UI/settings/device streams intact. Reference: docs/canvases.md.

No commit/push: checkout has no initial commit/remote; prior untracked work and credentials untouched. Next: reload interface when the older window's current design is safe. User canvases are separate from bundled templates and from automatic session snapshots.
