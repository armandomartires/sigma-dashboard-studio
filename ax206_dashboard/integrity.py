"""Bounded file inventories for offline backups and release candidates."""

from hashlib import sha256
from pathlib import Path
import re
import stat
import unicodedata


MAX_FILES = 30000
MAX_BYTES = 2 * 1024 ** 3


def safe_name(name):
    if not isinstance(name, str) or not name or '\\' in name:
        raise ValueError('Invalid inventory path.')
    for part in name.split('/'):
        if (part in ('', '.', '..') or part != unicodedata.normalize('NFC', part)
                or part.endswith((' ', '.')) or re.search(r'[\x00-\x1f<>:"|?*]', part)
                or part.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL',
                                                  *('COM' + str(n) for n in range(1, 10)),
                                                  *('LPT' + str(n) for n in range(1, 10))}):
            raise ValueError('Inventory paths must be portable relative names.')
    return name


def ordinary(path):
    info = path.lstat()
    if (path.is_symlink() or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode))):
        raise ValueError('Links and special files are not supported.')
    return info


def inventory(root, *, exclude=()):
    root = Path(root).absolute()
    for path in (root, *root.parents):
        ordinary(path)
    result, folded, total = {}, set(), 0

    def visit(directory):
        nonlocal total
        for path in sorted(directory.iterdir()):
            info = ordinary(path)
            name = safe_name(path.relative_to(root).as_posix())
            if name.casefold() in folded:
                raise ValueError('Case-insensitive inventory collision.')
            folded.add(name.casefold())
            if len(folded) > MAX_FILES:
                raise ValueError('Too many inventory entries.')
            if path.is_dir():
                visit(path)
            elif name not in exclude:
                total += info.st_size
                if total > MAX_BYTES:
                    raise ValueError('Inventory exceeds the size limit.')
                digest = sha256()
                read_bytes = 0
                with path.open('rb') as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        read_bytes += len(block)
                        if read_bytes > info.st_size:
                            raise ValueError('File grew during inventory.')
                        digest.update(block)
                after = path.stat()
                if (info.st_size, info.st_mtime_ns, info.st_ino, info.st_dev) != (
                        after.st_size, after.st_mtime_ns, after.st_ino, after.st_dev):
                    raise ValueError('File changed during inventory.')
                result[name] = {'bytes': info.st_size, 'sha256': digest.hexdigest()}
    visit(root)
    return result


def verify(root, expected, *, exclude=()):
    if not isinstance(expected, dict) or not expected:
        raise ValueError('Missing file inventory.')
    for name, record in expected.items():
        safe_name(name)
        if (not isinstance(record, dict) or set(record) != {'bytes', 'sha256'}
                or type(record['bytes']) is not int or record['bytes'] < 0
                or not isinstance(record['sha256'], str)
                or re.fullmatch('[0-9a-f]{64}', record['sha256']) is None):
            raise ValueError('Invalid file inventory.')
    if inventory(root, exclude=exclude) != expected:
        raise ValueError('File inventory mismatch; files are missing, changed or unlisted.')
