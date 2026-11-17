# Performance sparklines

Completed S001.T027. System Monitor in Designer now offers CPU GRAPH, GPU GRAPH, RAM GRAPH and VRAM GRAPH quick sparkline actions, using CPU/GPU load percent and RAM/VRAM used GiB. New graph widgets reuse existing source bindings and cached real history; disabled/hidden picker fields are respected and GRAPH/SPARKLINE search finds shortcuts. Existing widgets keep their chosen style. Added an immutable Performance graphs template with a four-panel layout using those same metrics.

Verification: 2 new focused tests passed in 2.45s; 13 existing UI/library/source tests passed in 12.00s; full suite 150 passed in 136.81s. Regression fails as expected when style override is ignored (GAUGE instead of SPARKLINE). Two-tick live-output test verified all four actual histories/values without hardware. No current canvas or USB output modified. Missing samples use existing waiting/unavailable states.

Reference: docs/system-monitor.md and docs/canvases.md. UI reload shows the new buttons; Templates > Performance graphs loads all four charts. No commit/push: no initial commit/remote and pre-existing untracked work/credentials remain untouched.
