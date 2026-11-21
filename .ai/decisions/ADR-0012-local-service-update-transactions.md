# ADR-0012: Explicit local package upgrade transactions

2026-11-21 — accepted for Windows/Linux candidate packaging. macOS is on hold.

Manual supervised runtime handover passed, but it does not give an operator a
single upgrade operation that recovers after rejected startup. Keep the current
SCM/systemd registration and fixed runtime/config paths. A separately launched,
elevated package CLI validates a selected clean package, stages dependencies,
stops the service, snapshots config/state/library privately, retains the old
runtime on the same filesystem, installs the candidate and verifies startup.
It restores runtime plus private snapshot after failure. Existing registration,
startup policy, user identity and output assignments remain authoritative.

Retain private transaction journals, previous/failed runtimes and failed data for
explicit recovery/audit; never publish them. Use a protected exclusive maintenance
lock. Other management operations and desktop writers must be quiesced by the
operator. A journaled pending transaction blocks a new upgrade until recovered.
Recovering after interruption is explicit; unattended power-loss recovery is not
claimed. A completed upgrade can be rolled back only with an explicit CLI flag
accepting snapshot restoration, including its older revocation state. Retain
the replaced current data as well. No network update feed or automatic download
is introduced; checksums are integrity evidence, not artifact authentication.

Linux builds its replacement venv at its final path after downloading exact
wheels beforehand, avoiding relocated entry-point scripts. Windows stages its
private runtime before stopping SCM. A failed stop is never permission to swap
an active runtime. Platform/data ownership is reapplied explicitly to restored
objects; snapshots are byte-verified before service restart. Native disposable
tests qualify these transactions separately from physical cold boot/USB gates.
