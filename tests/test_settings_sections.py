"""Displays, privacy, and logging preferences round-trip without touching hardware."""

from ax206_dashboard.catalog import DisplayDesk, DisplayStore
from ax206_dashboard.log import apply_level
from ax206_dashboard.settings import (
    AppSettings,
    cache_button_caption,
    cache_size,
    clear_cache,
    secrets_caption,
)
from ax206_dashboard.studio import Studio


def test_section_defaults_round_trip_and_reject_bad_values(tmp_path) -> None:
    path = tmp_path / "settings.json"
    settings = AppSettings(path)
    assert settings.default_backlight == 80
    assert settings.frame_rate_cap == 10
    assert settings.dim_after_minutes == 15
    assert settings.sleep_behavior == "clock"
    assert settings.reconnect_displays is True
    assert settings.night_schedule is False
    assert settings.changed_frames_only is True
    assert settings.allow_remote_sources is True
    assert settings.send_usage_statistics is False
    assert settings.send_crash_reports is False
    assert settings.proxy_mode == "system"
    assert settings.host_agent_port == 47206
    assert settings.max_file_mb == 10
    assert settings.keep_days == 14
    assert settings.log_usb_traffic is False
    assert settings.set_displays(default_backlight=True) == "default backlight must be from 0 to 100"
    assert settings.set_displays(frame_rate_cap=0) == "frame rate cap must be from 1 to 30"
    assert settings.set_displays(sleep_behavior="nap") == "sleep behavior must be clock, off, or keep"
    assert settings.set_privacy(host_agent_port=80) == "host agent port must be from 1024 to 65535"
    assert settings.set_privacy(proxy_mode="socks") == "proxy must be system, none, or manual"
    assert settings.set_logging(max_file_mb=51) == "max file size must be from 1 to 50 MB"
    assert settings.set_logging(keep_days=False) == "keep logs must be from 1 to 90 days"
    assert settings.default_backlight == 80
    assert settings.set_displays(default_backlight=40, sleep_behavior="keep") is None
    assert settings.set_privacy(send_crash_reports=True, host_agent_port=9000, proxy_mode="none") is None
    assert settings.set_logging(log_folder=str(tmp_path), max_file_mb=2, log_usb_traffic=True) is None
    assert settings.set_theme("light") is None
    assert settings.set_developer_mode(True) is None
    assert settings.reset_displays() is None
    assert settings.reset_privacy() is None
    assert settings.reset_logging() is None
    kept = AppSettings(path)
    assert kept.default_backlight == 80
    assert kept.sleep_behavior == "clock"
    assert kept.send_crash_reports is False
    assert kept.host_agent_port == 47206
    assert kept.proxy_mode == "system"
    assert kept.logging_level == "INFO"
    assert kept.max_file_mb == 10
    assert kept.log_usb_traffic is False
    assert kept.log_folder == "logs"
    assert kept.theme == "light"
    assert kept.developer_mode is True
    apply_level("INFO")


def test_cache_clear_and_secret_removal_stay_inside_the_app(tmp_path) -> None:
    folder = tmp_path / "cache"
    folder.mkdir()
    (folder / "blob.bin").write_bytes(b"12345")
    outside = tmp_path / "keep.txt"
    outside.write_text("stay", encoding="utf-8")
    assert cache_size(folder) == 5
    assert cache_button_caption(folder) == "CLEAR CACHE · 0 MB"
    assert clear_cache(folder) == 5
    assert not (folder / "blob.bin").exists()
    assert folder.is_dir()
    assert outside.read_text(encoding="utf-8") == "stay"
    assert cache_size(tmp_path / "missing") == 0

    settings = AppSettings(tmp_path / "settings.json")
    assert secrets_caption(settings.access_token) == "NONE STORED"
    assert settings.set_developer(access_token="secret-token") is None
    assert secrets_caption(settings.access_token) == "1 ACCESS TOKEN"
    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), lambda: [])
    studio = Studio(desk, settings, log_path=tmp_path / "missing.log")
    assert studio.clear_stored_secrets() is None
    assert settings.access_token == ""
    assert AppSettings(tmp_path / "settings.json").access_token == ""
    assert settings.theme == "dark"
