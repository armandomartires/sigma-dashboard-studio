# Mosaic panel retry

Completed [S001.T067](../tasks/S001.T067_MosaicRetry.md). Verified that a
failed tile could retry its pushed slice during a draft edit, that the healthy
tile kept receiving frames during a blocked retry, and that the subprocess
retained the pushed Mosaic across engine replacement.
