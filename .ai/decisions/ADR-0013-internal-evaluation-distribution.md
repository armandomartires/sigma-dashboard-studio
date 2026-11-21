# ADR-0013: Keep unsigned candidates in internal evaluation

2026-11-21 — interim decision within the existing local candidate workflow.

No signing identity, public release destination or release feed is configured.
The user requested the remaining non-macOS work; macOS is explicitly on hold.
Retain Windows/Linux evaluation archives locally, with exact source identifiers,
complete package inventories and SHA-256 archive checksums. Verify every archived
member against its package inventory. Publish code/evidence for review, rather
than promoting an unqualified production release or configuring an updater feed.

This keeps the existing internal evaluation mode while the optional question
about public signing requirements is pending. It does not represent approval
for public unsigned distribution. Public promotion requires a selected signing
identity/channel and completion of the native hardware matrix. Checksums detect
corruption; they do not authenticate a publisher. No secrets, service data or
private transaction/recovery directories enter an archive.
