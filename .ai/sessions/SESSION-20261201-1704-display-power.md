# Session · AX206 display power

- Deployed console idle dimming, the local night schedule, and Windows sleep
  handling to the installed Browser Studio service.
- Matched accepted RGB565 frames on both physical AX206s under controlled
  input, night and suspend events. The rehearsal also exercised both Mosaic
  slices.
- A transient Windows startup timeout triggered a rollback on the first
  attempt. The retry succeeded. Both saved dashboards resumed with identical
  assignment bytes.
- See [S009.T005](../tasks/S009.T005_DisplayPower.md) for verification.
