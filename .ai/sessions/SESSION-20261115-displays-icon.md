# Displays navigation icon

The user found the stack glyph unclear for connected displays. Replaced only the Displays navigation mapping with a monitor-and-stand SVG using the existing 24 px grid and 1.25 px strokes. Updated the existing icon expectation and reference in AGENTS.md. Rendered the actual 24 px glyph on the rail background and visually checked it.

The existing icon test fails when the old stack mapping is restored temporarily in memory. Full suite: `python -m pytest -q` → 111 passed in 112.36s. No commit/push: this checkout has no initial commit or remote, with prior untracked work and credentials left untouched. The running interface is unchanged until its next reload.
