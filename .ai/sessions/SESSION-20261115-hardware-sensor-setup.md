# Hardware sensor setup

Completed S001.T024. User authorized the proposed embedded driver/access setup. Downloaded official signed PawnIO 2.2.0, verified published SHA256 and valid namazso.eu Authenticode publisher, bundled installer/license/provenance, installed with Windows RunAs -install. Exit 0; PawnIO Running. No persistent elevated application service/logon task was added.

Data sources now has Enable Hardware Sensors with driver/access diagnostics, responsive UAC/install handling and clear missing CPU/PSU readings. Dedicated C# reader enables PSU discovery, sends JSON over a random private named pipe, accepts no hardware-control commands, and ends on pipe/owner exit. Receiver checks launched PID and uses bytes/JSON rather than pickle. Studio stays unelevated. UI-side EngineClient retains the reader across engine replacements and forwards fresh rows; stale rows expire.

Actual standard-permission probe still lacked CPU/board data; elevated probe returned Ryzen 5 5600 package/CCD temperatures, seven Nuvoton motherboard fan channels (one around 2571 RPM, others zero), GPU fan RPM, no PSU rows. Native integration received a fresh post-restart CPU sample at 87.8 C with the same reader and zero USB targets. Test readers exited; only the original current Studio's normal helper remained. These were readings during tests, not sustained/idle temperature measurements.

Verification: full suite 132 passed in 164.14s; final diagnostic caption/assertion setup suite 7 passed in 2.75s; C# compiler and compileall passed. Regression failed as expected with telemetry injection disabled in memory. No current UI rebuild or test USB writes; current design remains in its old window. New setup action requires a UI reload and a per-session UAC authorization. Driver remains installed; future engine restarts keep the authorized reader.

References and limitations: docs/system-monitor.md, bundled NOTICE.md. No commit/push: no initial commit/remote; prior untracked work and credentials untouched. Next: reload current interface when its old-window design is safe, then enable the reader. PSU telemetry still needs supported hardware/data cable.
