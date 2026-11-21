"""Root-owned private-runtime modes, including bundles imported from Windows."""

import os
import stat


def protect_runtime(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError('The runtime must be a real directory.')
    for path in (root, *root.rglob('*')):
        mode = path.lstat().st_mode
        if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
            raise ValueError('The runtime contains an unsupported special file.')
        os.chown(path, 0, 0, follow_symlinks=False)
        if not stat.S_ISLNK(mode):
            path.chmod(0o755 if stat.S_ISDIR(mode) or mode & 0o111 else 0o644)
