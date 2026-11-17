# Expanded system monitor

Task: `../tasks/S001.T020_SystemMonitorCoverage.md`.

User confirmed Instant and Graphics means current numeric readings and history charts. System Monitor V1.1 now reports CPU physical cores/logical threads, load and available temperature; per-GPU load/temp/CUDA cores and VRAM; absolute RAM; every exposed fan; all physical Windows disks with capacity, attributable volume use and throughput. Existing IDs remain compatible. A shared engine feed updates the inspector independently of USB and supplies true 60-sample graphs to panels/Designer/Preview. Slow hardware collectors do not block fast sampling. Catalogs scroll; Style selects SPARKLINE vs READOUT and other presentations.

Validation: 98 tests passed in 66.83s. Removing physical-drive metrics in memory fails the regression on expected disk count. Real production engine, no activated USB targets: 47 fields, 6 physical disks, 1 GPU fan at valid 0 RPM; 6 CPU cores/12 threads; 4352 CUDA cores; RAM 63.91 GiB and VRAM approximately 16 GiB. CPU temperature's placeholder zero is rejected; motherboard fans are not exposed by current access. Provider privileges/driver setup were not changed.

Bundled LHM 0.9.6 helper rebuilt with the installed Framework C# compiler; official unmodified libraries, source URLs and license notices included. No SDK/service/kernel driver installed. Temporary downloads are gitignored. User's current UI/layout was left untouched; new catalog/style UI requires one reload. Live example rendered to the session visualization directory.

Next: provider access for missing CPU/motherboard sensors; consider per-core/GPU-engine load, SMART/drive temperatures, stale-value/temperature/fan-stall alerts and compact panel presets. Full details in docs/system-monitor.md. No commit or push because no initial commit/remote exists; unrelated untracked files and credentials untouched.
