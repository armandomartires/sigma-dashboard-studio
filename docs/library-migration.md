# Legacy library migration rehearsal

Run the export against a copy of the installation and its selected library.
The installation directory supplies `displays.json` and `settings.json`. The
library directory supplies `layouts/last-session.json`, named canvases and
saved compound widgets. Choose a new output file in an existing directory.

```powershell
python -m ax206_dashboard migrate-library --installation .\rehearsal\install --library .\rehearsal\library --output .\rehearsal\agent-library.json
```

The first export creates `agent-identity.json` in the selected installation
directory with a random UUID. Later exports from that installation, including
exports from a different library, reuse the UUID. Retain this file when moving
the same installation. A separate installation should create its own identity.

The command publishes a complete new snapshot and fails if the destination
already exists. Roll back by reopening the version 1 installation and library
in Studio. The export leaves their files in place and byte-for-byte intact.
The current Studio launch and restore paths continue to use version 1. The
snapshot covers layout and output identities. To migrate plugin configuration,
widget defaults and supported runtime settings into a runnable copy, use the
[Browser Studio cutover rehearsal](browser-cutover.md).

## Snapshot and references

The snapshot has format `ax206-agent-library` and version 2. It contains the
local agent ID, display catalog, optional session, named canvases, saved
compound widgets and named Mosaic arrangements. The session keeps its draft,
per-display pushed layouts, and Mosaic pushed layout and exclusions as
independent records. Canvas and saved widget maps use their original filenames.

Version 1 source references contain `agent_id`, `plugin_id` and `source_id`.
The source ID is the exact saved binding string. Each compound leaf and
secondary graph series is converted independently. A legacy binding without
a plugin keeps its source and has a null plugin ID so a future resolver can
apply legacy lookup rules without guessing the provider during migration.

Version 1 display references contain `agent_id`, `driver` and `device_key`.
AX206 migration preserves the catalog key as saved, including distinct
`port:2:8.1` and `port:2:8.4` on the calibrated hub. Assignments carry the
legacy name as well as the resolved reference. An empty Mosaic slot is null.
A removed display keeps its name and a null reference for explicit
reassignment. Duplicate catalog names or keys fail the export because the
old name-based assignment cannot be resolved unambiguously.

The [baseline fixtures](../tests/fixtures/legacy_studio) and
[migration checks](../tests/test_identity_compatibility.py) demonstrate
repeated import, distinct panel and source references, and reopening the
original files with the legacy reader.
