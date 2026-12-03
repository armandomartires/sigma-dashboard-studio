# Windows desktop dashboard overlay

Run Dashboard Overlay in the signed-in Windows session using the desktop Python
environment with Tk and Pillow. An overlay is a borderless, topmost dashboard
at the upper-right of the selected monitor's work area by default. It uses the same
server-rendered 480×320 frame as a panel. You can choose a corner or the center
of any edge, and set a size for each monitor. Its window does not take focus
when a frame arrives.

## Launch and pair

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m ax206_dashboard overlay
```

Choose **Open Overlay Controls** from the AX206 notification-area icon for
setup, monitor identification or reconnecting. Once paired, the tray starts
the helper quietly when the tray starts. Closing its controls keeps the helper
running in the signed-in Windows session so it can reconnect after a service
restart. **Exit overlay helper** disconnects it from Browser Studio.

When Windows is still bringing up the configured paired-agent network address,
the service keeps its local AX206 output running and retries the overlay listener
every five seconds. The helper can advertise its monitors once the listener opens.

Create a fresh invitation using the [paired-agent setup](paired-agents.md#enroll-an-agent),
then select **Import server invitation** in Dashboard Overlay. The server can be
on this computer or another machine reachable at the TLS address in the
invitation. The helper stores its identity and credential beneath
`%LOCALAPPDATA%\SigmaRecon\AX206 Overlay` and reconnects on later launches.
`--installation` selects a separate pairing directory for a test engine.
`--invitation` imports an invitation on first launch without opening the file
picker.

## Put a dashboard on a monitor

1. In Browser Studio, open **Displays → Add Screen Overlay** and choose a
   monitor. Each monitor can have one overlay. Existing overlay cards remain
   available after an upgrade.
2. Select a saved design on the overlay card and click **Assign dashboard**.
   You can also open **Design** from the card and push a draft from Designer.
3. Use **Show overlay** on the card to hide or show that overlay while
   keeping its dashboard assignment. Turning it back on opens the dashboard
   even if it was tucked before hiding. Choose a **Position** and adjust **Size**
   and **Transparency** on the same card. **Drawer mode** controls whether the
   overlay can tuck into a screen edge. Turning drawer mode off reopens a tucked
   overlay flush with that edge. Turn on **Full edge** to span the monitor on
   the selected edge. Use **Left center** or **Right center** for full height,
   and a top or bottom position for full width.
4. Choose **Remove overlay** to hide it and clear its assignment. You can
   add that monitor again from the picker. Remove affects only the selected
   overlay. **Stop all output** clears the other dashboard assignments too.

Closing the browser leaves the assignments running while the server and
the Windows helper are running. The helper can also render overlays for an
older server. In that case, **Show overlays on older servers** in the helper controls its
available targets, and you assign a dashboard in Designer.

## Identify and arrange monitors

- Click **Identify Monitors** in Dashboard Overlay to show each monitor's
  Browser Studio target label for three seconds.
- Choose **Position** and **Size** on the display card, or select a monitor
  in the Windows helper to use its placement controls.
  Size ranges from 25% to 300% of the 480×320 frame.
  The helper keeps the frame's aspect ratio and fits it inside the work area.
- Drag the dashboard when the pointer shows four arrows to place it anywhere
  on its assigned monitor. Release it within 16 pixels of a work-area edge
  to snap flush to that edge. Hover over any corner for a diagonal resize
  cursor, then drag to resize. Choose a position in settings to return to a
  preset position.
- With drawer mode enabled, hover over the dashboard to reveal four arrows.
  Click an arrow to tuck the dashboard into that edge. The expanded buttons and
  collapsed handle have 75% transparent backgrounds. The collapsed handle
  stays visible without hovering. Click it to reopen the dashboard flush with
  that edge at its saved size and alignment. The slide stays inside the assigned monitor.
  The handle clears when Studio stops output or the
  last frame expires.
- **Full edge** extends both the open drawer and its collapsed handle. The
  display card shows the monitor resolution on the locked axis. Edit **Width
  (px)** for a left or right drawer, or **Height (px)** for a top or bottom
  drawer. This controls how far it extends inward. The dashboard image keeps
  its aspect ratio. Use the hover arrows or the **Position** setting to move
  the drawer to another edge.
- Turn on **Reserve desktop space** to give the open Full edge drawer a
  dedicated strip of the monitor. Maximized windows fit beside it. Tucking
  the drawer releases the strip and leaves the handle accessible. Windows
  coordinates the drawer with the taskbar, and Designer uses the available
  docked dimensions. Drag the grip on the drawer’s inner edge to resize it.
  The new depth is saved and appears on the overlay card.
- Choose **Design** from a Full edge overlay card to edit at the expanded
  drawer's resolution. For example, a 517 px right-side drawer on a 1440 px
  monitor opens a 517 × 1440 canvas. Saves retain the canvas dimensions, and
  Preview and Push use the same proportions and artwork. Device Preview opens
  at **Fit**, which shows the whole canvas at its original aspect ratio. Existing 480 × 320
  assignments stay fitted within the drawer until a new design is pushed.
  Very large windows use a proportionally reduced raster above four million
  pixels while the Designer retains the monitor's pixel coordinates.
- Use the **Transparency** slider for the chosen monitor. It ranges from 0%
  (fully opaque) to 70% transparency and applies to the expanded window.
- Changes apply to an active overlay and save immediately in
  `monitor-placements.json` in the helper's installation directory. Each monitor
  retains its position, size, opacity and drawer state across restarts. A drag
  saves when you release the mouse. The defaults are **Top right**, **100%**
  size, **100%** opacity and **Drawer mode** on.

Removing a monitor clears its overlay. If Windows presents the same monitor
identity again, its active assignment can resume. If Windows renumbers or
reidentifies the monitor after a topology change, choose the new target in
Studio. This overlay runs on the signed-in desktop. The lock-visible second
screen is tracked separately in S008.

## Verification

The isolated Windows test positioned a live overlay on the native monitor
and offered a second test target to check selection and monitor loss. It
verified the window's native location and no-activation style, continued
delivery without Browser Studio requests, and clearing on local hide and
Stop. Testing with a second attached Windows monitor remains open.

The installed service also passed enrollment and Push through the actual
Browser Studio page. The signed-in overlay displayed the saved **Essentials**
dashboard on `Display 6785 [2a0a1987f0c1]`, the monitor reported by the test
session. Its rendered pixels continued changing after the test browser closed.
The two AX206 assignments continued receiving fresh frames.

The placement regression verified native identification badges, live resizing,
and restored placement after recreating the helper against the same engine.
The installed-service check also verified **Bottom left** at **125%** across
two signed-in helper processes. The test restored the previous placement and
confirmed the installed engine's process stayed running.
