# System monitor: readings and graphs

System Monitor V1.1 supplies current readings and real sampled histories to Data sources, Designer, Preview and the USB dashboard engine. One engine SensorFeed samples the host independently of display output; there is no need to Push to get readings in the inspector. Every panel uses that same timeline.

## Catalog

| Category | Values |
|---|---|
| CPU | Physical core count, logical thread count, total load %, package temperature when exposed |
| GPU | Per-device load, temperature, dedicated VRAM total/used; CUDA core count on supported NVIDIA drivers |
| RAM | Physical total and used in GiB, plus the compatible existing percentage source |
| VRAM | Dedicated total/used in GiB for each reported GPU; primary-GPU aliases remain available |
| Cooling | Every reported fan sensor, each with an independent stable identifier and RPM |
| Mounted drives | Dynamically discovered drive letters (fixed, removable and mapped network) and folder mount points, with C:-style percentage usage meters and the same Designer display styles |
| Physical drives | Every Windows physical disk, including USB and unmounted drives: capacity, attributable mounted-volume data used, and read/write MB/s where counters exist |
| Network interfaces | A live interface/address list and a TEXT/IP source for each normal Windows adapter plus loopback; includes VPN, virtual adapters and assigned IPv4/IPv6 addresses |
| Existing sources | C: usage, network down/up, local clock, OS hostname (HOST NAME) and system uptime (SYSTEM UPTIME) |

Existing source IDs are preserved. The legacy FAN 1 aliases the first reported fan, while discovered fans have separate identities derived from their provider paths. NVIDIA adapters use UUID-based sources; physical disks use hashed serial/PNP identity; device indexes are only labels/fallback identities. Identical fan names or GPU model names are never merged. Source settings and hidden-widget choices continue to use stable IDs. Disconnected devices remain visible as unavailable for the current engine session.

Physical-disk used capacity means data used by mapped, lettered volumes on that physical disk. It excludes unallocated space and is not presented as raw-sector allocation. Ambiguous/spanned volumes and disks without attributable volumes show unavailable instead of guessed usage. Static/drive CIM inventory refreshes independently about every ten seconds; GPU/fan providers poll separately. Mounted-drive usage sources are built from that periodic inventory, without a configured list of drive letters. New mounts appear automatically; removed mounts retain their stable source bindings and become unavailable, then resume when reconnected. Folder-mounted volumes are included only when Windows reports an actual mount path, so hidden system/recovery volumes do not appear. C: keeps its existing source ID and fast OS-counter reading; other mounts default to the same percentage meter, amber accent, refresh preference and warning thresholds. Mounted filesystem usage does not depend on attribution to a physical disk and includes mapped network drives. Slow queries do not delay CPU/clock sampling or USB frames.

## Current readings and graphics

Data sources displays the current reading, its unit, status, provider, history and min/max. RAM and VRAM totals round to whole GiB with no decimals (for example, 63.91 becomes 64); memory-used readings retain two decimals. Raw readings and histories retain their full precision. Designer lists CPU LOAD, GPU LOAD, RAM USED and VRAM USED sparkline variants as ordinary widget rows, each with the same plus button as other widgets. They appear next to their numeric counterparts and reuse the same sensor and available history. Search for SPARKLINE to find them. The NET IN / OUT sparkline row combines the existing NET DOWN and NET UP sources in one widget: cyan inbound and amber outbound lines, separate labelled current rates in MB/s, and one automatic vertical range computed across both histories. Both lines retain the five range references. A shorter history aligns at the newest sample; an unavailable direction shows no trace and an unavailable current rate. The secondary source binding survives canvases and session restore, while both live histories are supplied by the existing feed without extra network sampling. Data sources Used By includes the widget for either direction. Disabled plugins and hidden picker fields hide the corresponding sparkline rows too. Sensor histories retain the last 60 valid samples. Every sparkline has five subtle horizontal reference lines at 0, 25, 50, 75 and 100% of its vertical range, including while waiting for samples. Percentage usage graphs use a fixed 0–100 scale. RAM/VRAM usage graphs in GiB use the current unrounded total capacity as their upper bound, including discovered per-GPU sources. Network and other non-usage graphs retain an automatic range in their source units. These reference lines are part of the shared Designer/Preview/device artwork and follow backlight brightness. In Designer, add a source, select the widget, then choose Style > Display as > SPARKLINE to show a current reading with its history chart. READOUT shows the numeric reading; GAUGE/METER remain useful for percentage sources. Add a source more than once to place several presentations together.

Sparklines on devices, Designer and Preview use real samples. With fewer than two samples they say WAITING FOR SAMPLES. Unavailable sensors clear their current graph instead of drawing fabricated data; zero RPM remains a valid stopped-fan reading. Sensor sample intervals are honored for history/current values, with a one-second minimum for the system monitor. The history caption says last 60 samples because a five-second interval spans more than a minute. The Mosaic demonstration artwork is still a mockup.

One UI reload is needed to load the new catalog/style controls. Backend changes continue to restart only the engine and preserve the editor. This work does not replace the current user's layout or automatically add dozens of widgets to a 480x320 screen.

## Providers and limits on this workstation

Native OS calls read CPU load, logical threads, RAM and network. Windows CIM supplies physical CPU cores and physical-disk inventory/counters. NVIDIA-SMI and NVML provide adapter UUIDs, load, temperature, VRAM and CUDA core count. A bundled persistent LibreHardwareMonitor 0.9.6 reader supplies all accessible fan and temperature sensors; external LibreHardwareMonitor WMI is a fallback. It is not necessary to start the LibreHardwareMonitor GUI for the bundled reader. Slow CIM and external WMI checks run independently of fast hardware polling.

Measured here: Ryzen 5 5600, 6 physical cores/12 threads; RTX 4060 Ti, 4352 NVML-reported CUDA cores and approximately 16 GiB dedicated VRAM; 63.91 GiB physical RAM; six physical drives. After hardware discovery the catalog contains 47 sources, including compatible aliases and one reported GPU fan at a valid 0 RPM.

Without low-level access, this host reports a placeholder zero CPU package temperature, which is rejected as unavailable, and no motherboard fans. Data sources > Enable Hardware Sensors now offers explicit PawnIO setup and a dedicated administrator reader. PawnIO 2.2.0 was installed and its driver confirmed Running. The elevated reader returned Ryzen 5 5600 CPU package/CCD temperatures, seven Nuvoton NCT6798D fan channels (one around 2570 RPM, others 0 RPM during the check), and the GPU fan. Generic board channels are not guessed to be particular physical fans. No PSU sensor rows were detected; a supported telemetry-capable PSU and data connection are required. PSU discovery is enabled in the reader.

The app does not invent fan slots, temperatures, GPU core counts or SMART values. CUDA cores are NVIDIA execution units, not comparable CPU cores or an invented universal GPU-core unit. Other GPU core counts remain unavailable when not provided.

The bundled helper and licenses/build instructions are under `ax206_dashboard/third_party/librehardwaremonitor/NOTICE.md`. It exits when its engine-owned stdin closes. Engine fake-device tests disable external hardware collectors; production telemetry is separately validated without activating any USB targets.

## Enabling hardware access

On normal app launch, Studio checks hardware sensor support in a background worker. When PawnIO is installed and the bundled reader is present, it automatically starts the dedicated reader. Windows may request UAC authorization; Studio remains responsive while authorization/detection completes. A missing driver is left for the setup action, and cancellation produces one startup result with a manual retry instead of repeated prompts. A disabled System Monitor plugin is respected.

Open Data sources and choose **Enable Hardware Sensors** for setup or retry. The dialog reports whether PawnIO is installed and whether the administrator reader is connected. Enable installs the bundled official signed driver only if it is missing, validates its pinned SHA256 and Authenticode publisher first, then starts the reader through Windows UAC. Canceled authorization, failed setup, restart-required exit codes and unavailable sensors are reported without closing Studio or changing its permissions. No fan controls or hardware settings are written.

The privileged helper is owned by the Studio-side engine client. Its only output is sensor JSON on a random local named pipe; the receiver verifies that the connecting PID matches the launched helper. No pickle or privileged command channel is used. Fresh rows are forwarded into the normal engine's provider cache; data older than five seconds expires. Engine replacement replays the latest rows and retains the same helper, avoiding another UAC prompt. Closing Studio disconnects the pipe and the helper exits; an owner-process watcher also covers UI crashes. Native checks verified fresh post-restart CPU telemetry with no USB targets and no surviving test reader.

On this workstation, the AX206 engine uses delayed automatic startup. The
**AX206 Hardware Sensors** task starts at boot as SYSTEM and runs the bundled
reader when the engine is running. The reader publishes samples to a protected
directory with read-only access for the service. The same local CPU TEMP source
feeds Browser Studio and the assigned dashboards. Samples expire after five seconds.

On installations without the startup task, **Enable Hardware Sensors** in the
**AX206 Browser Studio** tray menu starts a reader for the signed-in session.
When replacing or uninstalling the installed runtime, disable and stop the
hardware task first so it releases the runtime. Re-enable and start it after a
runtime update that includes the hardware publisher.

Authorization is per Studio session: a new app launch automatically attempts reader activation when installed support is available, with Windows managing UAC. The driver remains installed. Concurrent startup/manual attempts reuse one reader, and closing Studio during activation closes a reader that completes afterward. The existing session-owned reader continues across engine restarts; no always-running application service is configured. Driver access alone may still be insufficient on unsupported boards/PSUs; the dialog distinguishes connected access from sensors not exposed by the hardware.

## Suggested next improvements

1. Per-core CPU load and GPU engine breakdowns (3D, encode/decode, compute), plus clocks, power and hotspot temperatures where available.
2. SMART health, SSD wear and drive temperatures, with explicit unknown states for USB bridges that do not expose them.
3. Temperature/fan-stall alerts with a hold time to avoid transient false alarms, plus last-sampled age and provider-health warnings.
4. Layout presets suited to one 480x320 panel and device/source mapping that survives hotplug.

## Primary references

- NVIDIA SMI: https://docs.nvidia.com/deploy/nvidia-smi/index.html
- NVIDIA NVML device queries: https://docs.nvidia.com/deploy/nvml-api/group__nvmlDeviceQueries.html
- LibreHardwareMonitor source and releases: https://github.com/LibreHardwareMonitor/LibreHardwareMonitor
- Microsoft physical disk class: https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-diskdrive

The HOST NAME text reading comes from the operating system via socket.gethostname, without administrator access. It is sampled by System Monitor and uses the existing HOST NAME binding, including older Basic-plugin HOST widgets and saved canvases. Default/template host text is unavailable until a real reading arrives; no workstation identity is hard-coded.

Templates > Performance graphs opens an editable four-panel CPU/GPU/RAM/VRAM sparkline canvas. It uses the existing shared sensor sources and does not add duplicate polling. With insufficient valid samples, each chart waits for data; unavailable providers remain unavailable.

## Network interfaces and IP widgets

System Monitor exposes **NETWORK INTERFACES** and an **interface-name IP** source for each discovered adapter. Discovery uses Windows adapter GUIDs, not an address, display name or enumeration index, so the individual source remains bound through address changes and renaming. The independent background query refreshes about every ten seconds and does not block sampling or USB frames. Normal Windows adapters, VPN/virtual adapters and loopback are listed; low-level filter-driver interfaces are excluded. Addresses are local assigned IPv4/IPv6 addresses, including IPv6 scope IDs. No external IP lookup is performed.

The list includes interface state and every valid assigned address. Individual widgets show that adapter's current addresses; down-state annotations and missing addresses are explicit. Removed adapters become unavailable, including when a saved widget or existing inspector survives an engine restart, rather than retaining an old IP or switching to a similarly named adapter. New adapters appear automatically.

Data sources shows multiline text in a read-only scrollable area. Designer has matching TEXT widgets for the full list (480×240 by default) and one interface (320×104); the shared renderer wraps and fits their captions and addresses for Designer, Preview and device output. Canvas/session bindings use the existing stable source field. Existing aggregate traffic counters and NET IN / OUT sampling are unchanged.

## Per-interface traffic graphs

The System Monitor summary in Data sources has an **Include IPv6** switch, off by default. IPv4 addresses are shown initially to keep interface lines compact. Enable it to show both address families in the interface list, individual IP source cards and matching Designer/Preview/device widgets. The preference saves in Studio's `plugins.json` and reaches active display frames on their next refresh. Changing it updates Studio immediately without another discovery pass. Raw discovery retains all addresses, source identities stay the same, and IPv6-only interfaces show `NO IPV4 ADDRESS` while IPv6 is hidden. This controls address presentation; inbound/outbound traffic counters continue to include both protocols.

Every discovered adapter exposes **interface-name IN** and **interface-name OUT** sources in MB/s. Designer also lists **interface-name IN / OUT · SPARKLINE**, combining those two sources in one widget with cyan/amber lines, current-rate legends and one shared automatic scale. New interface graphs default to 320×128; long adapter captions fit the available width. Both directions appear in Data sources Used By and both bindings persist in canvases and sessions. Retargeting a combined graph to another adapter retargets both directions together.

The shared one-second sampler reads 64-bit native counters directly by interface GUID. Adapter names and indexes are not used to match traffic. Idle zero rates are valid; a new baseline is required at startup, after counter resets, link loss, API failure or adapter recreation. Missing/reset/down samples clear history and remain unavailable until valid deltas return. Removing an adapter clears its graph immediately when its native counters disappear, independently of slower interface/IP discovery. Existing aggregate graphs and IP widgets remain available.

Native layout and ownership follow [Microsoft GetIfTable2](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/nf-netioapi-getiftable2), [MIB_IF_ROW2](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/ns-netioapi-mib_if_row2), and [MIB_IF_TABLE2](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/ns-netioapi-mib_if_table2). The allocated table is released after every read. No elevated helper, new dependency or generated test traffic is required.


## Network graph identity

Every inbound, outbound and combined traffic sparkline includes a compact footer with the current interface name and IP addresses. Identity is resolved from the stable interface source prefix, so custom widget captions and adapters sharing an IP do not affect matching. Renaming or readdressing the adapter updates the footer on the next discovered reading. Missing interfaces clear their old addresses. The existing Include IPv6 option controls the addresses shown in graphs as well as IP source widgets.

Aggregate NET DOWN, NET UP and NET IN / OUT graphs identify their scope as ALL INTERFACES and list active adapters with addresses; they do not attribute aggregate traffic to a single interface. Newly added aggregate graphs default to 320×144. Existing saved graphs retain their geometry and gain the footer automatically when readings arrive. Headers, rates, reference lines and the plot remain separate from the footer. Long names are shortened to fit and crowded address lists show a +N MORE indicator; enlarge the widget to see more details.

Designer, Preview and device frames use the shared renderer and identity resolver. Names and addresses are live metadata, excluded from saved layout configuration and Undo/Redo history. Source bindings and custom captions remain unchanged.


## Uptime

SYSTEM UPTIME is a System Monitor readout source at /host/uptime, refreshed once per second in the existing sampling process. On Windows it reads the native 64-bit GetTickCount64 counter without a shell, hardware driver or elevation. It therefore continues through Studio/engine restarts and does not wrap at the old 32-bit counter limit. Supported Unix hosts use the OS boot clock or /proc/uptime; unavailable reads remain unavailable. Values use HH:MM:SS and a days prefix after 24 hours, with no invented numeric history. Designer offers a matching SYSTEM UPTIME readout widget.

Network sparkline Style settings independently control Show interface name and Show IP address for each widget. Both default on, persist with layouts and are ordinary undoable edits. Hiding both gives the plot the footer space. The shared renderer applies those choices to Designer, Preview and device frames; the live identity feed stays current while details are hidden. The global Include IPv6 setting still determines which IP addresses are displayed when that widget's IP switch is on.
