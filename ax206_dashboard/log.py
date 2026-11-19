"""File and console log for the dashboard.

The package logger does not propagate, and it starts with a null handler,
so a test that never configures logging stays quiet. `configure_logging`
attaches a rotating file and the console.
"""

from __future__ import annotations

import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "TRACE")
LOG_NAME = "ax206-dashboard.log"
TRACE_LEVEL = 5
_MARK = "_ax206_dashboard_handler"

logging.addLevelName(TRACE_LEVEL, "TRACE")
logging.TRACE = TRACE_LEVEL

_logger = logging.getLogger("ax206_dashboard")
_logger.propagate = False
if not any(isinstance(handler, logging.NullHandler) for handler in _logger.handlers):
    _logger.addHandler(logging.NullHandler())


class RetainingFileHandler(RotatingFileHandler):
    keep_days = None

    def doRollover(self):
        super().doRollover()
        if self.keep_days is not None:
            path = Path(self.baseFilename)
            prune_old_logs(path.parent, self.keep_days, filename=path.name)


def normalize_level(level: str) -> str:
    name = level.strip().upper()
    if name == "WARN":
        name = "WARNING"
    if name not in LEVELS:
        raise ValueError(f"logging level must be one of {', '.join(LEVELS)}")
    return name


def configure_logging(
    level: str,
    log_dir: Path,
    max_bytes: int = 512_000,
    keep_days: int | None = None,
    *,
    filename: str = LOG_NAME,
) -> Path:
    """Replace the app handlers. Returns the log file path."""

    name = normalize_level(level)
    directory = Path(log_dir)
    directory.mkdir(parents=True, exist_ok=True)
    if keep_days is not None:
        prune_old_logs(directory, keep_days, filename=filename)
    path = directory / filename
    shutdown_logging()
    formatter = logging.Formatter(
        "%(asctime)s.%(msecs)03d %(levelname)-8s %(name)s %(funcName)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RetainingFileHandler(
        path, maxBytes=max(1, int(max_bytes)), backupCount=3, encoding="utf-8"
    )
    file_handler.keep_days = keep_days
    console = logging.StreamHandler()
    for handler in (file_handler, console):
        handler.setFormatter(formatter)
        setattr(handler, _MARK, True)
        _logger.addHandler(handler)
    _logger.setLevel(name)
    _logger.info("logging to %s at %s", path, name)
    return path


def apply_level(level: str) -> None:
    """Change how much is recorded. The message is written at the louder level."""

    name = normalize_level(level)
    new_value = getattr(logging, name)
    old_value = _logger.level or logging.INFO
    _logger.setLevel(new_value)
    _logger.log(min(old_value, new_value), "logging level is %s", name)


def flush_logging() -> None:
    for handler in _logger.handlers:
        handler.flush()


def shutdown_logging() -> None:
    for handler in list(_logger.handlers):
        if getattr(handler, _MARK, False):
            handler.flush()
            handler.close()
            _logger.removeHandler(handler)


def prune_old_logs(directory: Path, days: int, *, filename: str = LOG_NAME) -> None:
    """Delete rotated logs older than `days`. The active log and other files stay."""

    if days < 1:
        return
    folder = Path(directory)
    if not folder.is_dir():
        return
    cutoff = time.time() - days * 86400
    for path in folder.glob(f"{filename}.*"):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            if path.stat().st_mtime >= cutoff:
                continue
            path.unlink()
        except OSError:
            continue
