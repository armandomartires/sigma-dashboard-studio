# Sparkline widget rows

Follow-up to S001.T027: removed the special Quick Sparklines block. CPU/GPU/RAM/VRAM sparkline presentations now use standard glyph/label/kind/plus rows directly after their numeric counterparts. Row variants resolve to the original sensor ID/source and reuse live history, without adding duplicate sampling. Search and plugin/picker visibility remain supported. Performance graphs template remains available.

Verification: focused 7 passed in 14.00s; missing-row mutation fails as expected; full suite 153 passed in 163.60s. Updated docs/system-monitor.md, AGENTS and current state. No current UI/design or USB output manipulated. Reload interface to load new list. No commit/push: no initial commit/remote and prior untracked work/credentials left untouched.
