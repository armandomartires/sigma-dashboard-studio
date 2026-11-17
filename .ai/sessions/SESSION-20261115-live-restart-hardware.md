# Left-panel live restart trial

Task: `../tasks/S001.T019_LiveRestartHardware.md`.

Pushed eight-widget current design to port 8.1 through the running Studio. First frame accepted; following writes failed with pipe errors. Backend reload replayed the design and accepted a later frame, but sustained output failed again. Added persistent panel sessions and tested them; full suite 84 passed. Diagnostic run showed USB command write timeouts. Asked user to reconnect only left USB and clicked Stop Updates while waiting. UI PID 64028/window 3479460 and current design are preserved.

Next: user USB reconnect, then repeat Push, observe multiple frames, restart engine through UI, verify frames resume. Hardware test is not passed yet. No commit or remote exists.

Completed after user reconnected left USB. Fixed two restart problems: graceful child shutdown now drains frame workers and releases sessions, and AX206 reopen preserves an existing active USB configuration rather than resetting endpoints. Required one Studio reload to load the parent supervisor change; restored the unchanged eight-widget default layout, w1 selection, left target and 125% zoom. Final test retained Studio PID 60176/window 466946 while engine 36956 was replaced by 51100 at 13:45:33. Accepted-frame clock continued at 13:45:35 and 13:46:00 without another Push or new USB errors. Left output remains live. Full suite: 87 passed in 65.02s; focused suite: 14 passed. Reverted-drain behavior fails the new shutdown regression. No commit/remote exists.
