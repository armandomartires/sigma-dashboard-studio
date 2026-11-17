"""Night ops and Daylight follow the SIGMAorbital 4.3.0 tokens."""

from ax206_dashboard.settings import AppSettings
from ax206_dashboard.theme import CONTRAST, DAYLIGHT, NIGHT, palette_for


def test_each_theme_uses_a_colour_once() -> None:
    for palette in (NIGHT, DAYLIGHT, CONTRAST):
        values = list(palette.pairs().values())
        assert len(values) == len(set(values))


def test_dark_is_night_ops_and_light_is_daylight() -> None:
    assert palette_for("dark").bg == NIGHT.bg == "#0e1013"
    assert palette_for("light").text1 == DAYLIGHT.text1 == "#101215"
    assert palette_for("light").cyan == "#00708a"


def test_system_follows_the_windows_app_theme() -> None:
    assert palette_for("system", system_is_light=True).name == "light"
    assert palette_for("system", system_is_light=False).name == "dark"
    assert palette_for("system", system_is_light=True, high_contrast=True).name == "contrast"
    assert palette_for("contrast").bg == CONTRAST.bg


def test_theme_is_saved_and_reloaded(tmp_path) -> None:
    path = tmp_path / "settings.json"
    settings = AppSettings(path)
    assert settings.theme == "dark"
    assert settings.set_theme("light") is None
    assert AppSettings(path).theme == "light"
    assert settings.set_theme("paper") == "theme must be light, dark, system, or contrast"


def test_appearance_round_trip_and_reset(tmp_path) -> None:
    path = tmp_path / "settings.json"
    settings = AppSettings(path)
    settings.save_mosaics([{"name": "DESK"}])
    assert settings.set_developer_mode(True) is None
    assert settings.set_appearance(
        density="compact",
        units="imperial",
        time_format="12",
        reduce_motion=True,
        show_canvas_grid=False,
        mark_example_data=False,
        theme="contrast",
    ) is None
    again = AppSettings(path)
    assert again.density == "compact"
    assert again.units == "imperial"
    assert again.time_format == "12"
    assert again.reduce_motion is True
    assert again.show_canvas_grid is False
    assert again.mark_example_data is False
    assert again.theme == "contrast"
    assert again.developer_mode is True
    assert settings.reset_appearance() is None
    kept = AppSettings(path)
    assert kept.theme == "dark"
    assert kept.density == "comfortable"
    assert kept.reduce_motion is False
    assert kept.show_canvas_grid is True
    assert kept.developer_mode is True
    assert kept.mosaics == [{"name": "DESK"}]
    assert settings.set_appearance(language="fr") == "language must be en"
    exported = tmp_path / "out" / "settings.json"
    assert settings.export_to(exported) is None
    settings.set_appearance(units="imperial")
    assert settings.import_from(exported) is None
    assert settings.units == "metric"
    assert settings.import_from(tmp_path / "missing.json") is not None


def test_general_round_trip_and_reset(tmp_path) -> None:
    from pathlib import Path

    from ax206_dashboard.settings import default_library_folder, library_caption

    path = tmp_path / "settings.json"
    settings = AppSettings(path)
    assert settings.start_with_os is True
    assert settings.update_channel == "stable"
    assert settings.library_folder == default_library_folder()
    assert library_caption(settings.library_folder) == str(Path("DOCUMENTS") / "AX206 STUDIO")
    assert settings.set_appearance(density="compact", theme="light") is None
    settings.save_mosaics([{"name": "DESK"}])
    folder = tmp_path / "kits"
    assert settings.set_general(
        start_with_os=False,
        start_minimized=False,
        keep_in_tray=False,
        restore_dashboards=False,
        download_updates=False,
        update_channel="beta",
        library_folder=str(folder),
    ) is None
    again = AppSettings(path)
    assert again.update_channel == "beta"
    assert again.start_minimized is False
    assert again.keep_in_tray is False
    assert again.restore_dashboards is False
    assert again.download_updates is False
    assert Path(again.library_folder) == folder
    assert again.density == "compact"
    assert again.mosaics == [{"name": "DESK"}]
    assert settings.set_general(update_channel="canary") == "update channel must be stable or beta"
    assert settings.set_general(library_folder="  ") == "library folder must be a path"
    assert settings.set_general(start_with_os="yes") == "start_with_os must be true or false"
    assert settings.update_channel == "beta"
    broken = tmp_path / "broken.json"
    broken.write_text(path.read_text(encoding="utf-8").replace('"beta"', '"canary"'), encoding="utf-8")
    assert settings.import_from(broken) == "update channel must be stable or beta"
    assert settings.update_channel == "beta"
    assert settings.reset_general() is None
    kept = AppSettings(path)
    assert kept.update_channel == "stable"
    assert kept.start_with_os is True
    assert kept.library_folder == default_library_folder()
    assert kept.density == "compact"
    assert kept.theme == "light"
    assert kept.mosaics == [{"name": "DESK"}]
    bare = tmp_path / "bare.json"
    bare.write_text('{"logging_level": "WARNING", "developer_mode": false}\n', encoding="utf-8")
    loaded = AppSettings(bare)
    assert loaded.restore_dashboards is True
    assert loaded.update_channel == "stable"
    assert loaded.theme == "dark"
