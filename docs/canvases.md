# Canvases and templates

Designer has Save, Save As, Load and Templates in its shared toolbar, available in both Edit and Preview modes.

- Save asks for a name the first time, then updates that saved file. Save As creates another file.
- Load lists saved canvases in the configured library's `canvases` directory. Selecting a row renders a 480 × 320 preview using saved values; it does not alter the current design. Load Canvas explicitly opens the selection.
- Templates uses the same preview browser for the bundled Essentials, System overview, Load history and Performance graphs starting designs. These are versioned files under `ax206_dashboard/templates`. Use Template opens an editable copy; normal Save asks for a user canvas name and cannot overwrite a template. Save as Template · Dev can explicitly replace a same-name template after confirmation.

Replacing an edited canvas offers Save, Discard or Cancel. Canceling the save also cancels replacement. A failed save leaves the editor intact. An asterisk beside the canvas name marks changes; sensor readings and history alone do not count as edits. Loading keeps the selected display and existing streams; press Push to apply the new design to hardware. Live readings resume through the normal sensor feed. Charts wait for real samples rather than fabricating a history.

Canvas files use the `.canvas.json` extension and format `ax206-canvas`, version 1. They contain a display size (currently 480 × 320), name, widget geometry/style/source bindings, selected widget, zoom, grid, snap and center-guide visibility. Saved values support preview rendering; history and unknown widget fields are omitted. Device identity, orientation/backlight, active streams and credentials are not part of a canvas. These stay in the existing per-display settings/session system.

An optional widget `group` identifier preserves flat grouping across saved canvases and sessions. Older files without groups remain compatible. The group is editor arrangement metadata and does not affect rendered pixels.

An optional versioned widget `style` preserves interior padding and named text
elements' font/visibility overrides. Old files keep their original appearance.
Creation defaults are stored separately in the selected library and never
change existing widgets on load. See [Widget styling](widget-styling.md).

COMPOUND widgets retain a versioned local design area and ordinary child
elements, with independent plugin/source bindings and styles. Canvases, templates
and sessions preserve that tree while stripping live metadata recursively.
Reusable definitions live separately in the selected library's `widgets` folder.
See [Compound widgets](compound-widgets.md).

Writes use a temporary file and atomic replacement. Unique filenames allow Save As without silently overwriting another canvas. The browser skips invalid files and reports their count. Unsupported versions/sizes and invalid widgets are rejected. Files copied into the library's `canvases` folder appear the next time Load opens. Choosing a different library in General switches this browser's location too; old files remain where they were.

Session restore additionally retains the current canvas name and library-relative saved filename. It preserves newer unsaved edits while recovering the saved file as their comparison baseline, so Save continues updating the same file. If that file is gone or the design is an unsaved template copy, Save asks for a name again. No template or saved canvas is modified merely by previewing or loading it.

During development, **Save as Template · Dev** asks for a template name. A new
name creates a file in `ax206_dashboard/templates`. If the name already exists,
Studio asks **Replace template?**, with **No** selected by default. Names match
without case or surrounding spaces. Confirming reuses the current template's
file and replaces it atomically; declining/cancelling changes nothing. A failed
write retains the previous file and reports an error.

Choose Template shows one current version per name. For old duplicate exports,
the most recently modified valid file is current (filename breaks exact time
ties). Older files remain untouched on disk, preserving their different layouts.
Subsequent confirmed same-name saves update the current file rather than adding
another copy. The browser marks these entries TEMPLATE; opening one still makes
an editable canvas copy.

This temporary authoring action leaves the current canvas name, saved-file
identity and dirty state unchanged; use Save separately for the editable canvas.
A read-only installed package reports an error instead of changing permissions.
