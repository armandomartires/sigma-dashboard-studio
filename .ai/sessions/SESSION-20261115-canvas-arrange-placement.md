# Canvas arrangement placement

Moved arrangement controls from the shared top toolbar into the Canvas pane directly above the canvas, per user feedback. Split alignment and distribution/group/position actions into two compact rows and wrapped the shortcut hint to fit the narrower pane. The Edit body now owns visibility, with no repacking/reordering during mode changes. Updated docs/workspace.md and the existing Tk parent/order regression.

Verification: focused 17 passed in 36.54s; wrong-parent mutation fails as expected; full suite 148 passed in 148.04s. No current UI, design or device output modified by tests. UI reload loads the new placement. No commit/push: checkout has no initial commit or remote and pre-existing untracked work remains intact. Follow-up to S001.T026.
