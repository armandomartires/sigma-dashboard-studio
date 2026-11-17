# Compound widgets

A compound is one movable/resizable widget containing independently bound
elements or other compounds. Ordinary elements use the existing READOUT, TEXT, GAUGE, METER,
SPARKLINE or CLOCK presentations, including its own label, unit, accent,
alignment, padding, text sizes and autofit choices.

## Create and edit

- Select widgets in Designer (Shift-click or marquee), then choose
  **MAKE COMPOUND** beside the arrangement/group controls. Their relative
  geometry, bindings and appearance are retained; Undo restores the originals.
  This differs from a flat arrangement group: the compound has its own frame,
  internal design area and reusable definition.
- **NEW COMPOUND** in the catalog opens an empty 320 × 160 design area. Cancelling
  this dialog leaves the canvas unchanged. Its initial physical frame can use
  saved COMPOUND size/style defaults.
- Select a compound and open **Inspector > Data > Edit Contents**. The element
  list selects the part being edited. The source chooser identifies the plugin
  and field. Add Source Element adds it, and Bind Selected to Source retargets
  an existing element without replacing its presentation.
- Add Static Text creates a literal caption. Use Selected as Static Text captures
  a bound element's displayed text/unit as editable text and removes its binding.
- New elements use the selected library's per-type size/style defaults, limited
  to the design area. They are placed in available space where possible; if the
  area is full, the editor explains that position/size must be adjusted.
- Edit X/Y/Width/Height in design pixels to arrange elements. Bounds must stay
  inside the design area. Move Up/Down controls drawing order (later elements
  paint over earlier ones). Remove Selected affects only the draft.
- The right pane reuses the normal per-element Style controls. Static text is
  editable; bound values are read-only and continue updating in the preview.
  Each named text part can override Align and V Align or inherit the child's
  overall setting. For example, a paired graph can place IN left and OUT right,
  while a readout can keep its label left and value/unit group right. These
  choices are retained in saved widget definitions; see [Widget styling](widget-styling.md).
- **Apply** records the complete contents edit as one main-canvas undo step.
  **Cancel** discards the draft. Sensor ticks update readings/preview without
  resetting unfinished entries. The desktop preview uses Studio's separate,
  coalesced raster worker; tests can use the synchronous renderer fallback.

The compound frame moves as a unit on the main canvas. Resizing it scales its
internal design area and children, including child fonts expressed in design
pixels. Editing a child's box in Edit Contents still honors its own fixed-size
or autofit settings. Parent padding and an optional title reserve space before
the composition is placed. Each child's drawing is clipped to its bounds and
the parent interior, so an overflowing element cannot paint over its neighbours.

## Arrange directly in the preview

Edit Contents shows a fitted view of the **internal design area**, independent
of the compound's physical size, parent padding and title. Those frame settings
still apply on the main canvas and device. **FIT** shows the complete design area
and follows the window size. Numeric geometry always uses design pixels.

- **ZOOM** offers FIT and 10%, 25%, 50%, 100%, 200%, 400% and 800%. At 100%, one
  design pixel occupies one preview pixel; at 800%, it occupies eight. The −/+
  buttons step through percentages and center the selected element(s). With no
  selection they preserve the current view center. Ctrl+mouse-wheel zooms around
  the pointer. Preview-focused +/− keys also zoom; Ctrl+0 returns to FIT.
- Scrollbars navigate the enlarged design area. Mouse-wheel scrolls vertically;
  Shift+wheel scrolls horizontally. Middle-button dragging pans the preview.
  The edges retain room for resize handles. Raster work is limited to the visible
  viewport even for a large design at high zoom.
- **GRID** shows/hides a design-pixel grid. The adjacent PX selector chooses
  1, 2, 4, 8, 16 or 32 pixels and also sets the Snap spacing. Grid and Snap remain
  independent. Dense grids thin automatically
  on screen to stay readable; snapping continues to use the chosen spacing.
  These view controls do not alter geometry, create draft undo steps, save in
  widget definitions or render on a device. Changing zoom, pan or spacing cancels
  an unfinished edit gesture.

The editor remembers the last zoom, Grid visibility, Snap state and grid/snap
spacing in Studio's `settings.json`, shared across compounds and libraries.
Changes save immediately, including when the draft is later cancelled, and
survive reopening Studio. Until first changed, defaults are FIT, Grid/Snap OFF
and 8 PX spacing. Each compound also remembers its own pan position, including
after Cancel and Studio restart. A restored percentage zoom returns to that
viewed area; a compound with no saved pan opens around the selected element.
Apply/Cancel still controls only design edits.
Settings import/export includes these preferences; unrelated section resets
preserve them. Invalid saved view values fall back individually to defaults.
A save error appears in the dialog; preferences remain available for the current
launch and the next view-control action retries saving.

Pan centers are stored relative to the internal design area, so resizing a design
keeps the same relative area in view. The actual viewport clamps the restored
center to valid bounds; FIT always shows the whole design. Zoom/Grid/Snap remain
shared preferences, so a different zoom or window size may show more or less of
the saved area. Scrolling and middle-drag updates coalesce for 350 ms, with an
immediate flush at the end of a middle-drag and when closing the editor. The last
350 ms can be lost if Studio or the OS stops abruptly. Save errors appear in the
dialog/log and keep the pan available for the current launch.

The settings cache retains the 512 most recently used compound pan records.
New compounds have an editor identity that survives canvas/session saves,
Save As, undo/redo and reopening. Inserting a saved widget or loading a template
as an editable copy creates independent identities. Existing files without this
metadata use a library/canvas/ancestor-path/widget-ID key and are not modified merely by
opening the editor; renaming/moving such an old canvas file changes that fallback
key. Pan data stays in Studio settings and is included in settings import/export.

- Click an element to select it; overlapping elements select the topmost one.
  The element list can select obscured items. Shift-click toggles selection;
  dragging empty space selects fully enclosed elements. Ctrl+A selects all.
  Selection stays synchronized between the list and preview.
- Drag inside a selected element to move it. A multiple selection moves together
  and retains its spacing. Eight corner/edge handles resize a single selected
  element while keeping the opposite edges fixed. Movement/resizing stays inside
  the design area, with a minimum size of one design pixel.
- **SNAP [N] PX** toggles snapping for pointer moves and resizes using the selected
  grid spacing. Arrows move one design pixel; Shift+arrows move ten.
  Nudges and alignment use exact pixels independently of Snap.
- The six alignment icons align left/center/right or top/middle/bottom.
  **ALIGN TO area** uses the design area's edges and midpoint; **selection** uses
  the selected elements' combined bounds. The two distribution icons produce
  equal horizontal/vertical gaps for three or more elements, retaining the two
  outside elements. If heavily overlapping boxes cannot be distributed within
  the area, their positions stay unchanged and the editor explains why.
  Alignment changes element boxes, while the Style controls
  align text inside those boxes.
- **Undo/Redo**, Ctrl+Z, Ctrl+Y and Ctrl+Shift+Z operate on the last 100 draft edits,
  including styles, sources, adding/removing and ordering. Each completed drag or
  resize is one step. Escape cancels the active gesture. Resizing the editor
  window also cancels an unfinished gesture before refitting the view.
- Delete/Backspace removes selected elements when the preview has focus. Arrow,
  selection and deletion shortcuts preserve normal editing in text entries.
  Inspector/source/order actions apply to the primary selected element;
  Remove Selected applies to all selected elements.

Live readings keep updating during edits without creating undo steps or resetting
unfinished entries. Undo restores layout while retaining current bound readings.
Preview images replace the artwork while preserving selection/handles; callbacks
for old geometry or a closed editor are ignored. Editor overlays never save or
render on a device. Apply remains one main-canvas undo step; Cancel discards all
draft changes, including changes that were undone/redone locally.

Compounds can contain ordinary elements and other compounds. **NEW COMPOUND**
opens an empty child draft; **MAKE COMPOUND** wraps the selected direct elements,
including existing compounds, keeping their appearance and bindings. **ADD SAVED…**
inserts an independent copy from the current widget library. Select a compound
and choose **EDIT CONTENTS**, or double-click its frame in the preview, to edit
its children. The header shows the full label path and current level.

Each nested editor works in its own local coordinates with the same drag,
resize, alignment, styles and navigation tools. Apply updates the parent draft
as one local undo step and returns to it; Cancel discards that child's edits.
Only the outer Apply changes the canvas, as one main undo step. Cancelling the
outer editor also discards changes already applied to its drafts. Source/kind
conversion controls are disabled on containers; edit their bound leaves instead.
Zoom/grid/snap remain shared, and each container remembers its own pan position.

Version 1 permits four compound levels (the outer compound counts as level one),
32 direct children per compound, 256 top-level widgets and 1024 total nodes
including all containers and leaves. A level-four compound can contain ordinary
elements. Invalid structure/depth/count changes are rejected without changing
the draft. Children remain independent copies, with no live links to saved definitions.

## Bindings and live output

Elements bind independently by plugin and source identity. Two elements can use
the same source, different sources in one plugin, or different plugins. Qualified
snapshots prevent equal source strings in different plugins from crossing.
Legacy System Info HOST NAME continues to use the System Monitor hostname feed.

Studio and the engine refresh compound leaves through the existing one-second
feeds. Graph histories/capacity scales, paired network traffic, IPv6-aware
interface metadata and matched weather location/status remain available.
Missing/disabled/unavailable bindings show `—` and clear their histories while
other elements keep updating. Static text remains literal. On startup, saved
weather temperatures are cleared until a matching current weather state exists.
Underlying providers retain their normal freshness/refresh policies.

This adds composition, not new data-source readers. System Monitor, System Info
hostname and Weather API use their existing providers. Catalog-only plugins
remain unavailable until a provider supplies readings. Data sources > Used By
lists nested bindings as `Outer label / Inner label / Element label`.

Designer, Preview and physical output share the same raster and compound layout.
Push snapshots the entire tree; later content/style edits take effect on an
active display on the next Push. Engine restart replays the full nested design.

## Save reusable widgets

Inspector > Data > **Save Widget** stores a named definition under the selected
library's `widgets` folder. **SAVED WIDGETS** in the catalog adds an independent
copy. Saved definitions retain element bindings, geometry and styles; changing
one instance or replacing a definition does not modify existing instances.

An existing name prompts before replacement, with No selected by default.
Writes are atomic and invalid files are skipped with an error count in the
chooser. Switching libraries changes the available saved widgets immediately;
files are not moved. Canvases, templates and restored sessions also retain
compound contents. Transient histories, graph context and weather metadata are
excluded from saves and edit-history signatures at every level. Saved values
support previews, while real feeds replace/clear them when the design is live.
Nested bound readings do not create undo steps, dirty the canvas or schedule
session autosaves; static text and layout/style edits still do.

## Model

`kind: "COMPOUND"` adds a validated `compound` object to an ordinary frame:

```json
{
  "id": "w9", "kind": "COMPOUND", "label": "CPU + Weather",
  "x": 8, "y": 8, "w": 320, "h": 160,
  "style": {
    "version": 1,
    "padding": {"top": 0, "right": 0, "bottom": 0, "left": 0},
    "elements": {"label": {"visible": false}}
  },
  "compound": {
    "version": 1, "size": [320, 160],
    "children": [
      {"id": "cpu", "kind": "READOUT", "plugin": "system-monitor", "source": "CPU LOAD %",
       "label": "CPU", "value": "—", "unit": "%", "x": 0, "y": 0, "w": 152, "h": 72},
      {"id": "weather", "kind": "READOUT", "plugin": "weather", "source": "OUTDOOR °C",
       "label": "OUTSIDE", "value": "—", "unit": "°C", "x": 160, "y": 0, "w": 160, "h": 88}
    ]
  }
}
```

The parent has no plugin/source binding. IDs are unique within each contents
list; child coordinates are local to `size`, whose dimensions are integers
1–4096. The same structure recurs for compound children. Unsupported versions,
excess depth/count, duplicate sibling IDs and out-of-bounds geometry are rejected.
Repeated IDs in different sibling lists are valid; cyclic structures are rejected.
Saved `.widget.json` definitions use format
`ax206-widget`, version 1, with `name` and one `widget` record. This is additive
to the existing version-1 canvas/session formats; ordinary layouts keep their
existing behavior. See ADR-0004 and [ADR-0005](../.ai/decisions/0005-bounded-nested-compounds.md) for the design rationale.
Earlier Studio versions reject nested compounds; flat files remain compatible.

Compound parents may also carry an optional `editor_id`: 32 lowercase hexadecimal
characters identifying the instance for editor preferences. New instances and
copied descendants generate this identity; old records can omit it. It is preserved by layout persistence and
undo snapshots but excluded from layout/dirty/autosave signatures. It has no
effect on rendering, bindings or the compound's version-1 contents record.
