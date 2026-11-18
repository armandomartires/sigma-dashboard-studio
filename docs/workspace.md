# Designer workspace

Selected ordinary widgets can become one **MAKE COMPOUND** item. The catalog
also offers **NEW COMPOUND** and **SAVED WIDGETS**. Inspector > Data > Edit
Contents edits independently bound elements in a draft; Apply records one undo
step and Save Widget creates a reusable definition. See [Compound widgets](compound-widgets.md).
Edit Contents supports direct preview selection, bounded dragging, eight resize
handles, Shift/marquee multi-selection, alignment to the design area/selection,
equal-gap distribution, optional grid snapping and exact arrow nudges. Local Undo/Redo
keeps draft edits separate until Apply; Cancel discards them all.
Its view controls add FIT/10–800% zoom, scrolling/middle-drag panning and an
independent grid with 1/2/4/8/16/32 PX grid/snap spacing. All geometry remains in
design pixels; zoom/grid settings stay outside saved widgets and device output.
Zoom, Grid visibility/spacing and Snap state restore from Studio settings across
compound openings and Studio restarts, including after cancelling a draft.
Pan position restores independently for each compound; saved-widget/template
copies receive independent editor identities. Pan stays in Studio settings,
outside layout history and device artwork.

Inspector > Style supports four-sided padding, individual Auto/PX/% height text
sizes, independent per-element AUTOFIT ON/OFF and label visibility. Fixed text
is clipped instead of shrunk when autofit is off. Inspector > Layout saves size/style defaults for new
widgets of each display type. See [Widget styling](widget-styling.md).

Style > Content Alignment adds Align (left/center/right), V Align
(top/middle/bottom) and Label Position (top/bottom/left/right). Default restores
the previous type-specific placement. These settings stay inside padding,
preserve value/unit grouping and support canvas/session saves and undo/redo.
Each named text element also offers Align/V Align with Inherit. NET IN / OUT
defaults to IN at the left padded edge and OUT at the right; the IN VALUE and
OUT VALUE overrides can enforce this even when the whole widget has another
alignment. The same controls are available inside compound widgets.

The menu button at the top of the left rail expands navigation to show page names. Click it again to return to icons. The current page, canvas and device target stay in place.

Widget names wrap within the catalog, leaving the + action visible. Use + for automatic placement, or drag the widget name/icon onto the canvas to choose its position. A preview outline follows the pointer; the drop respects zoom, orientation and Snap and stays inside the canvas. Release outside the canvas or press Escape to cancel.

Undo and Redo below the canvas view toggles restore widget additions, removals, movement, resizing, arrangement, groups, source and style edits. One drag is one undo step. Ctrl+Z undoes; Ctrl+Y or Ctrl+Shift+Z redoes. Text fields retain their normal keyboard behavior. History keeps up to 100 edits for the current canvas, resets on opening another canvas/session, and leaves live readings and view preferences current. Editing after undo clears redo. These controls are hidden and inactive in Preview; running displays receive layout changes on the next Push.

Grid, Snap 8 PX and Guides are independent toggle buttons with explicit ON/OFF text. Enabled options use the cyan accent; disabled options use muted text. Guides controls the solid center lines at 50% opacity. View choices continue to save with canvases and sessions.

Open **Mosaic** from the Studio sidebar to edit an arrangement.

Designer is the single sidebar entry for working on a design. The Edit / Preview buttons above the canvas change its mode without rebuilding either view or replacing widgets. The header separates canvas identity and the Edit/Preview switch, file actions, and device controls. Save/Save As, Open Canvas and Choose Template form the canvas file row, with a temporary Save as Template · Dev authoring action. A divider separates target selection, link details, Push, Stop Updates and live status. Zoom lives inside the Canvas pane, with Grid, Snap 8 PX and Center Guides grouped as horizontal toggle buttons directly below it. Pressed buttons indicate enabled options.

- Edit shows the widget catalog, layers, inspector, grid, snap and templates.
- Preview replaces those panels with device simulation, hardware controls and telemetry. It renders the current Designer widgets at device colour depth, using the selected panel's brightness and orientation, with optional grid/banding simulation overlays. Editing shortcuts are inactive here.

Switching modes keeps widget edits, selection, zoom and the selected panel. Both display selectors reference the same target variable. Preview uses the shared zoom rather than an independent scale. Changes to brightness/orientation use the existing saved per-panel settings. Changing modes does not push, stop or restart a display; Push applies the current design and Stop Updates stops active streams as before. Fresh sensor values continue updating the preview while it is visible.

The last workspace mode is included in the atomic session snapshot. Older sessions without a mode open in Edit. A legacy saved Preview page opens the Designer workspace in Preview mode.

Tests cover navigation consolidation, retained design object/selection/zoom/target, Preview's editing guard, shared Push and status, and new/legacy session restoration. The standalone PreviewPage component remains usable by rendering tests; normal Studio embeds it inside Designer.

Save, Save As, Load and Templates manage named canvases from the shared toolbar. Load and Templates show a rendered preview before replacement and protect unsaved work with Save/Discard/Cancel. Bundled templates open as editable copies; see [Canvases and templates](canvases.md).

## Arrange widgets

The Canvas pane places its arrangement controls directly above the canvas, in two compact rows. Edit mode has alignment icons for left, horizontal center, right, top, vertical middle and bottom. **Align to canvas** is the default; **selection** uses the selected items' outer bounds. The Position menu combines the horizontal/vertical choices into nine placements, such as top right or middle center. Alignment uses exact canvas pixels rather than grid snapping. Center Guides toggles solid horizontal and vertical lines at 50% opacity through the canvas center, independently of Grid. They scale with zoom/orientation, are enabled by default, and are editor overlays excluded from Preview and device output. The choice is saved with canvases and sessions.

Shift-click on the canvas or in Layers to add/remove widgets from the selection. Drag a rectangle from empty canvas space to select fully enclosed widgets; Shift adds the rectangle's contents to the existing selection. Ctrl+A selects all while the canvas has focus. Selected widgets have outlines and a shared outer boundary; the inspector identifies the primary widget.

The distribution icons create equal horizontal or vertical gaps between at least three selected widgets/groups. The outermost items stay fixed, and unequal widths/heights are included in the calculation. Integer canvas pixels can produce one-pixel rounding differences.

Group or Ctrl+G combines selected widgets into one arrangement unit. Clicking a member selects the group; dragging, nudging, alignment and distribution preserve the members' offsets. Ungroup or Ctrl+Shift+G separates them again. Grouping existing groups combines them into one flat group. Group membership survives Save/Load, templates copied to user files, and automatic session restoration. Delete removes the selection, including complete selected groups.

Arrow keys move the selection one canvas pixel; Shift+Arrow moves ten. These exact nudges work independently of grid snap. They are bound to the editor canvas, leaving arrows and Ctrl+A available normally inside text fields. Preview mode hides arrangement tools and blocks these editing actions. X/Y inspector changes translate the full selection; size handles and width/height editing apply only to a single widget. Other inspector fields describe the primary widget.

Arranging widgets does not change a running display until the next Push.

## Mosaic arrangements

**All Templates** lists the side-by-side, stacked, quad and strip presets.
**Custom Layout** lets you choose any rectangular grid of two to four tiles,
including a three- or four-panel column and a four-panel row. Both controls
keep the current bezel settings and change the preview until the next Push.

**Open Saved Mosaic** restores the grid, row-major tile assignments, empty
slots and bezel settings. An unavailable panel keeps its slot. Assigning a
display to another slot moves it there. Mosaic assignments are independent
of selection on the Displays page.

**Save Mosaic** asks before replacing an existing name, matching names
without regard to case or surrounding spaces. Declining keeps the draft and
the saved arrangement. **Cancel** restores the last opened or saved
arrangement, including its name and bezel calibration. A draft with no saved
arrangement returns to the default grid. Saving and canceling leave live
output on its last pushed arrangement.

Each tile covers 480 × 320 pixels. With bezel compensation on, the gap
adds 0 to 160 logical canvas pixels between neighboring tiles. For example, a
side-by-side pair with a 24 PX gap has a 984 × 320 canvas, with the right tile
starting at X 504. The **Bezel Compensation** switch shows **ON** or **OFF**.
The **Bezel Gap** slider shows the configured width in pixels above the track.
Turning it off removes the gap from the preview and slice coordinates while
remembering its configured size.

Older records with a supported grid open in their saved display order with
compensation off.

Mosaic scales the current Designer canvas to fill the merged width and height.
The preview places the tile slices edge to edge and leaves empty slots blank.
With compensation on, a bezel-width overlay sits over adjacent tile seams at
50% opacity. **Push** snapshots the current
layout, tile assignments and panel settings. The engine refreshes widget
readings, renders one shared frame each second, and sends each assigned AX206
its own 480 × 320 crop. Artwork under a compensated gap is skipped. Slices use
the pushed brightness and landscape orientation. Portrait panels require a
landscape setting for this grid.

The preview shows **Unapplied changes · Push to apply** when its arrangement
or Designer layout differs from the last Push. Live readings do not trigger
the message. **Pushed Slices** keeps showing the current panel statuses and
the coordinates from the last Push while you edit the preview.

A busy Mosaic skips ticks. Use **Retry** under a failed panel in **Pushed Slices**
to resend its last pushed slice. Other panels keep updating while it retries.
After an accepted frame the panel rejoins the live stream. Push again to apply
editing or arrangement changes.
Mosaic takes over its assigned landscape panels after existing Designer writes
finish. A Designer Push takes back its selected panel. Other panels keep
refreshing. **Stop Updates** stops Mosaic and Designer streams, leaving the
last frame visible. An active USB write can finish.

Restarting the engine resumes the active Mosaic. With **Restore last
dashboards** on, reopening Studio restores the Mosaic arrangement and resumes
its last pushed Designer layout with fresh readings. It restores the pushed
tile assignments and bezel settings while Mosaic is active. The Designer draft
is saved independently. A tile reclaimed by Designer or stopped by a failure
stays out of the resumed Mosaic until the next Push. If you stop updates before
quitting, Studio remembers the arrangement and opens with Mosaic stopped.
Sessions saved before Mosaic restore was added need one Mosaic Push to
record an active stream.

System Monitor in the Designer widget list includes **NET IN / OUT · SPARKLINE**. It combines inbound/outbound traffic with distinct labelled lines on one shared MB/s scale. Canvas saves and session restoration retain both source bindings.

System Monitor also offers **NETWORK INTERFACES** and one **interface-name IP** TEXT widget per discovered network interface. The full list shows names, state and IPv4/IPv6 addresses; an individual widget follows the selected adapter through IP changes using its stable ID. Network text wraps and fits its widget. The Data sources inspector provides a read-only scrollable address view.

Each discovered interface also offers **interface-name IN / OUT · SPARKLINE** in System Monitor. It plots that adapter's inbound/outbound histories together, with cyan/amber labels and a shared MB/s scale. Both saved bindings follow the adapter ID; changing its primary source to another interface's IN source changes the OUT binding to match.

## Live updates and responsiveness

Normal desktop startup uses three independent processes: Tk Studio for editing, the supervised engine for sampling/USB, and a dedicated worker for Designer/Preview raster rendering. Preview requests keep at most one active render and one newest pending snapshot per view; intermediate updates are coalesced. Complete frames replace the existing canvas image, with editor overlays kept separate. Hidden Designer views still receive current values but skip raster work until shown. The worker uses the same RGB565 rendering, brightness and orientation rules as device output.

Sensor ticks update live values and artwork without reloading inspector entries, recreating layer rows or resetting selection/scroll. Layer controls are reused for selection/style/name changes and only added/removed when their widgets change. Data sources Used By also retains unchanged controls. Unfinished inspector text remains intact during live refresh. Reopen Studio to load these UI changes.

## Scrollbars

Studio uses the shared `StudioScrollbar` in widget/source lists, source text details, the canvas browser and both canvas views. It uses themed ttk scrollbar elements with native thumb dragging, arrows and track paging; the global ttk theme remains unchanged. Square compact chrome follows the active palette immediately, including newly opened dialogs.

| Part/state | Design token |
|---|---|
| Track | `void` |
| Resting thumb | `line_strong` |
| Borders | `line` |
| Arrows | `text2` |
| Hover thumb/arrows | `text3` / `cyan` |
| Pressed thumb/arrows and focus outline | `cyan` |
| Disabled thumb/arrows | `line` |

Bars support Tab focus, direction arrows, Page Up/Down, Home/End and wheel input; disabled controls ignore keyboard/wheel commands. Vertical and horizontal orientations share the same tokens across Night ops, Daylight and High contrast. Device artwork is unaffected.

All network traffic sparklines now include current interface/name and IP context below the plot, respecting Include IPv6. Aggregate graphs say ALL INTERFACES and show active adapter/address details. Newly added graphs allow extra room for this footer; saved sizes remain unchanged. Long captions fit the widget and crowded address lists show +N MORE. Enlarge a graph for more address details. These live identities follow source retargeting without adding undo steps.


Select a network sparkline and open Inspector > Style for independent **Show interface name** and **Show IP address** switches. Both default on for old canvases. Choices apply to the selected widget, save in canvases/templates/sessions, and support Undo/Redo. Turning both off removes the footer and expands the plot. Aggregate graphs hide adapter names or addresses consistently; automatic interface captions become generic NET IN/OUT when names are hidden, while custom captions remain unchanged. Include IPv6 still controls which address families are available. Like other layout edits, Push applies these choices to a running panel.

System Monitor includes **SYSTEM UPTIME**, a one-second readout formatted as HH:MM:SS, prefixed with days after the first day. It measures OS uptime independently of Studio and engine restarts.

The outdoor temperature widget uses live Open-Meteo readings and matched location/country metadata. Configure it in Data sources > API > Weather API: choose a country, search a city/postal code and select a result, or use automatic approximate public-IP detection. Inspector > Data shows the source location read-only and links to its selector. Errors show unavailable values instead of sample temperatures. See [Live weather](weather.md) for refresh, location, attribution and free-provider details. Smart Home Hub is no longer bundled. Basic is shown as System Info; its internal basic ID and saved hostname bindings remain compatible.
