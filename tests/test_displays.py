"""Naming and saving panels does not need USB hardware or a second panel."""

from types import SimpleNamespace

from ax206_dashboard.ax206 import list_attached_panels, matching_device
from ax206_dashboard.catalog import DisplayDesk, DisplayStore, SavedDisplay
from ax206_dashboard.panels import (
    panel_key,
    sighting_from_device,
    sightings_from_devices,
    suggested_name,
)


def _device(**overrides):
    values = {
        "serial_number": "",
        "bus": 2,
        "address": 12,
        "port_numbers": (8, 4),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_port_is_the_key_when_two_panels_share_a_serial() -> None:
    seen = sighting_from_device(_device(serial_number="20201115", address=99, bcdDevice=0x0210))
    assert seen.key == "port:2:8.4"
    assert seen.serial == "20201115"
    assert seen.location == "bus 2 port 8.4 address 99"
    assert seen.firmware == "2.10"
    assert panel_key("20201115", "9", "1") == "port:9:1"
    assert panel_key("20201115", "", "") == "serial:20201115"
    other = sighting_from_device(_device(serial_number="20201115", port_numbers=(8, 1)))
    assert suggested_name(seen, [seen, other]) == "port 8.4"
    assert suggested_name(seen, [seen]) == "20201115"
    assert other.firmware is None


def test_a_panel_without_a_serial_uses_the_bus_and_port() -> None:
    seen = sighting_from_device(_device(serial_number="", port_numbers=(8, 1), address=3))
    assert seen.key == "port:2:8.1"
    assert "address 3" in seen.location


def test_a_panel_with_no_port_and_no_serial_cannot_be_saved() -> None:
    class Silent:
        bus = 1
        address = 2
        port_numbers = ()
        port_number = 0

        @property
        def serial_number(self):
            raise RuntimeError("descriptor")

    seen = sighting_from_device(Silent())
    assert seen.key == ""
    assert seen.serial == ""


def test_a_key_selects_that_panel() -> None:
    left = _device(serial_number="", port_numbers=(8, 1), address=11)
    right = _device(serial_number="20201115", port_numbers=(8, 4), address=12)
    assert matching_device([right, left], "port:2:8.1") is left
    assert matching_device([right, left], "port:9:9") is None


def test_list_reads_then_releases_each_device() -> None:
    device = _device(serial_number="20201115")
    released: list[object] = []
    rows = list_attached_panels(
        find=lambda: [device],
        dispose=lambda devices: released.extend(devices),
    )
    assert [row.key for row in rows] == ["port:2:8.4"]
    assert released == [device]


def test_sightings_are_ordered_by_key() -> None:
    rows = sightings_from_devices(
        [
            _device(serial_number="", port_numbers=(8, 1)),
            _device(serial_number="20201115"),
        ]
    )
    assert [row.key for row in rows] == ["port:2:8.1", "port:2:8.4"]


def test_add_persists_and_reload_marks_presence(tmp_path) -> None:
    path = tmp_path / "displays.json"
    desk = DisplayDesk(DisplayStore(path), _scan)
    desk.rescan()
    assert desk.add("port:2:8.4", "Right") is None
    assert desk.add("port:2:8.1", "Left") is None

    again = DisplayDesk(
        DisplayStore(path),
        lambda: [row for row in _scan() if row.serial == "20201115"],
    )
    again.rescan()
    assert again.saved_rows() == [
        ("Right", "port:2:8.4", True),
        ("Left", "port:2:8.1", False),
    ]
    assert "port:2:8.4" in path.read_text(encoding="utf-8")


def test_add_rejects_a_duplicate_a_missing_panel_and_an_unstable_one(tmp_path) -> None:
    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), _scan)
    desk.rescan()
    assert desk.add("port:2:8.4", "Right") is None
    assert desk.add("port:2:8.4", "Other") == "That panel is already saved."
    assert desk.add("port:2:8.1", "Right") == "Right is already saved."
    assert desk.add("serial:missing", "Ghost") == "Scan again, then add the panel."
    assert desk.add("", "Nope") == (
        "This panel has no serial and no USB port, so it cannot be saved."
    )
    assert desk.add("port:2:8.1", "  ") == "Enter a name."


def test_remove_forgets_the_name(tmp_path) -> None:
    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), _scan)
    desk.rescan()
    desk.add("port:2:8.4", "Right")
    assert desk.remove("Right") is None
    assert desk.saved_rows() == []
    assert desk.remove("Right") == "Select a saved display."


def test_a_failed_scan_keeps_the_saved_names(tmp_path) -> None:
    path = tmp_path / "displays.json"
    desk = DisplayDesk(DisplayStore(path), _scan)
    desk.rescan()
    desk.add("port:2:8.4", "Right")

    def boom():
        raise RuntimeError("no backend")

    failed = DisplayDesk(DisplayStore(path), boom)
    failed.rescan()
    assert failed.attached == []
    assert failed.saved_rows() == [("Right", "port:2:8.4", False)]
    assert failed.status_text() == "no backend"


def test_a_corrupt_file_is_not_replaced(tmp_path) -> None:
    path = tmp_path / "displays.json"
    path.write_text("{", encoding="utf-8")
    desk = DisplayDesk(DisplayStore(path), _scan)
    desk.rescan()
    assert desk.add("serial:20201115", "Right") is not None
    assert path.read_text(encoding="utf-8") == "{"


def test_color_is_sent_only_to_the_named_panel(tmp_path) -> None:
    path = tmp_path / "displays.json"
    desk = DisplayDesk(DisplayStore(path), _scan)
    desk.rescan()
    desk.add("port:2:8.4", "Right")
    desk.add("port:2:8.1", "Left")
    painted: list[str] = []

    def paint(key: str, red: int, green: int, blue: int) -> None:
        painted.append(key)
        assert (red, green, blue) == (255, 0, 0)

    assert desk.apply_color("Right", (255, 0, 0), paint) is None
    assert painted == ["port:2:8.4"]
    reloaded = DisplayStore(path)
    assert reloaded.displays[0].color == (255, 0, 0)
    assert reloaded.displays[1].color is None


def test_an_absent_panel_is_not_painted(tmp_path) -> None:
    desk = DisplayDesk(
        DisplayStore(tmp_path / "displays.json"),
        lambda: [row for row in _scan() if row.key == "port:2:8.4"],
    )
    desk.rescan()
    desk.add("port:2:8.4", "Right")
    desk.attached = []
    desk.store.displays.append(SavedDisplay("Left", "port:2:8.1"))
    painted: list[str] = []
    message = desk.apply_color("Left", (0, 0, 0), lambda *args: painted.append("x"))
    assert message == "Left is not attached."
    assert painted == []


def _clear_window(root) -> None:
    for child in list(root.winfo_children()):
        child.destroy()


def test_window_can_scan_add_and_remove(tmp_path, tk_root) -> None:
    from ax206_dashboard.ui import DisplayWindow

    _clear_window(tk_root)
    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), _scan)
    window = DisplayWindow(tk_root, desk)
    assert window.attached.size() == 2
    window.attached.selection_set(1)
    window.on_pick()
    assert window.name.get() == "20201115"
    window.name.delete(0, "end")
    window.name.insert(0, "Right")
    window.on_add()
    assert window.saved.get(0).startswith("Right — present")
    window.saved.selection_set(0)
    window.on_remove()
    assert window.saved.size() == 0


def test_main_window_shows_each_display_and_paints_from_the_palette(tmp_path, tk_root) -> None:
    from ax206_dashboard.ui import PALETTE, Dashboard

    _clear_window(tk_root)
    painted: list[tuple] = []
    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), _scan)
    desk.rescan()
    desk.add("port:2:8.4", "Right")
    desk.add("port:2:8.1", "Left")
    window = Dashboard(
        tk_root,
        desk,
        lambda key, red, green, blue: painted.append((key, red, green, blue)),
    )
    assert window._previews["Right"].itemcget(1, "text") == "No color yet"
    red = next(rgb for label, rgb in PALETTE if label == "Red")
    window.apply("Right", red)
    assert painted == [("port:2:8.4", 255, 0, 0)]
    assert window.preview_fill("Right") == "#ff0000"
    assert window.palette_state("Right") == "normal"
    window.open_displays()
    assert window.displays_window is not None
    assert window.displays_window.winfo_exists()
    assert window.displays_window.title() == "Displays"
    window.open_displays()
    toplevels = [
        child for child in tk_root.winfo_children() if child.winfo_class() == "Toplevel"
    ]
    assert toplevels == [window.displays_window]


def test_settings_menu_saves_the_logging_level(tmp_path, tk_root) -> None:
    import logging

    from ax206_dashboard.log import apply_level
    from ax206_dashboard.settings import AppSettings
    from ax206_dashboard.ui import Dashboard

    _clear_window(tk_root)
    settings = AppSettings(tmp_path / "settings.json")
    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), _scan)
    window = Dashboard(tk_root, desk, lambda *_args: None, settings)
    try:
        window._level_menu.invoke(0)
        assert window.settings.logging_level == "DEBUG"
        assert AppSettings(tmp_path / "settings.json").logging_level == "DEBUG"
        assert logging.getLogger("ax206_dashboard").level == logging.WARNING
        assert window.status.cget("text") == "Logging level DEBUG"
    finally:
        apply_level("INFO")


def test_desktop_studio_lists_panels_and_paints_one(tmp_path, tk_root) -> None:
    from ax206_dashboard.settings import AppSettings
    from ax206_dashboard.shell import StudioWindow
    from ax206_dashboard.studio import Studio

    _clear_window(tk_root)
    painted: list[tuple] = []
    desk = DisplayDesk(DisplayStore(tmp_path / "displays.json"), _scan)
    desk.rescan()
    desk.add("port:2:8.4", "Right")
    desk.add("port:2:8.1", "Left")
    studio = Studio(
        desk,
        AppSettings(tmp_path / "settings.json"),
        paint=lambda key, red, green, blue: painted.append((key, red, green, blue)),
        log_path=tmp_path / "missing.log",
        identify_pause=0,
    )
    studio.scan()
    window = StudioWindow(tk_root, studio)
    assert window.board.grid_columnconfigure(0)["weight"] == 1
    assert window.board.grid_columnconfigure(1)["weight"] == 1
    assert not window.mosaic_panel.winfo_manager()
    assert not window.merge.winfo_manager()
    assert window.log_panel.grid_info()["column"] == 0
    assert window.log_panel.grid_info()["columnspan"] == 2
    from ax206_dashboard.shell import _preview_height, opening_size

    wide, tall = opening_size(2, 1920, 1600)
    assert (wide, tall) == (1330, 1365)
    narrow, short = opening_size(2, 1280, 800)
    assert narrow <= 1280 - 16
    assert short <= 800 - 48

    shared = _preview_height(1400, 2)
    assert _preview_height(1400, 2) == shared
    for preview in window._screens:
        preview.use_height(shared)
    assert {preview._frame_height for preview in window._screens} == {shared}
    preview = window._screens[0]
    preview.paint_for_test(240, 160)
    assert preview.find_withtag("screen")
    assert preview.find_withtag("text")
    assert window.online.cget("text") == "2 / 2"
    assert window.root.title() == "AX206 Dashboard Studio"
    window.target_name.set("Right")
    window._paint_target("ff0000")
    tk_root.update()
    assert painted == [("port:2:8.4", 255, 0, 0)]
    window.theme_choice.set("light")
    window._save_theme()
    tk_root.update()
    assert window.root.cget("bg") == "#eceee9"
    window.show("settings")
    assert window.level.get() == "INFO"
    assert window.settings_page.logging_mark.cget("text") == "INFO"
    assert window.settings_page.verbose_banner.winfo_manager() == ""
    window._toggle_developer()
    tk_root.update()
    assert window.studio.settings.developer_mode is True
    assert window.level.get() == "DEBUG"
    assert window.settings_page.logging_mark.cget("text") == "DEBUG"
    assert window.settings_page.verbose_banner.winfo_manager() == "grid"
    assert window.developer_state.cget("text") == "ON"
    assert window.settings_page.developer_badge.winfo_manager() == "pack"
    assert window.settings_page.developer_mark.cget("text") == "ENABLED"
    assert "SAVED AUTOMATICALLY" in window.settings_page.config_line.cget("text")
    assert window.settings_page.section == "appearance"
    assert window.settings_page.theme_buttons["light"].cget("bg") == window.p.text1
    window.settings_page.set_query("density")
    tk_root.update()
    assert window.settings_page.density_radios[0].master.winfo_manager() == "grid"
    assert window.settings_page.checks[0].winfo_manager() == ""
    window.settings_page.set_query("usb")
    tk_root.update()
    assert window.settings_page.section == "displays"
    assert window.settings_page.default_backlight.get() == 80
    assert window.settings_page.frame_rate_cap.get() == 10
    assert window.settings_page.dim_after_minutes.get() == 15
    assert window.settings_page.sleep_behavior.get() == "clock"
    assert window.settings_page.display_checks[0].state.cget("text") == "ON"
    assert window.settings_page.display_checks[1].state.cget("text") == "OFF"
    assert window.settings_page.display_checks[2].state.cget("text") == "ON"
    assert "still sent" in window.settings_page._rows["displays"][-1][0].cget("text")
    window.settings_page.set_query("beta")
    tk_root.update()
    assert window.settings_page.section == "general"
    assert window.settings_page.channel_block.winfo_manager() == "grid"
    assert window.settings_page.tray_row.winfo_manager() == ""
    assert "AX206 STUDIO" in window.settings_page.library_field.label.cget("text")
    assert window.settings_page.general_checks[0].state.cget("text") == "ON"
    window.studio.set_general(update_channel="beta", start_with_os=False)
    window._reset_general()
    tk_root.update()
    assert window.studio.settings.update_channel == "stable"
    assert window.studio.settings.start_with_os is True
    assert window.studio.settings.theme == "light"
    assert window.studio.settings.developer_mode is True
    assert window.settings_page.update_channel.get() == "stable"
    window.settings_page.set_query("licence")
    tk_root.update()
    assert window.settings_page.section == "about"
    assert window.settings_page.about_actions.winfo_manager() == "grid"
    assert window.settings_page.about_values["version"].master.winfo_manager() == ""
    assert window.settings_page.about_values["version"].cget("text").endswith("STABLE")
    assert window.settings_page.about_values["host_agent"].cget("text") == "NOT RUNNING"
    assert window.settings_page.about_values["sensor_provider"].cget("text") == "NOT CONNECTED"
    assert window.settings_page.about_values["usb_driver"].cget("text").startswith("LIBUSB")
    window._check_for_updates()
    tk_root.update()
    assert "not available" in window.status.cget("text").lower()
    window._refresh_about()
    tk_root.update()
    assert window.studio.settings.update_channel == "stable"
    assert window.studio.settings.theme == "light"
    window.settings_page.set_query("firmware")
    tk_root.update()
    assert window.settings_page.section == "developer"
    assert "47207" in window.settings_page.endpoint.cget("text")
    assert window.settings_page.virtual_displays.get() == 2
    assert window.settings_page.reflash.cget("state") == "normal"
    before = list(painted)
    window._reflash_firmware()
    tk_root.update()
    assert painted == before
    assert "not available" in window.status.cget("text").lower()
    window._toggle_developer()
    tk_root.update()
    assert window.studio.settings.developer_mode is False
    assert window.settings_page.reflash.cget("state") == "disabled"
    assert window.settings_page.developer_badge.winfo_manager() == ""
    window._toggle_developer()
    tk_root.update()
    assert window.studio.settings.developer_mode is True
    window.settings_page.set_query("crash")
    tk_root.update()
    assert window.settings_page.section == "privacy"
    assert window.settings_page.privacy_checks[0].state.cget("text") == "ON"
    assert window.settings_page.privacy_checks[1].state.cget("text") == "OFF"
    assert window.settings_page.privacy_checks[2].state.cget("text") == "OFF"
    assert window.settings_page.port_field.entry.get() == "47206"
    assert window.settings_page.secrets_line.cget("text") == "NONE STORED"
    assert "0 MB" in window.settings_page.clear_cache.cget("text")
    window._remove_secrets()
    tk_root.update()
    assert "no secrets" in window.status.cget("text").lower()
    assert window.studio.settings.access_token == ""
    window.settings_page.set_query("trace")
    tk_root.update()
    assert window.settings_page.section == "logging"
    assert "NO LOG YET" in window.settings_page.tail.get("1.0", "end")
    window.studio.set_displays(default_backlight=0, sleep_behavior="off")
    window.studio.set_privacy(send_crash_reports=True, host_agent_port=8080)
    window.studio.set_logging(max_file_mb=4, keep_days=3, log_usb_traffic=True)
    window._reset_displays()
    window._reset_privacy()
    window._reset_logging()
    tk_root.update()
    assert window.studio.settings.default_backlight == 80
    assert window.studio.settings.sleep_behavior == "clock"
    assert window.studio.settings.send_crash_reports is False
    assert window.studio.settings.host_agent_port == 47206
    assert window.studio.settings.max_file_mb == 10
    assert window.studio.settings.log_usb_traffic is False
    assert window.studio.settings.logging_level == "INFO"
    assert window.studio.settings.developer_mode is True
    assert window.studio.settings.theme == "light"
    window._reset_appearance()
    tk_root.update()
    assert window.studio.settings.theme == "dark"
    assert window.studio.settings.developer_mode is True


def _scan():
    return sightings_from_devices(
        [
            _device(serial_number="20201115", port_numbers=(8, 4)),
            _device(serial_number="", port_numbers=(8, 1), address=4),
        ]
    )
