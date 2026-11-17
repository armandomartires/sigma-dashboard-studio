# Live updates

Implemented S001.T017. Push starts one-second sampled per-panel updates; Stop Updates and closing Studio stop dispatch. 77 tests passed. Cadence regression fails with dispatch disabled. No commit or remote exists.

Hardware check encountered the existing intermittent USB pipe error. Software reports it and stops the affected panel; Push retries. Restart Studio to load the new code.

Bounded live hardware retries accepted one frame each within 8/12-second windows; sustained 1 Hz was not established. Hardware sensor tools now poll separately from the frame loop.
