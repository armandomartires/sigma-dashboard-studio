# Session · Verify General settings

- Checked all seven General controls on installed Browser Studio in Chromium
  at 320, 390 and 1440 CSS pixels. Windows Services reported delayed automatic
  startup. Both AX206s continued to acknowledge frames throughout the check.
- Restarted an isolated engine with two assigned displays. Restore on resumed
  both streams. Restore off took effect at the next start and cleared the
  active assignments. Section reset restored the switch and kept the
  separately saved Appearance preference.
- The General, tray, settings and service checks passed 26 tests. The
  fake-registry startup test now uses a short workdir to keep its command
  within the Windows Run limit.
- The installed-control evidence is in `.ai/tmp/general-verified-20261201`.
