"""The studio lists real panels and paints only the one that was named."""

from ax206_dashboard.catalog import DisplayDesk, DisplayStore
from ax206_dashboard.settings import AppSettings
from ax206_dashboard.studio import Studio
from tests.test_displays import _scan


def test_snapshot_splits_saved_panels_from_new_ones(tmp_path) -> None:
    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), _scan)
    desk.rescan()
    desk.add("port:2:8.4", "Right")
    studio = Studio(desk, AppSettings(None), log_path=tmp_path / "missing.log")
    studio.scan()
    data = studio.snapshot()
    assert data["online"] == 1
    assert data["known"] == 1
    assert data["displays"][0]["name"] == "Right"
    assert data["displays"][0]["present"] is True
    assert data["discovered"][0]["key"] == "port:2:8.1"


def test_paint_and_mosaic_use_the_saved_names(tmp_path) -> None:
    from ax206_dashboard.mosaic import MosaicArrangement

    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), _scan)
    settings = AppSettings(tmp_path / "settings.json")
    painted: list[tuple] = []
    studio = Studio(
        desk,
        settings,
        paint=lambda key, red, green, blue: painted.append((key, red, green, blue)),
        log_path=tmp_path / "missing.log",
        identify_pause=0,
    )
    studio.scan()
    assert studio.add("port:2:8.4", "Right") is None
    assert studio.add("port:2:8.1", "Left") is None
    assert studio.paint_display("Right", "ff0000") is None
    assert painted == [("port:2:8.4", 255, 0, 0)]
    assert studio.select("Right", True) is None
    assert studio.select("Left", True) is None
    assert studio.save_mosaic("DESK-WALL") is None
    assert settings.mosaics[0]["displays"] == ["Right", "Left"]
    legacy = MosaicArrangement.from_record(settings.mosaics[0])
    assert legacy.slots == ("Right", "Left")
    assert legacy.size == (960, 320)
    assert legacy.tile_box(1) == (480, 0, 960, 320)
    shown: list[tuple[str, bytes]] = []
    studio.show = lambda key, pixels: shown.append((key, pixels))
    assert studio.set_alias("Left", "Desk") is None
    assert studio.identify("Left") is None
    assert shown[0][0] == "port:2:8.1"
    assert studio.desk.store.displays[1].plate is True
    assert studio.desk.store.displays[1].alias == "Desk"
