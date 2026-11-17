"""Logging level filters the file, and the saved level reloads."""

import logging

import pytest

from ax206_dashboard.catalog import DisplayDesk, DisplayStore
from ax206_dashboard.log import apply_level, configure_logging, flush_logging, prune_old_logs, shutdown_logging
from ax206_dashboard.panels import sightings_from_devices
from ax206_dashboard.settings import AppSettings
from tests.test_displays import _device


@pytest.fixture
def log_file(tmp_path):
    path = configure_logging("INFO", tmp_path / "logs")
    yield path
    apply_level("INFO")
    shutdown_logging()


def test_info_hides_a_debug_line_until_the_level_drops(log_file) -> None:
    logging.getLogger("ax206_dashboard.catalog").info("kept-line")
    logging.getLogger("ax206_dashboard.catalog").debug("hidden-line")
    flush_logging()
    text = log_file.read_text(encoding="utf-8")
    assert "kept-line" in text
    assert "hidden-line" not in text
    apply_level("DEBUG")
    logging.getLogger("ax206_dashboard.catalog").debug("shown-line")
    flush_logging()
    text = log_file.read_text(encoding="utf-8")
    assert "shown-line" in text
    assert "logging level is DEBUG" in text


def test_a_saved_level_reloads_and_a_bad_file_stays_at_info(tmp_path) -> None:
    path = tmp_path / "settings.json"
    settings = AppSettings(path)
    assert settings.set_logging_level("warning") is None
    assert AppSettings(path).logging_level == "WARNING"
    assert settings.set_logging_level("verbose") == (
        "logging level must be one of DEBUG, INFO, WARNING, ERROR, TRACE"
    )
    broken = tmp_path / "bad.json"
    broken.write_text("{", encoding="utf-8")
    failed = AppSettings(broken)
    assert failed.logging_level == "INFO"
    assert failed.load_error.startswith("Could not read")
    assert broken.read_text(encoding="utf-8") == "{"
    apply_level("INFO")


def test_developer_mode_turns_the_saved_level_on(log_file, tmp_path) -> None:
    settings = AppSettings(tmp_path / "settings.json")
    assert settings.set_logging_level("DEBUG") is None
    logging.getLogger("ax206_dashboard.shell").debug("hidden-action")
    flush_logging()
    assert "hidden-action" not in log_file.read_text(encoding="utf-8")
    assert settings.set_developer_mode(True) is None
    assert settings.logging_level == "DEBUG"
    assert settings.effective_level() == "DEBUG"
    logging.getLogger("ax206_dashboard.shell").debug("shown-action")
    flush_logging()
    text = log_file.read_text(encoding="utf-8")
    assert "shown-action" in text
    assert settings.set_developer_mode(False) is None
    assert settings.effective_level() == "WARNING"
    logging.getLogger("ax206_dashboard.shell").debug("quiet-action")
    flush_logging()
    assert "quiet-action" not in log_file.read_text(encoding="utf-8")
    again = AppSettings(tmp_path / "settings.json")
    assert again.developer_mode is False
    assert again.logging_level == "DEBUG"


def test_trace_records_a_debug_line_and_warn_is_warning(log_file, tmp_path) -> None:
    apply_level("TRACE")
    logging.getLogger("ax206_dashboard.catalog").debug("trace-line")
    flush_logging()
    assert "trace-line" in log_file.read_text(encoding="utf-8")
    settings = AppSettings(tmp_path / "settings.json")
    assert settings.set_logging_level("warn") is None
    assert settings.logging_level == "WARNING"


def test_old_rotated_logs_are_removed(tmp_path) -> None:
    active = tmp_path / "ax206-dashboard.log"
    active.write_text("keep", encoding="utf-8")
    old = tmp_path / "ax206-dashboard.log.1"
    old.write_text("drop", encoding="utf-8")
    old.touch()
    import os

    os.utime(old, (0, 0))
    other = tmp_path / "notes.txt"
    other.write_text("stay", encoding="utf-8")
    prune_old_logs(tmp_path, 14)
    assert active.exists()
    assert not old.exists()
    assert other.exists()


def test_a_scan_records_each_panel_at_debug(log_file, tmp_path) -> None:
    apply_level("DEBUG")
    desk = DisplayDesk(
        DisplayStore(tmp_path / "displays.json"),
        lambda: sightings_from_devices(
            [
                _device(serial_number="20201115", port_numbers=(8, 4)),
                _device(serial_number="", port_numbers=(8, 1)),
            ]
        ),
    )
    desk.rescan()
    flush_logging()
    text = log_file.read_text(encoding="utf-8")
    assert "scan found 2 panels" in text
    assert "port:2:8.1" in text
    assert "port:2:8.4" in text
