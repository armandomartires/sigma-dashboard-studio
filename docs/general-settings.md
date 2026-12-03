# General settings

These settings apply in the normal `python -m ax206_dashboard ui` desktop entry point.

| Setting | Behavior |
|---|---|
| Start with the operating system | Adds/removes this installation's value under the current user's Windows Run key. Starts at sign-in without a terminal window. No administrator access or scheduled task is needed. |
| Start minimized to tray | Hides the window on the next launch, after creating a working tray icon. A tray failure leaves the window visible. |
| Keep running in tray when the window closes | The window close button hides Studio; sampling, panel updates and the engine continue. With this off, closing quits. |
| Restore last dashboards on start | Restores the editable widgets, selection, zoom, page, workspace mode, display choices and pushed layouts. This includes the Mosaic arrangement, its bezel settings and any active Mosaic stream. With this off, Studio starts with the default editor and no resumed streams. |
| Update channel / automatic downloads | Disabled and marked unavailable because there is no release feed. Service packages use [explicit local updates](local-package-updates.md). |
| Library folder | Switches installed-plugin discovery immediately. New installations use its `plugins` directory. Current editor and pushed layouts are saved in its `layouts/last-session.json`. Files in the previous library remain there. |

The tray menu offers Open Studio, Restart engine and Quit. Quit saves the session and shuts down the engine. Opening Studio again from the same working directory activates the existing instance, preventing duplicate USB engines. Tk work runs on the UI thread; native tray callbacks enqueue actions.

The Windows installed-service tray opens Browser Studio, provides service
controls and links to settings. See [Browser Studio](browser-studio.md).

Compound Edit Contents also remembers its zoom, Grid visibility, grid/snap spacing
and Snap state in `settings.json`. These shared editor preferences save as they
change and are included in settings import/export. They are separate from
dashboard restoration and widget designs, and persist even when a draft is
cancelled. Pan centers are remembered separately for each compound in a bounded
settings cache, with debounced navigation saves and a flush on editor close.
See [Compound widgets](compound-widgets.md).

Editor sessions save atomically after an edit settles for half a second, and when hiding or quitting. Sensor value/history changes alone do not rewrite the file. The engine saves pushed layouts and Stop independently when it acknowledges an output change. Missing saved displays are skipped on restore. Malformed editor sessions leave the default editor and an error message, with an invalid-file backup preserved before later autosaves. A sudden process/OS failure can lose draft edits within the debounce interval. See [engine assignments](engine-assignments.md).

Changing General settings, resetting the section and importing settings all apply the runtime behavior. A persistence or runtime error is surfaced and the preference is rolled back. Startup and library changes take effect immediately; the minimized and restore preferences control the next launch. Existing true startup/tray defaults now take effect on launching this version.

The Windows startup command uses absolute Python/launcher paths and an explicit working directory. It prefers `pythonw.exe` beside the current Python executable. Moving or removing Python/the checkout requires disabling startup or launching again from the new location. Each installation modifies only its own registry value. Windows may independently disable startup apps in its Startup Apps settings.

Verification covers settings transactions, actual Tk controls and plugin switching, tray lifetime, restore on/off and per-panel layout retention. Native workstation checks created/stopped a real tray icon, wrote/read/deleted a temporary Run value, and verified duplicate-instance activation. A Windows logout/reboot was not performed.

References: [Windows Run keys](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys), [pystray integration](https://pystray.readthedocs.io/en/latest/usage.html).
