# Widget styling

Select a widget in Designer > Edit, then open Inspector > Style. The Inspector
scrolls so all controls remain accessible on smaller windows.

- **Align** chooses left, center or right alignment inside the widget's padded
  content slots. Values and their units align as one adjacent group.
- **V Align** chooses top, middle or bottom alignment within the available text
  slot. Multiline text moves as one block. Graph plots, meter bars, dates and
  weather footers retain their reserved regions; a gauge also positions its
  dial within the space remaining after the label.
- **Label position** docks the label at the top, bottom, left or right, reserving
  space for the remaining content. Side labels default to middle vertical
  alignment unless V Align is explicitly set. Each selector has **Default** to
  restore the widget's original rules: gauge labels at the bottom, other visible
  labels at the top. Choosing label position does not enable a hidden label;
  hidden labels reserve no space. Explicit placement choices use the styled
  layout, like padding and font overrides.
- **Show label** independently shows or hides the widget title. Hiding it gives
  its space to the remaining content. Plain TEXT widgets have no title by
  default; enabling this switch adds one.
- **Interior padding · PX** sets top, right, bottom and left in canvas pixels.
  Link all sides changes them together. Unlink it to edit them independently.
- **Text sizes** lists the named elements available for that widget: label,
  value, unit, clock date, weather location/status, secondary graph value/unit,
  interface name, IP address and empty-graph message, as applicable.
- Each named element has **Align** and **V Align** overrides. **Inherit** uses
  the widget's setting or the presentation's default; choosing an explicit
  direction overrides it for that element. Units follow their value's horizontal
  alignment as an adjacent group, and inherit its vertical override unless the
  unit has its own V Align. Unit controls therefore only expose V Align.
  Paired network graphs identify the roles as **IN VALUE** and **OUT VALUE**.
  Their default places IN at the left padded edge and OUT at the right padded
  edge. To enforce those edges on a widget with an explicit overall Align,
  choose IN VALUE > Align > LEFT and OUT VALUE > Align > RIGHT.
- **AUTO** sizes text to fit its available space. **PX** sets a canvas-pixel
  size. **% HEIGHT** sizes each element relative to the widget's interior height
  after padding, so it grows when the widget grows. Font values accept integers
  from 1 to 256. Zoom and display orientation scale the design consistently.
- Each text element has an independent **AUTOFIT ON/OFF** switch. ON can shrink
  the selected size to fit both width and height; an explicit PX/% size is its
  upper limit. OFF renders the requested size without shrinking. Turning it off
  while the size mode is AUTO switches to an editable 16 PX starting size.
  Choosing PX/% from AUTO also starts with autofit off; selecting AUTO enables
  it. You can subsequently enable autofit while retaining an explicit size.
- **Reset widget styling** removes the selected widget's presentation overrides
  and returns it to its original rendering rules. It preserves its size,
  source, label text, accent and the existing interface-name/IP switches.

With autofit OFF, excess text is clipped at its content slot and widget padding
instead of changing font size or painting over adjacent widgets. PX remains
constant when the widget is resized; % HEIGHT still follows the interior height.
With autofit ON, width and height both participate in fitting. Styled single-line
TEXT uses the available interior height and keeps names such as hostnames on one
line. Network lists and multiline values retain wrapping, with fitting when ON
and fixed-size clipped lines when OFF.
Network graphs retain the shared IN/OUT scale and the existing identity
switches. Weather retains matched source location/status information.
Oversized padding is reduced proportionally during rendering to avoid inverted
geometry; very small interiors can leave no room to draw content.

These controls apply to the primary widget in a multiple selection, like the
existing Style fields. Changes support Undo/Redo and save in canvases,
templates and restored sessions. Live sensor updates preserve unfinished
Inspector entries. Designer, Preview and device output use the same renderer.
Push applies edits to a running panel; pushed layouts retain their own nested
style snapshots until the next Push.

## Defaults for newly added widgets

Inspector > Layout contains **NEW [TYPE] DEFAULTS**, with default width and
height. Enter dimensions and choose **Save size + style defaults** to save them
along with the selected widget's padding, text sizes, autofit, alignment and label position/visibility.
This creates a default for that display type (READOUT, GAUGE, METER, SPARKLINE,
CLOCK or TEXT), across data sources. Dimensions are 1–480 wide and 1–320 high.
Data bindings, live readings, label text and accent are not copied.

The defaults affect subsequent catalog additions and drag-placement outlines.
They do not resize or restyle existing widgets, even those created from the
same defaults. **Restore factory defaults** removes the saved creation preset
for that type and restores its source-specific factory dimensions for future
additions. It leaves the current widget unchanged. With no saved preset, the
dimension entries initially show the selected widget's size as a starting point
for saving a new preset.

Defaults live in `widget-defaults.json` inside the selected library. Switching
libraries immediately changes which defaults new widgets use. Existing files
are not moved. Invalid/unreadable defaults produce an Inspector message and
new widgets use factory defaults; explicit save failures show an error.

## Presentation model

Existing widgets without overrides keep their original artwork. Saved widgets
can carry an optional, validated `style` object:

```json
{
  "version": 1,
  "align": "center",
  "valign": "middle",
  "label_position": "left",
  "padding": {"top": 8, "right": 12, "bottom": 8, "left": 12},
  "elements": {
    "label": {"visible": true, "align": "left"},
    "value": {"font": {"mode": "px", "size": 28}, "autofit": false, "align": "right", "valign": "bottom"},
    "unit": {"font": {"mode": "percent", "size": 15}}
  }
}
```

Missing font records mean AUTO when autofit is enabled. Missing `autofit` means
ON for compatibility with existing styles; it must be a boolean when supplied.
An element with `autofit: false` and no explicit font uses 16 PX. Missing label visibility follows the widget's
original label behavior. Padding, if supplied, contains all four sides, each
an integer from 0 to 4096. Empty overrides retain the legacy artwork.

Optional widget-level `align` accepts `left`, `center`, `right`; `valign` accepts
`top`, `middle`, `bottom`; and `label_position` accepts `top`, `bottom`, `left`,
`right`. Omitted keys preserve the existing type-specific placement. Invalid
values are rejected. These choices share the normal save/default/history path
and do not change the selected font size or autofit setting.

Element records also accept `align` and `valign` with the same values. Precedence
is element override, then widget setting, then the presentation's default.
Inherit removes the corresponding element key; it is not a saved enum value.
This applies to ordinary widgets and to every child inside a compound, including
static text. Save size + style defaults retains these overrides too.

Element IDs name presentation parts independently of data-source IDs. The
validator accepts up to 64 named elements with stable lowercase IDs, including
future compound parts, while current renderers draw the supported named parts.
Compound widgets now reuse these presentation records on independently bound
ordinary elements in a local design area; see [Compound widgets](compound-widgets.md).
The compound contents editor supports direct selection, drag, resize and alignment
alongside these shared text controls.

Creation presets are separate versioned records (`version: 1`, `kinds` keyed by
display type), containing only `w`, `h` and optional `style`. They are copied
into new instances rather than inherited through a live link. Unknown style
versions and malformed values are rejected during canvas/session loading.
