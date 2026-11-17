# 0002: Separate the restartable engine from Studio

Date: 2026-11-15
Status: accepted

The user requires backend iteration without closing the editor or losing unsaved designs. Reloading imported modules inside Tk risks mixing old and new classes, callbacks and USB ownership. Run a supervised Python child instead, using private JSON pipes. Keep desired layouts in the UI and replay them into each fresh engine generation. Backend file edits are debounced; manual restart and crash recovery share the same replay path.

No new external service or networking dependency is required. In-flight USB work is drained before replacement; the new generation reopens each panel. UI code and its already-loaded drawing helpers still need a UI reload. Design retention is in memory, so closing Studio is outside that guarantee. Details: `docs/engine.md`.
