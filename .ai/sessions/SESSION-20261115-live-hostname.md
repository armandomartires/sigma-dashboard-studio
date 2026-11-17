# Live hostname

Completed S001.T025. WS-ARMANDO-01 was fixed example text in the Basic catalog/default layouts, without any live host sensor. Added OS socket.gethostname text reading and System Monitor field with the existing HOST NAME binding. The Basic alias and old canvases remain compatible. Default artwork and bundled templates now use an unavailable placeholder until a reading arrives.

Verified actual Windows and engine values both sigwstwin1, status READING, using a zero-target fake-USB engine. Focused sampler/plugin/live tests 11 passed; full suite 134 passed in 153.75s. New regression fails when the host row is temporarily omitted in memory. No OS hostname change, elevation or physical display test writes. Backend source reload should supply the live reading to the current UI through discovered fields; user need not recreate a widget.

Reference: docs/system-monitor.md. No commit/push: repository has no initial commit or remote and prior untracked work/credentials remain untouched.
