# AX206 USB display

The panels on this machine are AppoTech AX206 photo-frame controllers used as small dashboards. The client paints them by sending one full RGB565 frame over USB. It does not bind a Windows display driver, and it does not send a backlight command.

This note is the device record: what is attached, how a frame is sent, and what the backlight research found. Code that implements the wire format lives in `ax206_dashboard/packets.py` and `ax206_dashboard/ax206.py`.

## Identity

| Fact | Value |
|---|---|
| Chipset | AppoTech AX206 |
| USB ID | `1908:0102` |
| Product string | `USB-Display` |
| Panel on this client | 3.5 inch, 480Ã—320 landscape, RGB565 |
| Transport | USB mass-storage bulk-only, vendor CDB |
| Endpoints | Bulk OUT `0x01`, bulk IN `0x81`, interface 0 |
| Windows without a userspace driver | Code 28. That is the normal state. The inbox driver does not paint this chip. |

AIDA64's LCD guide (16 January 2026) lists `1908:0102` as AppoTech AX206 and describes the older hacked photo frames as 320Ã—240. The units this client drives are the later 480Ã—320 dashboard size. The same USB ID also ships as SmartCool. AIDA64 treats AX206 and SmartCool as separate LCD modules. SimHub's notes say sellers swap firmware that accepts a partial rectangle with firmware that accepts only a full frame, with no mark on the box.

The open error in this client says the panel stays at Code 28 until WinUSB is bound. pyusb talks to it through libusb 1 (`libusb_package` when that package is installed). One program owns a panel at a time.

`python -m ax206_dashboard fill RRGGBB` paints the first `1908:0102` device the USB library returns. `python -m ax206_dashboard ui` opens the studio, which opens a saved panel by its port key.

## This machine

Two panels share one Terminus USB 1.1 hub (`1A40:0101`, Windows hub 5, host port 8). Re-check the paths if a cable moves.

| Side | Hub port | What Windows showed on the side check | Port path the app uses |
|---|---|---|---|
| Left | 1 | Stayed connected. No serial. Instance `USB\VID_1908&PID_0102\7&BD4F813&0&1` | `8.1` |
| Right | 4 | Dropped and returned. Instance `USB\VID_1908&PID_0102\20201115` | `8.4` |

A later read of the USB string descriptor returned `20201115` from both panels, so that string is not a unit id. The address changes on replug and is not part of the key.

`panels.panel_key` builds the key:

- Bus and port present: `port:{bus}:{port}`, with the port numbers joined by dots. On this hub the saved keys are `port:2:8.1` (left) and `port:2:8.4` (right). The `8` is the host port inside the path, and the bus number is separate.
- Port missing, serial present: `serial:{serial}`.
- Neither: an empty key, and the panel cannot be saved as a distinct unit.

Each panel is opened on its own. Painting one does not require the other to be plugged in.

## Frame the client sends

Physical size is 480Ã—320. `present_frame` builds identity plates and solid fills. `dashboard_frame` builds Designer snapshots, applies brightness, and rotates them into that physical size. The driver blits the whole buffer.

| Orientation | Image drawn first | What the panel receives |
|---|---|---|
| 0Â° | 480Ã—320 | Unchanged |
| 90Â° | 320Ã—480 | One quarter turn clockwise |
| 180Â° and 360Â° | 480Ã—320 | Half turn |
| 270Â° | 320Ã—480 | Three quarter turns clockwise |

The device is not sent an orientation opcode. Rotation is done in the pixel buffer.

A full frame is `480 Ã— 320 Ã— 2` = 307,200 bytes. Published timings for this class of panel on USB 1.1 are about one to two full frames a second. This machine has not been timed.

The studio slider stores a backlight of 0â€“100 (catalog default 80). `scale_brightness` multiplies each RGB channel by that percent before the blit. At 0 the buffer is black. The Settings value `default_backlight` is stored and is not written to a panel. Designer and Preview use the same RGB565 brightness scale, including a black image at 0. `set_backlight` only saves the number. The panel changes when a later paint sends a new frame.

`AX206Display.fill` and the `fill` command skip that scale and send the solid color as given.

## Designer frames

Designer and Preview Push capture the current widget list and send one frame to the named panel. Editing, sampling and navigation stay on the UI thread; rendering and the USB write run in a background worker. A missing second panel does not prevent the selected panel from being updated.

`dashboard_art.py` supplies the shared drawing commands for gauges, readouts, clocks, sparklines, meters and text. `render.py` draws those commands with Pillow and the bundled fonts, then packs the image into big-endian RGB565. Designer displays that raster with editing overlays. Preview decodes the final device frame, so its colour depth, brightness and rotation match what is sent. Grid, selection handles and simulated banding do not reach the panel.

Push saves the current layout for that panel and starts a one-second refresh schedule with fresh system readings. Push again applies layout edits. STOP UPDATES stops every active panel; closing Studio also stops updates. Slow external temperature/GPU queries poll in the background; each frame uses fresh local counters and the latest completed hardware poll. Workers never access Tk. Each panel has at most one frame in flight: slow reads or USB writes skip ticks, so actual cadence can be slower than one second. USB errors stop the affected panel with a message; Push retries. Single-panel sparkline history uses real sampled values; Mosaic artwork remains a sample. Mosaic Push remains a solid-colour operation. The web API reader remains future work.

## Wire format

Every command this client sends is one bulk-only transaction: a 31-byte command wrapper, the pixel bytes, then a 13-byte status wrapper.

### Command wrapper

| Offset | Field | This client |
|---|---|---|
| 0â€“3 | Signature | `USBC` (`55 53 42 43`) |
| 4â€“7 | Tag | `de ad be ef` |
| 8â€“11 | Data length | Little-endian byte count of the pixel buffer |
| 12 | Flags | `00` (host to device) |
| 13 | LUN | `00` |
| 14 | CDB length | `10` (16 bytes) |
| 15â€“30 | CDB | The blit below |

### Blit CDB

Opcode `0x12`. The rectangle is inclusive on the wire. `blit_cdb(x0, y0, x1, y1)` stores `x1 - 1` and `y1 - 1`.

| Offset | Bytes for a full 480Ã—320 frame |
|---|---|
| 0 | `CD` vendor prefix |
| 1â€“4 | `00 00 00 00` |
| 5 | `06` |
| 6 | `12` blit |
| 7â€“8 | `00 00` x origin |
| 9â€“10 | `00 00` y origin |
| 11â€“12 | `DF 01` inclusive x end, 479 |
| 13â€“14 | `3F 01` inclusive y end, 319 |
| 15 | `00` |

The driver always passes the full panel. The CDB can name a smaller rectangle. Captures of the dashboard firmware show full-frame blits only, and SimHub turns partial draws off for the firmware that lacks them. Do not assume a partial blit works on these units.

### Pixels

RGB565, high byte first, row by row from the top left. Channel values are 0â€“255. The low bits that RGB565 cannot hold are dropped.

```
hi = (red & 0xF8) | ((green & 0xE0) >> 5)
lo = ((green & 0x1C) << 3) | ((blue & 0xF8) >> 3)
```

`red=0xF800`, `green=0x07E0`, `blue=0x001F` once the bytes are read as a big-endian 16-bit word.

### Status

The client reads 13 bytes from bulk IN. A good status starts with `USBS`. Byte 12 is the status, and 0 means the panel accepted the command. The read is tried three times, 4 seconds each. The OUT timeout is 20 seconds. A short write is a failure.

On a failed attempt the client clears a halt on both endpoints and tries again, up to three times. From the second failure it also resets the device and claims interface 0 again. A status other than 0 is not retried. It is reported as a rejected blit.

### Open and close

Opening claims interface 0 and preserves an already active configuration and its bulk endpoint state. Clearing healthy pipes while reopening a configured AX206 can stall the next blit. Initial configuration and transfer recovery still clear both endpoints. Live updates keep the claim between frames. Engine restarts drain the current frame and release the session before the next process reopens it. A key selects the matching port or serial. No key selects the first `1908:0102` device. Devices that were enumerated and not chosen are released. Close releases interface 0.

## Backlight

The module has a white LED backlight. That is what a panel spec is listing. The AX206 firmware drives the LED. Windows has no monitor brightness channel for it.

### Property command on firmware that implements it

The dpf-ax property interface, which lcd4linux exposes as `Backlight`, sets the lamp in eight steps. Zero is off and seven is full. The power-on level reported for these panels is 7. The steps are coarse: low values flicker or blank the glass, so hosts that have the command still scale pixels for the fine range.

The CDB used by the dpf-ax layout (Qiita, December 2024; `oae/sensorpanel`; `sunzhengya/ax206-usb-display-macos`) is:

```
CD 00 00 00 00 06 01 01 00 LL 00 00 00 00 00 00
```

`LL` is the level, 0 through 7. Byte 6 is set-property (`0x01`). Bytes 7â€“8 are property 1, little-endian. Bytes 9â€“10 are the level, little-endian. There is no data phase.

An EspUsbHost capture of a working host appends the panel size in bytes 11â€“14. For 480Ã—320 that tail is `DF 01 3F 01` (479 and 319). That host sends the command once after connect. The driver notes that a panel which woke dark stays dark until the command is sent. Qiita, on a `1908:0102` panel whose serial string was `WCH32`, reports that 0 leaves the image invisible.

### Firmware this client speaks

On a QDtech `USB-Display` of this same USB ID and 480Ã—320 size, measured 2 June 2026, set-property, the geometry query, and a standard SCSI INQUIRY time out and wedge bulk OUT. The panel stays wedged until the cable is unplugged. The only command that firmware implements is the blit above.

`packets.py` records the same limit: the only command this client sends is the vendor blit, because other vendor commands have wedged this firmware. `ax206.py` is blit only. That matches the SmartCool / QDtech report. It is not a fresh trial of the brightness CDB against the two panels on this hub.

Sending that CDB to discover the firmware can take a panel offline until it is replugged. Both panels share one USB 1.1 hub, so a wedged endpoint is visible to anything else on that hub.

The geometry query that wedges the same firmware is a vendor CDB `CD 00 00 00 00 02 00 â€¦` expecting 5 bytes back (width, height, one status byte). This client does not send it. Size is fixed at 480Ã—320 unless the caller overrides it.

The lamp therefore stays at the level the panel powered up with. Dimming in this app is the pixel scale described above. A black frame hides the image and leaves the LED on, so black can still glow. That scale is the same method lcd4linux's AX206 fork added on top of the eight lamp steps.

The brightness command is not something the paint path should send. A one-panel trial, with the other panel unplugged and a replug accepted as recovery, is a separate experiment. Replacing the firmware with the dpf-ax build would restore the 0â€“7 property on a classic photo frame. This client does not flash firmware, and the developer settings do not either.

### A different panel

Turing Smart Screen brightness is a serial command, number 110, on a different chip. Its level runs the other way, with 0 the brightest. Those bytes do not belong on `1908:0102`.

## Sources

- This tree: `ax206_dashboard/packets.py`, `ax206.py`, `panels.py`, `present.py`, `driver.py`, `settings.py`
- AIDA64 LCD guide, AX206 section: https://download.aida64.com/resources/lcd/aida64_lcd_guide.pdf
- dreamlayers/dpf-ax, lcd4linux `Backlight` 0â€“7: https://github.com/dreamlayers/dpf-ax
- sunzhengya, QDtech `1908:0102`, set-property wedges, blit only: https://github.com/sunzhengya/ax206-usb-display-macos
- EspUsbHost AX206 capture, brightness CDB and the boot-dark note: https://github.com/tanakamasayuki/EspUsbHost
- Qiita, `setbacklight` 0â€“7 on `1908:0102`: https://qiita.com/nak435/items/e0802355dad0f0865c69
- ukoda/lcd4linux-ax206, coarse lamp steps plus a 0â€“100 pixel scale: https://github.com/ukoda/lcd4linux-ax206
