# Canvas center guides

Completed S001.T029. Added default-on Center Guides beside Canvas alignment controls. Dashed cyan horizontal/vertical overlays stay at the displayed canvas midpoint at all zooms/orientations, independent of Grid. They never enter the raster/Preview/device frame. Optional guides boolean persists in canvases/templates and session references; old files default true.

Verification: focused 18 passed in 49.92s; full suite 153 passed in 170.27s. Regression verifies actual line coordinates and unchanged raster bytes and fails when guides are deleted in memory. No current window/design or hardware output changed. UI reload loads the new toggle. No commit/push: no initial commit/remote; prior untracked work/credentials remain untouched. Reference: docs/workspace.md.
