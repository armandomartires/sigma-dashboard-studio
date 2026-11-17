"""Developer settings are stored. Reset does not touch appearance or mosaics."""

import json
import zipfile

from ax206_dashboard.catalog import DisplayDesk, DisplayStore
from ax206_dashboard.log import apply_level
from ax206_dashboard.settings import AppSettings
from ax206_dashboard.studio import Studio


def test_developer_round_trip_reset_and_diagnostic(tmp_path) -> None:
    path = tmp_path / "settings.json"
    settings = AppSettings(path)
    assert settings.developer_mode is False
    assert settings.show_fps is True
    assert settings.highlight_redraw is False
    assert settings.virtual_displays == 2
    assert settings.automation_api is True
    assert settings.access_token == ""
    assert settings.set_appearance(theme="light") is None
    settings.save_mosaics([{"name": "DESK"}])
    assert settings.set_developer_mode(True) is None
    assert settings.set_developer(
        show_fps=False,
        experimental=True,
        virtual_displays=0,
        automation_api=False,
        access_token="secret-token",
    ) is None
    again = AppSettings(path)
    assert again.show_fps is False
    assert again.experimental is True
    assert again.virtual_displays == 0
    assert again.access_token == "secret-token"
    assert again.developer_mode is True
    assert settings.set_developer(virtual_displays=9) == "virtual displays must be from 0 to 8"
    assert settings.set_developer(virtual_displays=True) == "virtual displays must be from 0 to 8"
    assert settings.virtual_displays == 0
    assert settings.reset_developer() is None
    kept = AppSettings(path)
    assert kept.developer_mode is False
    assert kept.effective_level() == "WARNING"
    assert kept.logging_level == "DEBUG"
    assert kept.show_fps is True
    assert kept.experimental is False
    assert kept.virtual_displays == 2
    assert kept.access_token == ""
    assert kept.theme == "light"
    assert kept.mosaics == [{"name": "DESK"}]

    log_path = tmp_path / "app.log"
    log_path.write_text("hello log\n", encoding="utf-8")
    settings.set_developer(access_token="secret-token")
    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), lambda: [])
    studio = Studio(desk, settings, log_path=log_path)
    bundle = tmp_path / "out" / "bundle.zip"
    assert studio.export_diagnostic(bundle) is None
    with zipfile.ZipFile(bundle) as archive:
        assert "hello log" in archive.read("ax206-dashboard.log").decode()
        saved = json.loads(archive.read("settings.json"))
    assert saved["access_token"] == ""
    assert "secret-token" not in bundle.read_bytes().decode("utf-8", errors="replace")
    apply_level("INFO")
