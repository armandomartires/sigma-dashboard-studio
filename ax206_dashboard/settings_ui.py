"""Settings shell. Every section in the settings mockups is built."""

from __future__ import annotations

import tkinter as tk

from ax206_dashboard.about import about_facts
from ax206_dashboard.settings import (
    AUTOMATION_ENDPOINT,
    cache_button_caption,
    default_cache_folder,
    library_caption,
    log_folder_caption,
    secrets_caption,
)

DATA = ("Share Tech Mono", 9)
NAV = ("Rajdhani", 12, "bold")
HEAD = ("Rajdhani", 16, "bold")
SECTION = ("Rajdhani", 13, "bold")

SEARCH_HINT = "LOG, THEME, USB…"
THEMES = (
    ("system", "AUTO"),
    ("dark", "NIGHT OPS"),
    ("light", "DAYLIGHT"),
    ("contrast", "HIGH CONTRAST"),
)
LANGUAGES = (("en", "ENGLISH"),)
UNITS = (
    ("metric", "METRIC  ·  °C, KM/H"),
    ("imperial", "IMPERIAL  ·  °F, MPH"),
)
TIMES = (
    ("24", "24-HOUR  ·  14:32"),
    ("12", "12-HOUR  ·  2:32 PM"),
)
LOG_CHOICES = (
    ("ERROR", "ERROR", "FAILURES ONLY"),
    ("WARNING", "WARN", "FAILURES AND ANYTHING DEGRADED"),
    ("INFO", "INFO", "DEFAULT · CONNECTIONS, PUSHES, POLLS"),
    ("DEBUG", "DEBUG", "SENSOR READS AND RENDER TIMINGS"),
    ("TRACE", "TRACE", "EVERYTHING, INCLUDING USB TRANSFERS"),
)
SLEEP_OPTIONS = (
    ("clock", "SHOW CLOCK ONLY"),
    ("off", "TURN OFF"),
    ("keep", "KEEP CURRENT DASHBOARD"),
)
PROXY_OPTIONS = (
    ("system", "USE SYSTEM PROXY"),
    ("none", "NO PROXY"),
    ("manual", "MANUAL PROXY"),
)
SECTIONS = (
    ("appearance", "APPEARANCE", "01", "appearance", "moon"),
    ("general", "GENERAL", "02", "general", "gear"),
    ("displays", "DISPLAYS & USB", "03", "displays usb display", "screen"),
    ("privacy", "DATA & PRIVACY", "04", "privacy data", "shield"),
    ("logging", "LOGGING", "05", "logging log", "bars"),
    ("developer", "DEVELOPER", "06", "developer", "code"),
    ("about", "ABOUT", "07", "about", "info"),
)


class SettingsPage:
    def __init__(self, parent: tk.Frame, shell) -> None:
        from ax206_dashboard.shell import BracketPanel

        self.shell = shell
        self.p = shell.p
        self.section = "appearance"
        self._placeholder = True
        self._rows: dict[str, list[tuple[tk.Widget, tuple[str, ...]]]] = {}
        self._nav: dict[str, tuple] = {}
        self._frames: dict[str, tk.Frame] = {}
        self._empty: dict[str, tk.Label] = {}
        self.BracketPanel = BracketPanel

        page = parent
        top = tk.Frame(page, bg=self.p.bg)
        top.pack(fill="x", padx=24, pady=(16, 8))
        titles = tk.Frame(top, bg=self.p.bg)
        titles.pack(side="left", fill="x", expand=True)
        path = shell.studio.settings.path
        config = "SAVED AUTOMATICALLY" if path is None else f"SAVED AUTOMATICALLY  ·  CONFIG IN {path}"
        self.config_line = tk.Label(titles, text=config.upper(), bg=self.p.bg, fg=self.p.text3, font=DATA)
        self.config_line.pack(anchor="w")
        tk.Label(titles, text="SETTINGS", bg=self.p.bg, fg=self.p.text1, font=HEAD).pack(anchor="w")

        tools = tk.Frame(top, bg=self.p.bg)
        tools.pack(side="right")
        tk.Label(tools, text="FIND A SETTING", bg=self.p.bg, fg=self.p.text3, font=DATA).grid(row=0, column=0, sticky="w")
        self.search = tk.Entry(
            tools,
            width=22,
            bg=self.p.void,
            fg=self.p.text3,
            insertbackground=self.p.text1,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.p.line,
            highlightcolor=self.p.line,
            font=DATA,
        )
        self.search.grid(row=1, column=0, sticky="ew", ipady=6, pady=(4, 0))
        self.search.insert(0, SEARCH_HINT)
        self.search.bind("<FocusIn>", self._focus_search)
        self.search.bind("<FocusOut>", self._blur_search)
        self.search.bind("<KeyRelease>", lambda _event: self.apply_search())
        shell._button(tools, "↑  IMPORT", shell._import_settings).grid(row=1, column=1, padx=(8, 0), pady=(4, 0))
        shell._button(tools, "↓  EXPORT", shell._export_settings).grid(row=1, column=2, padx=(8, 0), pady=(4, 0))

        body = tk.Frame(page, bg=self.p.bg)
        body.pack(fill="both", expand=True, padx=24, pady=(8, 16))
        nav_card = tk.Frame(
            body,
            bg=self.p.surface,
            highlightthickness=1,
            highlightbackground=self.p.line,
            highlightcolor=self.p.line,
        )
        nav_card.pack(side="left", anchor="n")
        self.nav_card = nav_card
        self.developer_badge = None
        for key, label, _number, _words, icon in SECTIONS:
            row = tk.Frame(nav_card, bg=self.p.surface, width=228, height=40)
            row.pack(fill="x")
            row.pack_propagate(False)
            edge = tk.Frame(row, bg=self.p.surface, width=2)
            edge.pack(side="left", fill="y")
            icon_box = tk.Canvas(row, width=16, height=16, bg=self.p.surface, highlightthickness=0, bd=0)
            icon_box.pack(side="left", padx=(12, 8))
            button = tk.Button(
                row,
                text=label,
                command=lambda name=key: self.show_section(name),
                bg=self.p.surface,
                fg=self.p.text2,
                activebackground=self.p.raised,
                activeforeground=self.p.text1,
                relief="flat",
                borderwidth=0,
                highlightthickness=0,
                anchor="w",
                font=DATA,
            )
            if key == "developer":
                self.developer_badge = tk.Label(row, text="▲ ON", bg=self.p.surface, fg=self.p.amber, font=DATA)
                self.developer_badge.pack(side="right", padx=(0, 8))
            button.pack(side="left", fill="both", expand=True)
            self._nav[key] = (row, edge, icon_box, button, icon)

        self.content = tk.Frame(body, bg=self.p.bg)
        self.content.pack(side="left", fill="both", expand=True, padx=(16, 0))
        self.channel_radios = []
        self.general_checks = []
        self.library_field = None
        self.log_folder_field = None
        self.sliders = []
        self.range_sliders = []
        self.logging_radios = []
        self.display_checks = ()
        self.privacy_checks = ()
        self.logging_checks = ()
        self._build_appearance()
        self._build_general()
        self._build_displays()
        self._build_privacy()
        self._build_logging()
        self._build_developer()
        self._build_about()
        for key, label, number, _words, _icon in SECTIONS:
            if key not in self._frames:
                self._build_placeholder(key, label, number)
        self.show_section("appearance")

    def show_section(self, key: str) -> None:
        self.section = key
        self._frames[key].tkraise()
        self._filter(honor_query=False)
        self._paint_nav()

    def fill(self, data: dict) -> None:
        self.theme_choice.set(data["theme"])
        self.density.set(data["density"])
        self.language.set(data["language"])
        self.units.set(data["units"])
        self.time_format.set(data["time_format"])
        self.reduce_motion.set(bool(data["reduce_motion"]))
        self.show_canvas_grid.set(bool(data["show_canvas_grid"]))
        self.mark_example_data.set(bool(data["mark_example_data"]))
        self.start_with_os.set(bool(data["start_with_os"]))
        self.start_minimized.set(bool(data["start_minimized"]))
        self.keep_in_tray.set(bool(data["keep_in_tray"]))
        self.restore_dashboards.set(bool(data["restore_dashboards"]))
        self.download_updates.set(bool(data["download_updates"]))
        self.update_channel.set(data["update_channel"])
        if self.library_field is not None:
            self.library_field.set_text(library_caption(data["library_folder"]))
        if self.level.get() != data["logging_level"]:
            self.level.set(data["logging_level"])
        self.max_file_mb.set(int(data["max_file_mb"]))
        self.keep_days.set(int(data["keep_days"]))
        self.log_usb_traffic.set(bool(data["log_usb_traffic"]))
        if self.log_folder_field is not None:
            self.log_folder_field.set_text(log_folder_caption(data["log_folder"]))
        self.default_backlight.set(int(data["default_backlight"]))
        self.frame_rate_cap.set(int(data["frame_rate_cap"]))
        self.dim_after_minutes.set(int(data["dim_after_minutes"]))
        self.sleep_behavior.set(data["sleep_behavior"])
        self.reconnect_displays.set(bool(data["reconnect_displays"]))
        self.night_schedule.set(bool(data["night_schedule"]))
        self.changed_frames_only.set(bool(data["changed_frames_only"]))
        self.allow_remote_sources.set(bool(data["allow_remote_sources"]))
        self.send_usage_statistics.set(bool(data["send_usage_statistics"]))
        self.send_crash_reports.set(bool(data["send_crash_reports"]))
        self.proxy_mode.set(data["proxy_mode"])
        self.port_field.set_value(int(data["host_agent_port"]))
        self.secrets_line.configure(text=secrets_caption(data["access_token"]))
        self.clear_cache.configure(text=cache_button_caption(default_cache_folder()))
        on = bool(data["developer_mode"])
        self.developer_mode.set(on)
        self.show_fps.set(bool(data["show_fps"]))
        self.highlight_redraw.set(bool(data["highlight_redraw"]))
        self.widget_bounds.set(bool(data["widget_bounds"]))
        self.code_widgets.set(bool(data["code_widgets"]))
        self.experimental.set(bool(data["experimental"]))
        self.automation_api.set(bool(data["automation_api"]))
        self.virtual_displays.set(int(data["virtual_displays"]))
        self._show_tail(data["log_file"], data["log"])
        self._sync_logging_chrome()
        self._show_about(data["update_channel"])
        self._apply_developer_lock(on)
        self._paint_theme()
        self._paint_choices()
        self._paint_nav()
        for field in self.menus:
            field.sync()
        self._apply_gap()
        self._sync_logging_chrome()

    def apply_palette(self, palette) -> None:
        self.p = palette
        self._paint_theme()
        self._paint_choices()
        self._paint_nav()
        for field in self.menus:
            field.apply_palette(palette)
        for slider in (*self.sliders, *self.range_sliders):
            slider.apply_palette(palette)
        if self.log_folder_field is not None:
            self.log_folder_field.apply_palette(palette)
        self.port_field.apply_palette(palette)
        self._paint_tail()
        self._sync_logging_chrome()
        self._paint_about_icons()

    def set_query(self, text: str) -> None:
        self._placeholder = False
        self.search.configure(fg=self.p.text1)
        self.search.delete(0, "end")
        self.search.insert(0, text)
        self.apply_search()

    def apply_search(self) -> None:
        query = self._query()
        if query and not self._hits(self.section, query):
            for key, _label, _number, _words, _icon in SECTIONS:
                if self._hits(key, query):
                    self.section = key
                    self._frames[key].tkraise()
                    break
        self._filter(honor_query=True)
        self._paint_nav()

    def _query(self) -> str:
        if self._placeholder:
            return ""
        return self.search.get().strip().lower()

    def _focus_search(self, _event=None) -> None:
        if self._placeholder:
            self._placeholder = False
            self.search.delete(0, "end")
            self.search.configure(fg=self.p.text1)

    def _blur_search(self, _event=None) -> None:
        if self.search.get().strip():
            return
        self._placeholder = True
        self.search.delete(0, "end")
        self.search.insert(0, SEARCH_HINT)
        self.search.configure(fg=self.p.text3)
        self.apply_search()

    def _hits(self, key: str, query: str) -> bool:
        title = dict((item[0], item[3]) for item in SECTIONS)[key]
        if query in title:
            return True
        return any(query in word for _widget, words in self._rows.get(key, []) for word in words)

    def _filter(self, *, honor_query: bool) -> None:
        query = self._query() if honor_query else ""
        title = dict((item[0], item[3]) for item in SECTIONS)[self.section]
        title_hit = bool(query) and query in title
        shown = False
        for widget, words in self._rows.get(self.section, []):
            keep = not query or title_hit or any(query in word for word in words)
            if keep:
                widget.grid()
                shown = True
            else:
                widget.grid_remove()
        empty = self._empty.get(self.section)
        if empty is None:
            return
        if query and not shown:
            empty.grid()
        else:
            empty.grid_remove()

    def _paint_nav(self) -> None:
        query = self._query()
        for key, (row, edge, icon, button, kind) in self._nav.items():
            active = key == self.section
            dim = bool(query) and not self._hits(key, query)
            ground = self.p.raised if active else self.p.surface
            ink = self.p.text3 if dim and not active else (self.p.text1 if active else self.p.text2)
            row.configure(bg=ground)
            edge.configure(bg=self.p.text1 if active else ground)
            icon.configure(bg=ground)
            _draw_icon(icon, kind, ink)
            button.configure(bg=ground, fg=ink, activebackground=self.p.raised, activeforeground=self.p.text1)
            if key == "developer" and self.developer_badge is not None:
                if self.shell.studio.settings.developer_mode:
                    if self.developer_badge.winfo_manager() == "":
                        self.developer_badge.pack(side="right", padx=(0, 8))
                    self.developer_badge.configure(bg=ground, fg=self.p.amber)
                elif self.developer_badge.winfo_manager() == "pack":
                    self.developer_badge.pack_forget()

    def _track(self, section: str, widget: tk.Widget, *keywords: str) -> None:
        self._rows.setdefault(section, []).append((widget, tuple(word.lower() for word in keywords)))

    def _gap(self) -> int:
        return 4 if self.shell.studio.settings.density == "compact" else 10

    def _apply_gap(self) -> None:
        gap = self._gap()
        for block in self._spaced:
            block.grid_configure(pady=(gap, 0))

    def _build_appearance(self) -> None:
        frame, panel = self._open_section("appearance", "APPEARANCE", "01")
        body = panel.body
        for column in (0, 1):
            body.columnconfigure(column, weight=1)

        self.theme_choice = tk.StringVar(value=self.shell.studio.settings.theme)
        theme = tk.Frame(
            body,
            bg=self.p.surface,
            highlightthickness=1,
            highlightbackground=self.p.line,
            highlightcolor=self.p.line,
        )
        self.theme_buttons = {}
        for column, (value, label) in enumerate(THEMES):
            button = tk.Button(
                theme,
                text=label,
                command=lambda name=value: self._choose_theme(name),
                relief="flat",
                borderwidth=0,
                highlightthickness=0,
                font=DATA,
                padx=8,
                pady=6,
            )
            button.grid(row=0, column=column, sticky="ew")
            theme.columnconfigure(column, weight=1)
            self.theme_buttons[value] = button
        theme.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        self._track(frame._section, theme, "theme", "auto", "night", "ops", "daylight", "contrast", "high")

        self.theme_help = tk.Label(
            body,
            text=(
                "Night ops is the default. Auto follows the operating system, including its "
                "high-contrast mode. Applies to this app only, not to the dashboards on the displays."
            ),
            bg=self.p.surface,
            fg=self.p.text2,
            font=DATA,
            justify="left",
            anchor="w",
            wraplength=640,
        )
        self.theme_help.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self._track(frame._section, self.theme_help, "theme", "auto", "night", "contrast", "operating", "system")
        theme.bind("<Configure>", lambda event: self.theme_help.configure(wraplength=max(240, event.width)))

        self.density = tk.StringVar(value=self.shell.studio.settings.density)
        density = self._block(body, "DENSITY")
        self.density_radios = [
            RadioChoice(density, self.p, self.density, "comfortable", "COMFORTABLE", "DEFAULT SPACING", self._choose_density),
            RadioChoice(
                density,
                self.p,
                self.density,
                "compact",
                "COMPACT",
                "TIGHTER ROWS AND PANELS; TYPE STAYS THE SAME SIZE",
                self._choose_density,
            ),
        ]
        for radio in self.density_radios:
            radio.pack(anchor="w", pady=(6, 0))
        density.grid(row=3, column=0, sticky="nwe", pady=(16, 0))
        self._track(frame._section, density, "density", "comfortable", "compact", "spacing")

        self.language = tk.StringVar(value=self.shell.studio.settings.language)
        self.units = tk.StringVar(value=self.shell.studio.settings.units)
        self.time_format = tk.StringVar(value=self.shell.studio.settings.time_format)
        language = self._menu_block(body, "LANGUAGE", self.language, LANGUAGES, self._choose_language)
        units = self._menu_block(body, "UNITS", self.units, UNITS, self._choose_units)
        clock = self._menu_block(body, "TIME FORMAT", self.time_format, TIMES, self._choose_time)
        language.grid(row=3, column=1, sticky="nwe", padx=(28, 0), pady=(16, 0))
        units.grid(row=4, column=1, sticky="ew", padx=(28, 0))
        clock.grid(row=5, column=1, sticky="ew", padx=(28, 0))
        self._track(frame._section, language, "language", "english")
        self._track(frame._section, units, "units", "metric", "imperial")
        self._track(frame._section, clock, "time", "format", "hour", "24", "12")

        rule = tk.Frame(body, bg=self.p.line, height=1)
        rule.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(16, 0))

        self.reduce_motion = tk.BooleanVar(value=self.shell.studio.settings.reduce_motion)
        self.show_canvas_grid = tk.BooleanVar(value=self.shell.studio.settings.show_canvas_grid)
        self.mark_example_data = tk.BooleanVar(value=self.shell.studio.settings.mark_example_data)
        motion = CheckRow(body, self.p, self.reduce_motion, "REDUCE MOTION", self._choose_motion)
        grid = CheckRow(body, self.p, self.show_canvas_grid, "SHOW CANVAS GRID BY DEFAULT", self._choose_grid)
        example = CheckRow(body, self.p, self.mark_example_data, "MARK EXAMPLE DATA IN EDITORS", self._choose_examples)
        motion.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        grid.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        example.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.checks = (motion, grid, example)
        self._track(frame._section, motion, "reduce", "motion")
        self._track(frame._section, grid, "canvas", "grid")
        self._track(frame._section, example, "example", "data", "editors")
        self._spaced = (density, language, units, clock, motion, grid, example)
        self._paint_theme()
        self._paint_choices()

        reset = tk.Button(
            frame,
            text="↻   RESET THIS SECTION TO DEFAULTS",
            command=self.shell._reset_appearance,
            bg=self.p.bg,
            fg=self.p.text2,
            activebackground=self.p.bg,
            activeforeground=self.p.text1,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            font=DATA,
        )
        reset.pack(anchor="e", pady=(12, 0))

    def _build_general(self) -> None:
        frame, panel = self._open_section("general", "GENERAL", "STARTUP")
        body = panel.body
        for column in (0, 1):
            body.columnconfigure(column, weight=1)
        settings = self.shell.studio.settings
        self.start_with_os = tk.BooleanVar(value=settings.start_with_os)
        self.start_minimized = tk.BooleanVar(value=settings.start_minimized)
        self.keep_in_tray = tk.BooleanVar(value=settings.keep_in_tray)
        self.restore_dashboards = tk.BooleanVar(value=settings.restore_dashboards)
        self.download_updates = tk.BooleanVar(value=settings.download_updates)
        rows = (
            (self.start_with_os, "START WITH THE OPERATING SYSTEM", self._choose_start_with_os, ("start", "operating", "system", "startup")),
            (self.start_minimized, "START MINIMISED TO TRAY", self._choose_start_minimized, ("start", "minimised", "minimized", "tray", "startup")),
            (
                self.keep_in_tray,
                "KEEP RUNNING IN TRAY WHEN THE WINDOW CLOSES",
                self._choose_keep_in_tray,
                ("tray", "close", "window", "running", "startup"),
            ),
            (
                self.restore_dashboards,
                "RESTORE LAST DASHBOARDS ON START",
                self._choose_restore,
                ("restore", "dashboards", "start", "startup"),
            ),
        )
        self.general_checks = []
        for index, (variable, title, command, words) in enumerate(rows, start=1):
            row = CheckRow(body, self.p, variable, title, command, ruled=True)
            row.grid(row=index, column=0, columnspan=2, sticky="ew", pady=(12, 0))
            self.general_checks.append(row)
            self._track(frame._section, row, *words)
        self.tray_row = self.general_checks[1]

        self.update_channel = tk.StringVar(value=settings.update_channel)
        channel = self._block(body, "UPDATE CHANNEL")
        self.channel_radios = [
            RadioChoice(channel, self.p, self.update_channel, "stable", "STABLE", "", self._choose_channel),
            RadioChoice(
                channel,
                self.p,
                self.update_channel,
                "beta",
                "BETA",
                "EARLIER FEATURES, OCCASIONAL BUGS",
                self._choose_channel,
            ),
        ]
        for radio in self.channel_radios:
            radio.pack(anchor="w", pady=(6, 0))
            radio.set_enabled(False)
        from ax206_dashboard.desktop import UPDATES_NOTE
        tk.Label(channel, text=UPDATES_NOTE, bg=self.p.surface, fg=self.p.amber,
                 font=DATA, wraplength=380, justify='left').pack(anchor='w', pady=(8, 0))
        channel.grid(row=5, column=0, sticky="nwe", pady=(16, 0))
        self.channel_block = channel
        self._track(frame._section, channel, "update", "channel", "stable", "beta")

        side = tk.Frame(body, bg=self.p.surface)
        download = CheckRow(side, self.p, self.download_updates, "DOWNLOAD UPDATES AUTOMATICALLY", self._choose_download)
        download.unavailable = True
        download.set_enabled(False)
        download.pack(anchor="w", fill="x")
        self.general_checks.append(download)
        library = self._block(side, "LIBRARY FOLDER")
        self.library_field = PathField(library, self.p, self.shell._pick_library_folder)
        self.library_field.pack(fill="x", pady=(6, 0))
        self.library_field.set_text(library_caption(settings.library_folder))
        hint = tk.Label(
            library,
            text="PLUGINS AND SAVED LAYOUTS · SWITCHES LIBRARY WITHOUT MOVING EXISTING FILES",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
            anchor="w",
        )
        hint.pack(anchor="w", pady=(6, 0))
        library.pack(fill="x", pady=(16, 0))
        side.grid(row=5, column=1, sticky="nwe", padx=(28, 0), pady=(16, 0))
        self.library_block = side
        self._track(
            frame._section,
            side,
            "download",
            "updates",
            "automatic",
            "library",
            "folder",
            "templates",
            "widgets",
            "layouts",
        )
        self._spaced = (*self._spaced, *self.general_checks[:4], channel, side)
        self._paint_choices()

        reset = tk.Button(
            frame,
            text="↻   RESET THIS SECTION TO DEFAULTS",
            command=self.shell._reset_general,
            bg=self.p.bg,
            fg=self.p.text2,
            activebackground=self.p.bg,
            activeforeground=self.p.text1,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            font=DATA,
        )
        reset.pack(anchor="e", pady=(12, 0))

    def _build_displays(self) -> None:
        frame, panel = self._open_section("displays", "DISPLAYS & USB", "AX206")
        body = panel.body
        for column in (0, 1):
            body.columnconfigure(column, weight=1)
        settings = self.shell.studio.settings
        self.default_backlight = tk.IntVar(value=settings.default_backlight)
        self.frame_rate_cap = tk.IntVar(value=settings.frame_rate_cap)
        self.dim_after_minutes = tk.IntVar(value=settings.dim_after_minutes)
        self.sleep_behavior = tk.StringVar(value=settings.sleep_behavior)
        self.reconnect_displays = tk.BooleanVar(value=settings.reconnect_displays)
        self.night_schedule = tk.BooleanVar(value=settings.night_schedule)
        self.changed_frames_only = tk.BooleanVar(value=settings.changed_frames_only)
        meter_row = tk.Frame(body, bg=self.p.surface)
        meter_row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        meters = (
            ("DEFAULT BACKLIGHT", self.default_backlight, 0, 100, "%", self._choose_backlight, ("backlight", "brightness")),
            ("FRAME RATE CAP", self.frame_rate_cap, 1, 30, "FPS", self._choose_frame_rate, ("frame", "rate", "fps")),
            ("DIM WHEN IDLE AFTER", self.dim_after_minutes, 0, 60, "MIN", self._choose_dim, ("dim", "idle")),
        )
        for column, (caption, variable, low, high, suffix, command, words) in enumerate(meters):
            meter_row.columnconfigure(column, weight=1)
            block = self._block(meter_row, caption)
            slider = CountSlider(block, self.p, variable, low, high, command, suffix=suffix)
            slider.pack(fill="x", pady=(6, 0))
            self.range_sliders.append(slider)
            block.grid(row=0, column=column, sticky="nwe", padx=(0 if column == 0 else 18, 0))
            self._track(frame._section, block, *words)

        sleep = self._menu_block(body, "WHEN THE COMPUTER SLEEPS", self.sleep_behavior, SLEEP_OPTIONS, self._choose_sleep)
        sleep.grid(row=2, column=0, sticky="ew", pady=(16, 0))
        self._track(frame._section, sleep, "sleep", "clock", "turn", "dashboard")

        rule = tk.Frame(body, bg=self.p.line, height=1)
        rule.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        reconnect = CheckRow(body, self.p, self.reconnect_displays, "RECONNECT DISPLAYS AUTOMATICALLY", self._choose_reconnect, ruled=True)
        night = CheckRow(
            body,
            self.p,
            self.night_schedule,
            "NIGHT SCHEDULE · BACKLIGHT 10% FROM 23:00 TO 07:00",
            self._choose_night,
            ruled=True,
        )
        changed = CheckRow(body, self.p, self.changed_frames_only, "ONLY SEND CHANGED FRAMES", self._choose_changed, ruled=True)
        reconnect.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        night.grid(row=5, column=0, columnspan=2, sticky="ew")
        changed.grid(row=6, column=0, columnspan=2, sticky="ew")
        self.display_checks = (reconnect, night, changed)
        self._track(frame._section, reconnect, "reconnect", "automatically")
        self._track(frame._section, night, "night", "schedule")
        self._track(frame._section, changed, "changed", "frames")
        note = tk.Label(
            body,
            text="Saved only. Each frame is still sent.",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
            anchor="w",
        )
        note.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self._track(frame._section, note, "frames", "traffic")
        self._spaced = (*self._spaced, sleep, reconnect, night, changed, note)
        self._section_reset(frame, self.shell._reset_displays)

    def _build_privacy(self) -> None:
        frame, panel = self._open_section("privacy", "DATA & PRIVACY", "NET")
        body = panel.body
        for column in (0, 1):
            body.columnconfigure(column, weight=1)
        settings = self.shell.studio.settings
        self.allow_remote_sources = tk.BooleanVar(value=settings.allow_remote_sources)
        self.send_usage_statistics = tk.BooleanVar(value=settings.send_usage_statistics)
        self.send_crash_reports = tk.BooleanVar(value=settings.send_crash_reports)
        self.proxy_mode = tk.StringVar(value=settings.proxy_mode)
        remote = CheckRow(body, self.p, self.allow_remote_sources, "ALLOW REMOTE API SOURCES", self._choose_remote, ruled=True)
        stats = CheckRow(body, self.p, self.send_usage_statistics, "SEND ANONYMOUS USAGE STATISTICS", self._choose_stats, ruled=True)
        crash = CheckRow(body, self.p, self.send_crash_reports, "SEND CRASH REPORTS", self._choose_crash, ruled=True)
        remote.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        stats.grid(row=2, column=0, columnspan=2, sticky="ew")
        crash.grid(row=3, column=0, columnspan=2, sticky="ew")
        self.privacy_checks = (remote, stats, crash)
        self._track(frame._section, remote, "remote", "sources")
        self._track(frame._section, stats, "anonymous", "usage", "statistics")
        self._track(frame._section, crash, "crash", "reports")

        proxy = self._menu_block(body, "PROXY", self.proxy_mode, PROXY_OPTIONS, self._choose_proxy)
        proxy.grid(row=4, column=0, sticky="nwe", pady=(16, 0))
        self._track(frame._section, proxy, "proxy", "system", "manual")
        port = self._block(body, "HOST AGENT PORT")
        self.port_field = PortField(port, self.p, settings.host_agent_port, self.shell._save_port)
        self.port_field.pack(fill="x", pady=(6, 0))
        tk.Label(port, text="LOCAL ONLY  ·  127.0.0.1", bg=self.p.surface, fg=self.p.text3, font=DATA, anchor="w").pack(anchor="w", pady=(6, 0))
        port.grid(row=4, column=1, sticky="nwe", padx=(28, 0), pady=(16, 0))
        self._track(frame._section, port, "port", "47206")

        rule = tk.Frame(body, bg=self.p.line, height=1)
        rule.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        secrets = tk.Frame(body, bg=self.p.surface)
        tk.Label(secrets, text="STORED SECRETS", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
        self.secrets_line = tk.Label(secrets, text=secrets_caption(settings.access_token), bg=self.p.surface, fg=self.p.text1, font=DATA, anchor="w")
        self.secrets_line.pack(anchor="w", pady=(4, 0))
        secrets.grid(row=6, column=0, sticky="nw", pady=(14, 0))
        actions = tk.Frame(body, bg=self.p.surface)
        self.clear_cache = self.shell._button(actions, cache_button_caption(default_cache_folder()), self.shell._clear_cache)
        self.clear_cache.pack(side="left")
        self.remove_secrets = self.shell._button(actions, "REMOVE ALL SECRETS", self.shell._remove_secrets, danger=True)
        self.remove_secrets.configure(highlightthickness=1, highlightbackground=self.p.red, highlightcolor=self.p.red)
        self.remove_secrets.pack(side="left", padx=(8, 0))
        actions.grid(row=6, column=1, sticky="e", pady=(14, 0))
        self._track(frame._section, secrets, "secrets", "token", "credential")
        self._track(frame._section, actions, "cache", "secrets", "remove")
        self._spaced = (*self._spaced, remote, stats, crash, proxy, port, secrets, actions)
        self._section_reset(frame, self.shell._reset_privacy)

    def _build_logging(self) -> None:
        frame, panel = self._open_section("logging", "LOGGING", "INFO")
        self.logging_mark = frame._mark
        body = panel.body
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        settings = self.shell.studio.settings
        self.level = tk.StringVar(value=settings.logging_level)
        self.level_buttons = []
        self.log_folder_field = None
        levels = self._block(body, "LOG LEVEL")
        for value, title, detail in LOG_CHOICES:
            radio = RadioChoice(levels, self.p, self.level, value, title, detail, self._choose_level)
            radio.pack(anchor="w", pady=(6, 0))
            self.level_buttons.append(radio)
            self.logging_radios.append(radio)
        levels.grid(row=1, column=0, sticky="nwe", pady=(14, 0))
        self._track(frame._section, levels, "level", "error", "warn", "warning", "info", "debug", "trace")

        side = tk.Frame(body, bg=self.p.surface)
        folder = self._block(side, "LOG FOLDER")
        self.log_folder_field = PathField(folder, self.p, self.shell._pick_log_folder)
        self.log_folder_field.set_text(log_folder_caption(settings.log_folder))
        self.log_folder_field.pack(fill="x", pady=(6, 0))
        folder.pack(fill="x")
        self.max_file_mb = tk.IntVar(value=settings.max_file_mb)
        self.keep_days = tk.IntVar(value=settings.keep_days)
        self.log_usb_traffic = tk.BooleanVar(value=settings.log_usb_traffic)
        size = self._block(side, "MAX FILE SIZE")
        size_slider = CountSlider(size, self.p, self.max_file_mb, 1, 50, self._choose_max_file, suffix="MB")
        size_slider.pack(fill="x", pady=(6, 0))
        size.pack(fill="x", pady=(12, 0))
        keep = self._block(side, "KEEP LOGS FOR")
        keep_slider = CountSlider(keep, self.p, self.keep_days, 1, 90, self._choose_keep_days, suffix="DAYS")
        keep_slider.pack(fill="x", pady=(6, 0))
        keep.pack(fill="x", pady=(12, 0))
        usb = CheckRow(side, self.p, self.log_usb_traffic, "LOG USB TRAFFIC · VERY VERBOSE", self._choose_usb_traffic)
        usb.pack(anchor="w", fill="x", pady=(12, 0))
        self.logging_checks = (usb,)
        self.range_sliders.extend((size_slider, keep_slider))
        side.grid(row=1, column=1, sticky="nwe", padx=(28, 0), pady=(14, 0))
        self._track(frame._section, side, "folder", "size", "retention", "days", "traffic", "verbose")

        banner = tk.Frame(body, bg=self.p.surface, highlightthickness=1, highlightbackground=self.p.amber, highlightcolor=self.p.amber)
        tk.Label(banner, text="▲  VERBOSE LOGGING", bg=self.p.surface, fg=self.p.amber, font=DATA, anchor="w").pack(anchor="w", padx=10, pady=(8, 0))
        tk.Label(
            banner,
            text="DEBUG and TRACE write several MB per hour and can slow the agent. Switch back to INFO when done.",
            bg=self.p.surface,
            fg=self.p.text2,
            font=DATA,
            anchor="w",
            justify="left",
            wraplength=640,
        ).pack(anchor="w", padx=10, pady=(4, 8))
        banner.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        self.verbose_banner = banner

        tail_head = tk.Frame(body, bg=self.p.surface)
        self.log_file = tk.Label(tail_head, text="LIVE TAIL", bg=self.p.surface, fg=self.p.text3, font=DATA, anchor="w")
        self.log_file.pack(side="left")
        self.shell._button(tail_head, "OPEN FOLDER", self.shell._open_log_folder, small=True).pack(side="right")
        self.shell._button(tail_head, "COPY", self.shell._copy_log_tail, small=True).pack(side="right", padx=(0, 8))
        tail_head.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        self.tail = tk.Text(
            body,
            height=8,
            bg=self.p.void,
            fg=self.p.text2,
            insertbackground=self.p.text1,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.p.line,
            highlightcolor=self.p.line,
            font=DATA,
            wrap="none",
        )
        self.tail.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.tail.configure(state="disabled")
        self._track(frame._section, tail_head, "tail", "copy")
        self._track(frame._section, self.tail, "tail", "log")
        self._spaced = (*self._spaced, levels, side, banner, tail_head)
        self._sync_logging_chrome()
        self._section_reset(frame, self.shell._reset_logging)

    def _choose_level(self, value: str) -> None:
        self.level.set(value)
        self._paint_choices()
        self._sync_logging_chrome()
        self.shell._save_level()

    def _choose_max_file(self, value: int) -> None:
        self.shell._save_logging(max_file_mb=value)

    def _choose_keep_days(self, value: int) -> None:
        self.shell._save_logging(keep_days=value)

    def _choose_usb_traffic(self) -> None:
        self.shell._save_logging(log_usb_traffic=bool(self.log_usb_traffic.get()))

    def _choose_backlight(self, value: int) -> None:
        self.shell._save_displays(default_backlight=value)

    def _choose_frame_rate(self, value: int) -> None:
        self.shell._save_displays(frame_rate_cap=value)

    def _choose_dim(self, value: int) -> None:
        self.shell._save_displays(dim_after_minutes=value)

    def _choose_sleep(self, value: str) -> None:
        self.shell._save_displays(sleep_behavior=value)

    def _choose_reconnect(self) -> None:
        self.shell._save_displays(reconnect_displays=bool(self.reconnect_displays.get()))

    def _choose_night(self) -> None:
        self.shell._save_displays(night_schedule=bool(self.night_schedule.get()))

    def _choose_changed(self) -> None:
        self.shell._save_displays(changed_frames_only=bool(self.changed_frames_only.get()))

    def _choose_remote(self) -> None:
        self.shell._save_privacy(allow_remote_sources=bool(self.allow_remote_sources.get()))

    def _choose_stats(self) -> None:
        self.shell._save_privacy(send_usage_statistics=bool(self.send_usage_statistics.get()))

    def _choose_crash(self) -> None:
        self.shell._save_privacy(send_crash_reports=bool(self.send_crash_reports.get()))

    def _choose_proxy(self, value: str) -> None:
        self.shell._save_privacy(proxy_mode=value)

    def _sync_logging_chrome(self) -> None:
        level = self.level.get()
        mark = getattr(self, "logging_mark", None)
        if mark is not None:
            mark.configure(text="WARN" if level == "WARNING" else level)
        banner = getattr(self, "verbose_banner", None)
        if banner is None:
            return
        loud = level in ("DEBUG", "TRACE")
        if loud and banner.winfo_manager() == "":
            banner.grid()
        elif not loud and banner.winfo_manager() == "grid":
            banner.grid_remove()
        banner.configure(highlightbackground=self.p.amber, highlightcolor=self.p.amber)

    def _show_tail(self, path: str, rows: list[dict]) -> None:
        from pathlib import Path

        self.log_file.configure(text=f"LIVE TAIL  ·  {Path(path).name.upper()}")
        lines = [f"{row['time']}  {row['level']}  {row['message']}" for row in rows]
        text = "\n".join(lines) if lines else "NO LOG YET."
        self.tail.configure(state="normal")
        self.tail.delete("1.0", "end")
        self.tail.insert("1.0", text)
        self.tail.configure(state="disabled")

    def _paint_tail(self) -> None:
        tail = getattr(self, "tail", None)
        if tail is None:
            return
        tail.configure(
            bg=self.p.void,
            fg=self.p.text2,
            insertbackground=self.p.text1,
            highlightbackground=self.p.line,
            highlightcolor=self.p.line,
        )

    def _section_reset(self, frame: tk.Frame, command) -> None:
        reset = tk.Button(
            frame,
            text="↻   RESET THIS SECTION TO DEFAULTS",
            command=command,
            bg=self.p.bg,
            fg=self.p.text2,
            activebackground=self.p.bg,
            activeforeground=self.p.text1,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            font=DATA,
        )
        reset.pack(anchor="e", pady=(12, 0))

    def _build_developer(self) -> None:
        frame, panel = self._open_section("developer", "DEVELOPER", "OFF")
        self.developer_mark = frame._mark
        body = panel.body
        for column in (0, 1):
            body.columnconfigure(column, weight=1)
        settings = self.shell.studio.settings
        self.developer_mode = tk.BooleanVar(value=settings.developer_mode)
        self.show_fps = tk.BooleanVar(value=settings.show_fps)
        self.highlight_redraw = tk.BooleanVar(value=settings.highlight_redraw)
        self.widget_bounds = tk.BooleanVar(value=settings.widget_bounds)
        self.code_widgets = tk.BooleanVar(value=settings.code_widgets)
        self.experimental = tk.BooleanVar(value=settings.experimental)
        self.automation_api = tk.BooleanVar(value=settings.automation_api)
        self.virtual_displays = tk.IntVar(value=settings.virtual_displays)
        mode = CheckRow(body, self.p, self.developer_mode, "DEVELOPER MODE", self.shell._toggle_developer, ruled=True)
        mode.grid(row=1, column=0, sticky="ew", pady=(14, 0))
        self.developer_toggle = mode
        self.developer_state = mode.state
        self._track(frame._section, mode, "developer", "mode")
        note = tk.Label(
            body,
            text="Unlocks diagnostic overlays, virtual displays, code-mode widgets and the local automation API.",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
            justify="right",
            anchor="e",
            wraplength=280,
        )
        note.grid(row=1, column=1, sticky="ne", pady=(14, 0))
        self._track(frame._section, note, "diagnostic", "overlay", "automation")

        overlays = self._block(body, "OVERLAYS")
        fps = CheckRow(overlays, self.p, self.show_fps, "FPS AND FRAME TIME ON DEVICE", self._choose_fps, ruled=True)
        redraw = CheckRow(overlays, self.p, self.highlight_redraw, "HIGHLIGHT REDRAWN REGIONS", self._choose_redraw, ruled=True)
        bounds = CheckRow(overlays, self.p, self.widget_bounds, "WIDGET BOUNDS IN PREVIEW", self._choose_bounds, ruled=True)
        for row in (fps, redraw, bounds):
            row.pack(anchor="w", fill="x", pady=(8, 0))
        overlays.grid(row=2, column=0, sticky="nwe", pady=(16, 0))
        self._track(frame._section, overlays, "overlay", "fps", "frame", "highlight", "redraw", "bounds", "preview")

        features = self._block(body, "FEATURES")
        code = CheckRow(features, self.p, self.code_widgets, "CODE-MODE WIDGETS", self._choose_code, ruled=True)
        experiment = CheckRow(features, self.p, self.experimental, "EXPERIMENTAL FEATURES", self._choose_experimental, ruled=True)
        code.pack(anchor="w", fill="x", pady=(8, 0))
        experiment.pack(anchor="w", fill="x", pady=(8, 0))
        tk.Label(features, text="VIRTUAL DISPLAYS", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", pady=(12, 0))
        slider = CountSlider(features, self.p, self.virtual_displays, 0, 8, self._choose_virtual)
        slider.pack(fill="x", pady=(6, 0))
        self.sliders = [slider]
        features.grid(row=2, column=1, sticky="nwe", padx=(28, 0), pady=(16, 0))
        self._track(frame._section, features, "code", "widgets", "experimental", "virtual", "displays")

        rule = tk.Frame(body, bg=self.p.line, height=1)
        rule.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        rule.pack_propagate(False)
        api = CheckRow(body, self.p, self.automation_api, "LOCAL AUTOMATION API", self._choose_api, ruled=True)
        api.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        self._track(frame._section, api, "automation", "api", "local")

        endpoint = self._block(body, "ENDPOINT")
        self.endpoint = self._readout(endpoint, AUTOMATION_ENDPOINT)
        tk.Label(
            endpoint,
            text="PUSH VALUES, SWITCH DASHBOARDS, READ DEVICE STATE",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
            anchor="w",
        ).pack(anchor="w", pady=(6, 0))
        endpoint.grid(row=5, column=0, sticky="nwe", pady=(12, 0))
        token = self._block(body, "ACCESS TOKEN")
        self.token_mask = self._readout(token, "················")
        token.grid(row=5, column=1, sticky="nwe", padx=(28, 0), pady=(12, 0))
        self._track(frame._section, endpoint, "endpoint", "127")
        self._track(frame._section, token, "token", "access")

        actions = tk.Frame(body, bg=self.p.surface)
        self.shell._button(actions, "↓  EXPORT DIAGNOSTIC BUNDLE", self.shell._export_diagnostic).pack(side="left")
        self.shell._button(actions, ">_  OPEN USB CONSOLE", self.shell._open_usb_console).pack(side="left", padx=(8, 0))
        self.shell._button(actions, "↻  RESTART HOST AGENT", self.shell._restart_host_agent).pack(side="left", padx=(8, 0))
        self.reflash = self.shell._button(actions, "RE-FLASH FIRMWARE", self.shell._reflash_firmware, danger=True)
        self.reflash.configure(highlightthickness=1, highlightbackground=self.p.red, highlightcolor=self.p.red)
        self.reflash.pack(side="left", padx=(8, 0))
        self.developer_actions = [child for child in actions.winfo_children() if isinstance(child, tk.Button)]
        actions.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(16, 4))
        self._track(frame._section, actions, "diagnostic", "bundle", "console", "firmware", "restart", "reflash")
        self.developer_checks = (fps, redraw, bounds, code, experiment, api)
        self._spaced = (*self._spaced, mode, overlays, features, api, endpoint, token, actions)
        self._apply_developer_lock(settings.developer_mode)

        reset = tk.Button(
            frame,
            text="↻   RESET THIS SECTION TO DEFAULTS",
            command=self.shell._reset_developer,
            bg=self.p.bg,
            fg=self.p.text2,
            activebackground=self.p.bg,
            activeforeground=self.p.text1,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            font=DATA,
        )
        reset.pack(anchor="e", pady=(12, 0))

    def _readout(self, parent: tk.Frame, text: str) -> tk.Label:
        box = tk.Frame(parent, bg=self.p.void, highlightthickness=1, highlightbackground=self.p.line, highlightcolor=self.p.line)
        label = tk.Label(box, text=text, bg=self.p.void, fg=self.p.text1, font=DATA, anchor="w")
        label.pack(fill="x", padx=10, pady=7)
        box.pack(fill="x", pady=(6, 0))
        return label

    def _apply_developer_lock(self, on: bool) -> None:
        for check in getattr(self, "developer_checks", ()):
            check.set_enabled(on)
        for slider in getattr(self, "sliders", ()):
            slider.set_enabled(on)
        for button in getattr(self, "developer_actions", ()):
            button.configure(state="normal" if on else "disabled")
        mark = getattr(self, "developer_mark", None)
        if mark is not None:
            mark.configure(text="ENABLED" if on else "OFF")

    def _choose_fps(self) -> None:
        self.shell._save_developer(show_fps=bool(self.show_fps.get()))

    def _choose_redraw(self) -> None:
        self.shell._save_developer(highlight_redraw=bool(self.highlight_redraw.get()))

    def _choose_bounds(self) -> None:
        self.shell._save_developer(widget_bounds=bool(self.widget_bounds.get()))

    def _choose_code(self) -> None:
        self.shell._save_developer(code_widgets=bool(self.code_widgets.get()))

    def _choose_experimental(self) -> None:
        self.shell._save_developer(experimental=bool(self.experimental.get()))

    def _choose_api(self) -> None:
        self.shell._save_developer(automation_api=bool(self.automation_api.get()))

    def _choose_virtual(self, value: int) -> None:
        self.shell._save_developer(virtual_displays=value)

    def _build_about(self) -> None:
        frame, panel = self._open_section("about", "ABOUT", "BUILD")
        body = panel.body
        for column in range(4):
            body.columnconfigure(column, weight=1)
        facts = about_facts(self.shell.studio.settings.update_channel)
        self.about_values = {}
        self.about_icons = []
        cells = (
            (1, 0, "VERSION", "version", ("version", "release")),
            (1, 1, "BUILD", "build", ("build", "commit")),
            (1, 2, "PLATFORM", "platform", ("platform", "windows")),
            (1, 3, "HOST AGENT", "host_agent", ("host", "agent")),
            (2, 0, "USB DRIVER", "usb_driver", ("usb", "driver", "libusb")),
            (2, 1, "SENSOR PROVIDER", "sensor_provider", ("sensor", "provider")),
        )
        blocks = []
        for row, column, caption, key, words in cells:
            block, label = self._fact(body, caption, facts[key])
            block.grid(row=row, column=column, sticky="nwe", padx=(0, 12), pady=(14, 0))
            self.about_values[key] = label
            self._track(frame._section, block, *words)
            blocks.append(block)

        actions = tk.Frame(body, bg=self.p.surface)
        self.shell._button(actions, "↻  CHECK FOR UPDATES", self.shell._check_for_updates).pack(side="left")
        self._text_action(actions, "doc", "LICENCES", self.shell._show_licences).pack(side="left", padx=(18, 0))
        self._text_action(actions, "bug", "REPORT A PROBLEM", self.shell._report_problem).pack(side="left", padx=(18, 0))
        actions.grid(row=3, column=0, columnspan=4, sticky="w", pady=(18, 4))
        self.about_actions = actions
        self._track(frame._section, actions, "check", "updates", "licence", "license", "report", "problem")
        self._spaced = (*self._spaced, *blocks, actions)
        self._paint_about_icons()

        reset = tk.Button(
            frame,
            text="↻   RESET THIS SECTION TO DEFAULTS",
            command=self.shell._refresh_about,
            bg=self.p.bg,
            fg=self.p.text2,
            activebackground=self.p.bg,
            activeforeground=self.p.text1,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            font=DATA,
        )
        reset.pack(anchor="e", pady=(12, 0))

    def _fact(self, parent: tk.Frame, caption: str, value: str) -> tuple[tk.Frame, tk.Label]:
        block = tk.Frame(parent, bg=self.p.surface)
        tk.Label(block, text=caption, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
        label = tk.Label(block, text=value, bg=self.p.surface, fg=self.p.text1, font=DATA, anchor="w")
        label.pack(anchor="w", pady=(4, 0))
        return block, label

    def _text_action(self, parent: tk.Frame, kind: str, text: str, command) -> tk.Frame:
        row = tk.Frame(parent, bg=self.p.surface)
        icon = tk.Canvas(row, width=16, height=16, bg=self.p.surface, highlightthickness=0, bd=0)
        icon.pack(side="left")
        tk.Button(
            row,
            text=text,
            command=command,
            bg=self.p.surface,
            fg=self.p.text2,
            activebackground=self.p.surface,
            activeforeground=self.p.text1,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            font=DATA,
        ).pack(side="left", padx=(6, 0))
        self.about_icons.append((icon, kind))
        return row

    def _show_about(self, update_channel: str) -> None:
        facts = about_facts(update_channel)
        for key, label in self.about_values.items():
            label.configure(text=facts[key])

    def _paint_about_icons(self) -> None:
        for icon, kind in getattr(self, "about_icons", ()):
            icon.configure(bg=self.p.surface)
            _draw_about_icon(icon, kind, self.p.text2)

    def _build_placeholder(self, key: str, title: str, number: str) -> None:
        _frame, panel = self._open_section(key, title, number)
        note = tk.Label(
            panel.body,
            text="This section is next.",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
            anchor="w",
        )
        note.grid(row=1, column=0, sticky="ew", pady=(14, 0))
        self._track(key, note, "next")

    def _open_section(self, key: str, title: str, number: str) -> tuple[tk.Frame, object]:
        frame = tk.Frame(self.content, bg=self.p.bg)
        frame._section = key
        frame.place(relwidth=1, relheight=1)
        panel = self.BracketPanel(frame, self.p)
        panel.pack(fill="x", anchor="n")
        head = tk.Frame(panel.body, bg=self.p.surface)
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        titles = tk.Frame(head, bg=self.p.surface)
        titles.pack(fill="x")
        tk.Label(titles, text=title, bg=self.p.surface, fg=self.p.text1, font=SECTION).pack(side="left")
        mark = tk.Label(titles, text=number, bg=self.p.surface, fg=self.p.text3, font=DATA)
        mark.pack(side="right")
        frame._mark = mark
        rule = tk.Frame(head, bg=self.p.line, height=1)
        rule.pack(fill="x", pady=(8, 0))
        rule.pack_propagate(False)
        empty = tk.Label(panel.body, text="No setting matches.", bg=self.p.surface, fg=self.p.text3, font=DATA, anchor="w")
        empty.grid(row=20, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        empty.grid_remove()
        self._frames[key] = frame
        self._empty[key] = empty
        self.menus = getattr(self, "menus", [])
        return frame, panel

    def _block(self, parent: tk.Frame, caption: str) -> tk.Frame:
        block = tk.Frame(parent, bg=self.p.surface)
        tk.Label(block, text=caption, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
        return block

    def _menu_block(self, parent, caption, variable, options, command) -> tk.Frame:
        block = self._block(parent, caption)
        field = MenuField(block, self.p, variable, options, command)
        field.pack(fill="x", pady=(6, 0))
        self.menus.append(field)
        return block

    def _choose_theme(self, value: str) -> None:
        self.theme_choice.set(value)
        self._paint_theme()
        self.shell._save_theme()

    def _choose_density(self, value: str) -> None:
        self.density.set(value)
        self._paint_choices()
        self.shell._save_appearance(density=value)

    def _choose_language(self, value: str) -> None:
        self.shell._save_appearance(language=value)

    def _choose_units(self, value: str) -> None:
        self.shell._save_appearance(units=value)

    def _choose_time(self, value: str) -> None:
        self.shell._save_appearance(time_format=value)

    def _choose_motion(self) -> None:
        self.shell._save_appearance(reduce_motion=self.reduce_motion.get())

    def _choose_grid(self) -> None:
        self.shell._save_appearance(show_canvas_grid=self.show_canvas_grid.get())

    def _choose_examples(self) -> None:
        self.shell._save_appearance(mark_example_data=self.mark_example_data.get())

    def _choose_start_with_os(self) -> None:
        self.shell._save_general(start_with_os=bool(self.start_with_os.get()))

    def _choose_start_minimized(self) -> None:
        self.shell._save_general(start_minimized=bool(self.start_minimized.get()))

    def _choose_keep_in_tray(self) -> None:
        self.shell._save_general(keep_in_tray=bool(self.keep_in_tray.get()))

    def _choose_restore(self) -> None:
        self.shell._save_general(restore_dashboards=bool(self.restore_dashboards.get()))

    def _choose_download(self) -> None:
        self.shell._save_general(download_updates=bool(self.download_updates.get()))

    def _choose_channel(self, value: str) -> None:
        self.update_channel.set(value)
        self._paint_choices()
        self.shell._save_general(update_channel=value)

    def _paint_theme(self) -> None:
        current = self.theme_choice.get()
        for value, button in self.theme_buttons.items():
            selected = value == current
            button.configure(
                bg=self.p.text1 if selected else self.p.surface,
                fg=self.p.void if selected else self.p.text2,
                activebackground=self.p.text1 if selected else self.p.raised,
                activeforeground=self.p.void if selected else self.p.text1,
            )

    def _paint_choices(self) -> None:
        for radio in (*self.density_radios, *self.channel_radios, *self.logging_radios):
            radio.apply_palette(self.p)
        mode = getattr(self, "developer_toggle", None)
        extra = () if mode is None else (mode,)
        for check in (
            *extra,
            *self.checks,
            *self.general_checks,
            *self.display_checks,
            *self.privacy_checks,
            *self.logging_checks,
            *getattr(self, "developer_checks", ()),
        ):
            check.apply_palette(self.p)
        for slider in (*self.sliders, *self.range_sliders):
            slider.apply_palette(self.p)
        if self.library_field is not None:
            self.library_field.apply_palette(self.p)
        if self.log_folder_field is not None:
            self.log_folder_field.apply_palette(self.p)


class RadioChoice(tk.Frame):
    def __init__(self, parent, palette, variable, value, title, detail, on_pick) -> None:
        super().__init__(parent, bg=palette.surface)
        self.p = palette
        self.variable = variable
        self.value = value
        self.on_pick = on_pick
        self.enabled = True
        self.mark = tk.Canvas(self, width=16, height=16, bg=palette.surface, highlightthickness=0, bd=0)
        self.mark.pack(side="left")
        text = tk.Frame(self, bg=palette.surface)
        text.pack(side="left", padx=(8, 0))
        self.title = tk.Label(text, text=title, bg=palette.surface, fg=palette.text1, font=DATA)
        self.title.pack(side="left")
        self.detail = None
        if detail:
            self.detail = tk.Label(text, text=detail, bg=palette.surface, fg=palette.text3, font=DATA)
            self.detail.pack(side="left", padx=(8, 0))
        bound = [self, self.mark, text, self.title]
        if self.detail is not None:
            bound.append(self.detail)
        for widget in bound:
            widget.bind("<Button-1>", self._activate)
        self.apply_palette(palette)

    def _activate(self, _event=None) -> None:
        if self.enabled:
            self.on_pick(self.value)

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.apply_palette(self.p)

    def apply_palette(self, palette) -> None:
        self.p = palette
        selected = self.variable.get() == self.value
        ground = palette.surface
        self.configure(bg=ground)
        self.mark.configure(bg=ground)
        self.title.configure(bg=ground, fg=palette.text3 if not self.enabled else (palette.text1 if selected else palette.text2))
        if self.detail is not None:
            self.detail.configure(bg=ground, fg=palette.text3)
        self.mark.delete("all")
        ink = palette.text1 if selected else palette.line_strong
        self.mark.create_oval(2, 2, 14, 14, outline=ink, width=1)
        if selected:
            self.mark.create_oval(5, 5, 11, 11, fill=palette.text1, outline="")


class CheckRow(tk.Frame):
    def __init__(self, parent, palette, variable, title, on_toggle, ruled: bool = False) -> None:
        super().__init__(parent, bg=palette.surface)
        self.p = palette
        self.variable = variable
        self.on_toggle = on_toggle
        self.enabled = True
        self.row = tk.Frame(self, bg=palette.surface)
        self.row.pack(fill="x")
        self.mark = tk.Canvas(self.row, width=16, height=16, bg=palette.surface, highlightthickness=0, bd=0)
        self.mark.pack(side="left")
        self.title = tk.Label(self.row, text=title, bg=palette.surface, fg=palette.text1, font=DATA)
        self.title.pack(side="left", padx=(8, 8))
        self.state = tk.Label(self.row, text="OFF", bg=palette.surface, fg=palette.text3, font=DATA)
        self.state.pack(side="left")
        self.rule = None
        if ruled:
            self.rule = tk.Frame(self, bg=palette.line, height=1)
            self.rule.pack(fill="x", pady=(8, 0))
            self.rule.pack_propagate(False)
        bound = (self, self.row, self.mark, self.title, self.state)
        for widget in bound:
            widget.bind("<Button-1>", self._activate)
        if self.rule is not None:
            self.rule.bind("<Button-1>", self._activate)
        self.apply_palette(palette)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.apply_palette(self.p)

    def _activate(self, _event=None) -> None:
        if not self.enabled:
            return
        self.variable.set(not self.variable.get())
        self.apply_palette(self.p)
        self.on_toggle()

    def apply_palette(self, palette) -> None:
        self.p = palette
        unavailable = getattr(self, 'unavailable', False)
        on = bool(self.variable.get()) and not unavailable
        ground = palette.surface
        self.configure(bg=ground)
        self.row.configure(bg=ground)
        self.mark.configure(bg=ground)
        self.title.configure(bg=ground, fg=palette.text1 if self.enabled else palette.text3)
        self.state.configure(text='UNAVAILABLE' if unavailable else ("ON" if on else "OFF"), bg=ground, fg=palette.text3)
        if self.rule is not None:
            self.rule.configure(bg=palette.line)
        self.mark.delete("all")
        ink = palette.text1 if on else palette.line_strong
        self.mark.create_rectangle(1, 1, 14, 14, outline=ink, width=1)
        if on:
            self.mark.create_rectangle(4, 4, 11, 11, fill=palette.text1, outline="")


class MenuField(tk.Frame):
    def __init__(self, parent, palette, variable, options, on_pick) -> None:
        super().__init__(parent, bg=palette.void, highlightthickness=1, highlightbackground=palette.line, highlightcolor=palette.line)
        self.p = palette
        self.variable = variable
        self.options = options
        self.on_pick = on_pick
        self.label = tk.Label(self, bg=palette.void, fg=palette.text1, font=DATA, anchor="w")
        self.label.pack(side="left", fill="x", expand=True, padx=(10, 0), pady=7)
        self.chevron = tk.Label(self, text="▾", bg=palette.void, fg=palette.text2, font=DATA)
        self.chevron.pack(side="right", padx=10)
        self.menu = tk.Menu(self, tearoff=0, font=DATA)
        for value, caption in options:
            self.menu.add_command(label=caption, command=lambda name=value: self._pick(name))
        for widget in (self, self.label, self.chevron):
            widget.bind("<Button-1>", self._popup)
        self.apply_palette(palette)

    def _popup(self, _event=None) -> None:
        self.menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())

    def _pick(self, value: str) -> None:
        self.variable.set(value)
        self.sync()
        self.on_pick(value)

    def sync(self) -> None:
        captions = dict(self.options)
        self.label.configure(text=captions.get(self.variable.get(), self.variable.get()))

    def apply_palette(self, palette) -> None:
        self.p = palette
        self.configure(bg=palette.void, highlightbackground=palette.line, highlightcolor=palette.line)
        self.label.configure(bg=palette.void, fg=palette.text1)
        self.chevron.configure(bg=palette.void, fg=palette.text2)
        self.menu.configure(
            bg=palette.surface,
            fg=palette.text1,
            activebackground=palette.raised,
            activeforeground=palette.text1,
        )
        self.sync()


class CountSlider(tk.Frame):
    """A numeric slider, optionally with a labeled readout above a filled track."""

    def __init__(self, parent, palette, variable, low: int, high: int, on_commit=None, suffix: str = "",
                 *, label: str = "", on_change=None) -> None:
        super().__init__(parent, bg=palette.surface)
        self.p = palette
        self.variable = variable
        self.low = low
        self.high = high
        self.on_commit = on_commit
        self.on_change = on_change
        self.enabled = True
        self.suffix = suffix
        readout_row = tk.Frame(self, bg=palette.surface) if label else self
        self.label = None
        if label:
            readout_row.pack(fill="x")
            self.label = tk.Label(readout_row, text=label, bg=palette.surface, fg=palette.text3, font=DATA)
            self.label.pack(side="left")
        self.track = tk.Canvas(self, width=40, height=18, bg=palette.surface, highlightthickness=int(bool(label)),
                               highlightbackground=palette.surface, highlightcolor=palette.cyan,
                               takefocus=bool(label), bd=0)
        if label:
            self.track.pack(fill="x", pady=(2, 0))
        else:
            self.track.pack(side="left", fill="x", expand=True)
        self.readout = tk.Label(
            readout_row,
            text=f"{variable.get()}{suffix}",
            width=6 if suffix else 3,
            bg=palette.void,
            fg=palette.text1,
            font=DATA,
            highlightthickness=1,
            highlightbackground=palette.line,
            highlightcolor=palette.line,
        )
        self.readout.pack(side="right", padx=(0 if label else 8, 0))
        self.track.bind("<Button-1>", self._preview)
        self.track.bind("<B1-Motion>", self._preview)
        self.track.bind("<ButtonRelease-1>", self._commit)
        self.track.bind("<Configure>", lambda _event: self.apply_palette(self.p))
        if label:
            self.track.bind("<Left>", lambda _event: self._commit_value(self.get() - 1))
            self.track.bind("<Right>", lambda _event: self._commit_value(self.get() + 1))
            self.track.bind("<Home>", lambda _event: self._commit_value(self.low))
            self.track.bind("<End>", lambda _event: self._commit_value(self.high))

    def get(self) -> int:
        return self.variable.get()

    def set(self, value: int) -> None:
        self.variable.set(max(self.low, min(self.high, value)))
        self.apply_palette(self.p)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.apply_palette(self.p)

    def _value_at(self, x: int) -> int:
        width = max(self.track.winfo_width(), 1)
        span = self.high - self.low
        ratio = (x - 4) / max(width - 8, 1) if self.label is not None else x / width
        ratio = min(1.0, max(0.0, ratio))
        return int(round(self.low + ratio * span))

    def _preview(self, event) -> None:
        if not self.enabled:
            return
        if self.label is not None:
            self.track.focus_set()
        self._preview_value(self._value_at(event.x))

    def _preview_value(self, value: int) -> None:
        previous = self.get()
        self.set(value)
        if self.on_change is not None and self.get() != previous:
            self.on_change(self.get())

    def _commit(self, event) -> None:
        self._commit_value(self._value_at(event.x))

    def _commit_value(self, value: int) -> None:
        if self.enabled:
            self._preview_value(value)
            if self.on_commit is not None:
                self.on_commit(self.get())

    def apply_palette(self, palette) -> None:
        self.p = palette
        ink = palette.text1 if self.enabled else palette.text3
        line = palette.line_strong if self.enabled else palette.text3
        self.configure(bg=palette.surface)
        self.track.configure(bg=palette.surface, highlightbackground=palette.surface, highlightcolor=palette.cyan)
        if self.label is not None:
            self.label.master.configure(bg=palette.surface)
            self.label.configure(bg=palette.surface, fg=palette.text3)
        self.readout.configure(
            text=f"{self.variable.get()}{self.suffix}",
            bg=palette.void,
            fg=ink,
            highlightbackground=palette.line,
            highlightcolor=palette.line,
        )
        self.track.delete("all")
        width = max(self.track.winfo_width(), 40)
        span = max(self.high - self.low, 1)
        position = 4 + (width - 8) * (int(self.variable.get()) - self.low) / span
        if self.label is None:
            self.track.create_line(4, 9, width - 4, 9, fill=line)
        else:
            self.track.create_line(4, 9, width - 4, 9, fill=palette.line, width=2, tags="track")
            self.track.create_line(4, 9, position, 9, fill=ink, width=4, tags="fill")
        self.track.create_rectangle(position - 1, 3, position + 2, 15, fill=ink, outline="", tags="thumb")


class PathField(tk.Frame):
    """Folder row with the same face as a menu. The click opens a directory dialog."""

    def __init__(self, parent, palette, on_pick) -> None:
        super().__init__(
            parent,
            bg=palette.void,
            highlightthickness=1,
            highlightbackground=palette.line,
            highlightcolor=palette.line,
        )
        self.p = palette
        self.on_pick = on_pick
        self.label = tk.Label(self, bg=palette.void, fg=palette.text1, font=DATA, anchor="w")
        self.label.pack(side="left", fill="x", expand=True, padx=(10, 0), pady=7)
        self.chevron = tk.Label(self, text="▾", bg=palette.void, fg=palette.text2, font=DATA)
        self.chevron.pack(side="right", padx=10)
        for widget in (self, self.label, self.chevron):
            widget.bind("<Button-1>", self._activate)
        self.apply_palette(palette)

    def _activate(self, _event=None) -> None:
        self.on_pick()

    def set_text(self, text: str) -> None:
        self.label.configure(text=text)

    def apply_palette(self, palette) -> None:
        self.p = palette
        self.configure(bg=palette.void, highlightbackground=palette.line, highlightcolor=palette.line)
        self.label.configure(bg=palette.void, fg=palette.text1)
        self.chevron.configure(bg=palette.void, fg=palette.text2)


class PortField(tk.Frame):
    """A single port. The value is saved when the field loses focus or Enter is pressed."""

    def __init__(self, parent, palette, value: int, on_commit) -> None:
        super().__init__(parent, bg=palette.void, highlightthickness=1, highlightbackground=palette.line, highlightcolor=palette.line)
        self.p = palette
        self.on_commit = on_commit
        self.entry = tk.Entry(
            self,
            bg=palette.void,
            fg=palette.text1,
            insertbackground=palette.text1,
            relief="flat",
            highlightthickness=0,
            font=DATA,
        )
        self.entry.pack(fill="x", padx=10, pady=7)
        self.set_value(value)
        self.entry.bind("<FocusOut>", self._commit)
        self.entry.bind("<Return>", self._commit)

    def set_value(self, value: int) -> None:
        self.entry.delete(0, "end")
        self.entry.insert(0, str(value))

    def _commit(self, _event=None) -> None:
        self.on_commit(self.entry.get())

    def apply_palette(self, palette) -> None:
        self.p = palette
        self.configure(bg=palette.void, highlightbackground=palette.line, highlightcolor=palette.line)
        self.entry.configure(bg=palette.void, fg=palette.text1, insertbackground=palette.text1)


def _draw_about_icon(canvas: tk.Canvas, kind: str, color: str) -> None:
    canvas.delete("all")
    if kind == "doc":
        canvas.create_rectangle(4, 2, 12, 14, outline=color, width=1)
        canvas.create_line(6, 6, 10, 6, fill=color)
        canvas.create_line(6, 9, 10, 9, fill=color)
    else:
        canvas.create_oval(4, 6, 12, 13, outline=color, width=1)
        canvas.create_line(8, 6, 8, 3, fill=color)
        canvas.create_line(5, 8, 2, 6, fill=color)
        canvas.create_line(11, 8, 14, 6, fill=color)
        canvas.create_line(5, 12, 3, 14, fill=color)
        canvas.create_line(11, 12, 13, 14, fill=color)


def _draw_icon(canvas: tk.Canvas, kind: str, color: str) -> None:
    canvas.delete("all")
    if kind == "moon":
        canvas.create_oval(2, 2, 14, 14, outline=color, width=1)
        canvas.create_oval(6, 1, 16, 13, outline=canvas["bg"], fill=canvas["bg"], width=1)
    elif kind == "gear":
        canvas.create_oval(5, 5, 11, 11, outline=color, width=1)
        canvas.create_line(8, 1, 8, 4, fill=color)
        canvas.create_line(8, 12, 8, 15, fill=color)
        canvas.create_line(1, 8, 4, 8, fill=color)
        canvas.create_line(12, 8, 15, 8, fill=color)
    elif kind == "screen":
        canvas.create_rectangle(2, 3, 14, 11, outline=color, width=1)
        canvas.create_line(6, 11, 6, 14, fill=color)
        canvas.create_line(10, 11, 10, 14, fill=color)
        canvas.create_line(4, 14, 12, 14, fill=color)
    elif kind == "shield":
        canvas.create_polygon(8, 1, 14, 4, 13, 9, 8, 15, 3, 9, 2, 4, outline=color, fill="")
    elif kind == "bars":
        canvas.create_rectangle(2, 9, 5, 14, outline=color, width=1)
        canvas.create_rectangle(7, 5, 10, 14, outline=color, width=1)
        canvas.create_rectangle(12, 2, 15, 14, outline=color, width=1)
    elif kind == "code":
        canvas.create_line(6, 4, 2, 8, 6, 12, fill=color)
        canvas.create_line(10, 4, 14, 8, 10, 12, fill=color)
    else:
        canvas.create_oval(2, 2, 14, 14, outline=color, width=1)
        canvas.create_line(8, 7, 8, 12, fill=color)
        canvas.create_oval(7, 4, 9, 6, outline=color, fill=color)
