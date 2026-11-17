"""Data sources page. System Monitor and Weather API provide live readings.

A zip with plugin.json can be installed. The GitHub catalog is not connected.
"""

from __future__ import annotations

import platform
from dataclasses import replace
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from ax206_dashboard.plugins import SMOOTHING, PluginLibrary, system_monitor
from ax206_dashboard.sensors import Reading, SystemSampler, displayed_value
from ax206_dashboard.settings_ui import CheckRow
from ax206_dashboard.scroll_list import scroll_list
from ax206_dashboard.scrollbar import StudioScrollbar
from ax206_dashboard.theme import register_brand_fonts

DATA = ("Share Tech Mono", 9)
NAV = ("Rajdhani", 11, "bold")
TITLE = ("Rajdhani", 16, "bold")
FIGURE = ("Orbitron", 28)
FILTER_HINT = "CPU, TEMP, WEATHER…"


class SourcesPage:
    def __init__(self, parent: tk.Frame, shell, library: PluginLibrary | None = None, sampler=None) -> None:
        register_brand_fonts()
        self.shell = shell
        self.parent = parent
        self.p = shell.p
        self.library = library if library is not None else shell.plugins
        self.sampler = SystemSampler() if sampler is None else sampler
        self.tab = "monitor"
        self.selected = ("system-monitor", "cpu-load")
        self._loading = False
        self._agent_cpu = "—"
        self._calls = "0"
        self._provider_line = ""
        self._weather_state = None
        self.weather_panel = None
        self._value_labels: dict[str, tk.Label] = {}
        self.enabled_var = tk.BooleanVar(value=True)
        self.picker_var = tk.BooleanVar(value=True)
        self.ipv6_var = tk.BooleanVar(value=self.library.include_ipv6)
        self.smoothing = tk.StringVar(value="OFF")
        self.smoothing.trace_add("write", lambda *_args: self._save_field())

        self._build(parent)
        self.rescan(hardware=False)

    def rescan(self, hardware: bool = False) -> None:
        sweep = self.sampler.read(hardware=hardware)
        self.apply_sweep(sweep)

    def open_hardware_setup(self):
        from ax206_dashboard.sensor_setup_ui import SensorSetupDialog
        return SensorSetupDialog(self)

    def apply_sweep(self, sweep) -> None:
        changed = self.library.discover(getattr(sweep, 'fields', ()))
        weather = getattr(sweep, 'weather', None)
        accepted = self._accept_weather(weather) if weather is not None else False
        for field_id, reading in sweep.readings.items():
            if field_id == 'outdoor':
                if accepted:
                    self.library.remember('weather', field_id, reading)
            else:
                self.library.remember("system-monitor", field_id, reading)
        for item in self.library.view('system-monitor').fields:
            if item.field.id.startswith('interface-') and item.field.id not in sweep.readings:
                previous = self.library.reading('system-monitor', item.field.id)
                if isinstance(previous, Reading):
                    self.library.remember('system-monitor', item.field.id,
                        replace(previous, value='—', number=None, status='UNAVAILABLE',
                                history=(), minimum='—', maximum='—'))
        self._agent_cpu = sweep.agent_cpu
        self._calls = str(sweep.calls_per_minute)
        self._provider_line = sweep.provider_line
        if changed:
            self._draw_tabs()
            self._draw_list()
            self._refresh_designer()
        self._paint()
        self._push_designer()

    def weather_config(self):
        return dict(self.library.weather, enabled=self.library.weather['enabled'] and self.library.view('weather').enabled)

    def _accept_weather(self, state):
        from ax206_dashboard.weather import location_key
        config = self.weather_config()
        if state.get('automatic') != config['automatic'] or state.get('revision') != config['revision']:
            return False
        if not config['automatic'] and location_key(state.get('location')) != location_key(config['location']):
            return False
        if not config['enabled'] and state.get('status') != 'DISABLED':
            return False
        self._weather_state = state
        if config['automatic'] and state.get('location') and state['location'] != config['location']:
            error = self.library.set_weather(location=state['location'])
            if error:
                self._tell(error)
        return True

    def weather_changed(self):
        from ax206_dashboard.weather import initial_state, weather_reading
        config = self.weather_config()
        self._weather_state = initial_state(config, 'CONNECTING' if config['enabled'] else 'DISABLED')
        self.library.remember('weather', 'outdoor', weather_reading(self._weather_state))
        configure = getattr(getattr(self.shell, 'live_dashboards', None), 'configure_weather', None)
        if configure:
            configure(config)
        self._push_designer()
        self._paint()

    def select(self, plugin_id: str, field_id: str) -> None:
        self.selected = (plugin_id, field_id)
        self.tab = "monitor" if plugin_id == "system-monitor" else "api"
        self._draw_list()
        self._draw_center()
        self._draw_used()
        self._paint()

    def show_tab(self, tab: str) -> None:
        self.tab = tab
        if tab == "monitor":
            self.selected = ("system-monitor", "cpu-load")
        else:
            others = [row for row in self.library.views() if row.plugin.id != "system-monitor"]
            if others:
                field = others[0].fields[0].field.id
                self.selected = (others[0].plugin.id, field)
        self._draw_tabs()
        self._draw_list()
        self._draw_center()
        self._draw_used()
        self._paint()

    def install_zip(self, path: Path) -> str | None:
        error = self.library.install_zip(path)
        if error:
            self._tell(error)
            return error
        plugin_id = _installed_id(path)
        self._tell(f"Installed {Path(path).name}.")
        if plugin_id:
            view = self.library.view(plugin_id)
            self.selected = (plugin_id, view.fields[0].field.id)
            self.tab = "api"
        self._draw_tabs()
        self._draw_list()
        self._draw_center()
        self._refresh_designer()
        self._subtitle()
        return None

    def report_official(self) -> str:
        self._tell(self.library.official_note())
        return self.library.official_note()

    def browse_plugins(self) -> None:
        self._open_install("BROWSE PLUGINS")

    def add_api_source(self) -> None:
        self._open_install("ADD API SOURCE")

    def apply_palette(self, palette) -> None:
        self.p = palette
        self._draw_tabs()
        self._draw_list()
        self._draw_center()
        self._draw_used()
        self._paint()

    def _build(self, parent: tk.Frame) -> None:
        head = tk.Frame(parent, bg=self.p.bg)
        head.pack(fill="x", padx=24, pady=(16, 0))
        tk.Label(head, text="DATA SOURCES", bg=self.p.bg, fg=self.p.text1, font=TITLE).pack(anchor="w")
        row = tk.Frame(parent, bg=self.p.bg)
        row.pack(fill="x", padx=24, pady=(4, 8))
        self.subtitle = tk.Label(row, text="", bg=self.p.bg, fg=self.p.text3, font=DATA)
        self.subtitle.pack(side="left")
        actions = tk.Frame(row, bg=self.p.bg)
        actions.pack(side="right")
        self.hardware_button = self.shell._button(actions, 'ENABLE HARDWARE SENSORS', self.open_hardware_setup, small=True)
        self.hardware_button.pack(side='left', padx=(0, 6))
        self.rescan_button = self.shell._button(actions, "RESCAN SENSORS", lambda: self.rescan(hardware=True), small=True)
        self.rescan_button.pack(side="left", padx=(0, 6))
        self.browse_button = self.shell._button(actions, "BROWSE PLUGINS", self.browse_plugins, small=True)
        self.browse_button.pack(side="left", padx=(0, 6))
        self.add_button = self.shell._button(actions, "+ ADD API SOURCE", self.add_api_source, small=True)
        self.add_button.pack(side="left")
        self.notice = tk.Label(parent, text="", bg=self.p.bg, fg=self.p.amber, font=DATA, anchor="w", justify="left")
        self.notice.pack(fill="x", padx=24)

        body = tk.Frame(parent, bg=self.p.bg)
        body.pack(fill="both", expand=True, padx=24, pady=(4, 16))
        left = tk.Frame(body, bg=self.p.bg, width=270)
        left.pack(side="left", fill="y", padx=(0, 12))
        left.pack_propagate(False)
        right = tk.Frame(body, bg=self.p.bg, width=240)
        right.pack(side="right", fill="y", padx=(12, 0))
        right.pack_propagate(False)
        centre = tk.Frame(body, bg=self.p.bg)
        centre.pack(side="left", fill="both", expand=True)

        self.plugin_card = _card(left, self.p)
        self.plugin_card.pack(fill="both", expand=True)
        header = tk.Frame(self.plugin_card, bg=self.p.surface)
        header.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(header, text="PLUGINS", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        self.plugin_count = tk.Label(header, text="", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.plugin_count.pack(side="right")
        self.tab_row = tk.Frame(self.plugin_card, bg=self.p.surface)
        self.tab_row.pack(fill="x", padx=12)
        tk.Label(self.plugin_card, text="FILTER", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", padx=12, pady=(8, 0))
        self.filter_box = tk.Entry(
            self.plugin_card,
            bg=self.p.void,
            fg=self.p.text3,
            insertbackground=self.p.text1,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.p.line,
            font=DATA,
        )
        self.filter_box.pack(fill="x", padx=12, pady=(2, 8), ipady=4)
        self.filter_box.insert(0, FILTER_HINT)
        self.filter_box.bind("<FocusIn>", self._focus_filter)
        self.filter_box.bind("<FocusOut>", self._blur_filter)
        self.filter_box.bind("<KeyRelease>", lambda _event: self._draw_list())
        list_scroll, self.list_body = scroll_list(self.plugin_card, self.p)
        list_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        detail_scroll, detail_body = scroll_list(centre, self.p, height=500)
        detail_scroll.pack(fill='both', expand=True)
        self.summary = _card(detail_body, self.p)
        self.summary.pack(fill="x", pady=(0, 8))
        self.detail = _card(detail_body, self.p)
        self.detail.pack(fill="both", expand=True)

        self.used_card = _card(right, self.p)
        self.used_card.pack(fill="x", pady=(0, 8))
        used_head = tk.Frame(self.used_card, bg=self.p.surface)
        used_head.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(used_head, text="USED BY", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        self.used_count = tk.Label(used_head, text="00", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.used_count.pack(side="right")
        self.used_body = tk.Frame(self.used_card, bg=self.p.surface)
        self.used_body.pack(fill="x", padx=12, pady=(0, 10))

        self.agent_card = _card(right, self.p)
        self.agent_card.pack(fill="x")
        agent_head = tk.Frame(self.agent_card, bg=self.p.surface)
        agent_head.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(agent_head, text="AGENT HEALTH", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        self.agent_state = tk.Label(agent_head, text="LIVE", bg=self.p.surface, fg=self.p.cyan, font=DATA)
        self.agent_state.pack(side="right")
        self.agent_cpu_label = self._meter(self.agent_card, "AGENT CPU")
        self.agent_calls_label = self._meter(self.agent_card, "API CALLS / MIN")
        self.agent_note = tk.Label(
            self.agent_card,
            text="",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
            wraplength=200,
            justify="left",
        )
        self.agent_note.pack(anchor="w", padx=12, pady=(4, 12))

        self._draw_tabs()
        self._draw_list()
        self._draw_center()
        self._draw_used()
        self._subtitle()

    def _meter(self, parent: tk.Frame, caption: str) -> tk.Label:
        row = tk.Frame(parent, bg=self.p.surface)
        row.pack(fill="x", padx=12, pady=2)
        tk.Label(row, text=caption, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="left")
        value = tk.Label(row, text="—", bg=self.p.surface, fg=self.p.text1, font=DATA)
        value.pack(side="right")
        bar = tk.Canvas(parent, width=200, height=8, bg=self.p.void, highlightthickness=0)
        bar.pack(padx=12, pady=(0, 4), anchor="w")
        value.bar = bar
        return value

    def _draw_tabs(self) -> None:
        for child in self.tab_row.winfo_children():
            child.destroy()
        monitor = self.library.view('system-monitor').plugin
        others = [row for row in self.library.views() if row.plugin.id != "system-monitor"]
        self._tab_button("monitor", "SYSTEM MONITOR", len(monitor.fields)).pack(side="left", fill="x", expand=True)
        self._tab_button("api", "API PLUGINS", len(others)).pack(side="left", fill="x", expand=True)
        self.plugin_count.configure(text=f"{len(self.library.views()):02d}")

    def _tab_button(self, tab: str, text: str, count: int) -> tk.Frame:
        chosen = self.tab == tab
        frame = tk.Frame(self.tab_row, bg=self.p.surface)
        button = tk.Button(
            frame,
            text=f"{text}\n· {count}",
            command=lambda name=tab: self.show_tab(name),
            bg=self.p.surface,
            fg=self.p.text1 if chosen else self.p.text3,
            activebackground=self.p.raised,
            activeforeground=self.p.text1,
            relief="flat",
            borderwidth=0,
            font=DATA,
            justify="center",
        )
        button.pack(fill="x")
        mark = tk.Frame(frame, bg=self.p.text1 if chosen else self.p.surface, height=2)
        mark.pack(fill="x")
        return frame

    def _draw_list(self) -> None:
        for child in self.list_body.winfo_children():
            child.destroy()
        self._value_labels = {}
        query = self._query()
        if self.tab == "monitor":
            self._draw_monitor_list(query)
            return
        for row in self.library.views():
            if row.plugin.id == "system-monitor":
                continue
            blob = " ".join([row.plugin.name, *(item.display for item in row.fields)])
            if query and query not in blob.upper():
                continue
            self._plugin_row(row.plugin.id, row.fields[0].field.id, row.plugin.name, row.plugin.version)

    def _draw_monitor_list(self, query: str) -> None:
        view = self.library.view("system-monitor")
        group = None
        for item in view.fields:
            blob = f"{item.display} {item.field.group} {item.field.label}"
            if query and query not in blob.upper():
                continue
            if item.field.group != group:
                group = item.field.group
                tk.Label(self.list_body, text=group, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", pady=(6, 0))
            self._sensor_row(item)

    def _sensor_row(self, item) -> None:
        selected = self.selected == ("system-monitor", item.field.id)
        bg = self.p.raised if selected else self.p.surface
        row = tk.Frame(self.list_body, bg=bg)
        row.pack(fill="x", pady=1)
        tk.Label(row, text=item.display, bg=bg, fg=self.p.text1, font=DATA).pack(side="left", padx=4, pady=2)
        value = tk.Label(row, text="", bg=bg, fg=self.p.text2, font=DATA)
        value.pack(side="right", padx=4)
        self._value_labels[item.field.id] = value
        for widget in (row, *row.winfo_children()):
            widget.bind("<Button-1>", lambda _event, field_id=item.field.id: self.select("system-monitor", field_id))

    def _plugin_row(self, plugin_id: str, field_id: str, name: str, version: str) -> None:
        selected = self.selected[0] == plugin_id
        bg = self.p.raised if selected else self.p.surface
        row = tk.Frame(self.list_body, bg=bg)
        row.pack(fill="x", pady=1)
        tk.Label(row, text=name, bg=bg, fg=self.p.text1, font=DATA).pack(side="left", padx=4, pady=2)
        tk.Label(row, text=version, bg=bg, fg=self.p.text3, font=DATA).pack(side="right", padx=4)
        for widget in (row, *row.winfo_children()):
            widget.bind("<Button-1>", lambda _event, ident=plugin_id, field=field_id: self.select(ident, field))

    def _draw_center(self) -> None:
        self._loading = True
        for child in self.summary.winfo_children():
            child.destroy()
        for child in self.detail.winfo_children():
            child.destroy()
        plugin_id, field_id = self.selected
        view = self.library.view(plugin_id)
        item = next(field for field in view.fields if field.field.id == field_id)
        self.enabled_var.set(view.enabled)
        self._summary(view)
        self._detail(view, item)
        self._loading = False

    def _summary(self, view) -> None:
        self.weather_panel = None
        head = tk.Frame(self.summary, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(10, 0))
        tk.Label(head, text=view.plugin.name, bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        if view.plugin.bundled:
            _badge(head, self.p, "BUNDLED").pack(side="left", padx=6)
        if view.plugin.default:
            _badge(head, self.p, "DEFAULT").pack(side="left")
        self.summary_meta = tk.Label(self.summary, text="", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.summary_meta.pack(anchor="w", padx=12)
        if view.plugin.id == 'weather':
            from ax206_dashboard.weather_ui import WeatherPanel
            self.weather_panel = WeatherPanel(self.summary, self)
            self.weather_panel.pack(fill='x', padx=12, pady=(8, 4))
        self.ipv6_row = None
        if view.plugin.id == 'system-monitor':
            self.ipv6_var.set(self.library.include_ipv6)
            self.ipv6_row = CheckRow(self.summary, self.p, self.ipv6_var, 'INCLUDE IPv6', self._toggle_ipv6)
            self.ipv6_row.pack(fill='x', padx=12, pady=(8, 0))
        tk.Label(self.summary, text="WIDGETS PROVIDED", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", padx=12, pady=(6, 0))
        chips_scroll, chips = scroll_list(self.summary, self.p, height=72)
        chips_scroll.pack(fill="x", padx=12, pady=4)
        for index, item in enumerate(view.fields):
            chip = _badge(chips, self.p, item.display)
            chip.grid(row=index // 4, column=index % 4, sticky="w", padx=(0, 4), pady=2)
            chip.bind(
                "<Button-1>",
                lambda _event, ident=view.plugin.id, field_id=item.field.id: self.select(ident, field_id),
            )
        actions = tk.Frame(self.summary, bg=self.p.surface)
        actions.pack(fill="x", padx=12, pady=(4, 10))
        self.enabled_row = CheckRow(actions, self.p, self.enabled_var, "ENABLED", self._toggle_enabled)
        self.enabled_row.pack(side="left")
        self.uninstall_button = self.shell._button(actions, "UNINSTALL", self._uninstall, small=True)
        self.uninstall_button.pack(side="right")

    def _toggle_ipv6(self):
        error = self.library.set_include_ipv6(self.ipv6_var.get())
        if error:
            self._tell(error)
        self._paint()
        self._refresh_designer()
        self._push_designer()

    def _detail(self, view, item) -> None:
        head = tk.Frame(self.detail, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(10, 0))
        self.detail_title = tk.Label(head, text=item.display, bg=self.p.surface, fg=self.p.text1, font=TITLE)
        self.detail_title.pack(side="left")
        place = item.field.group or view.plugin.origin
        tk.Label(head, text=place, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="right")
        current = tk.Frame(self.detail, bg=self.p.surface)
        current.pack(fill="x", padx=12, pady=(8, 0))
        tk.Label(current, text="CURRENT", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
        figures = tk.Frame(current, bg=self.p.surface)
        figures.pack(fill="x")
        self.value_label = tk.Label(figures, text="—", bg=self.p.surface, fg=self.p.text1, font=FIGURE)
        self.value_label.pack(side="left")
        self.unit_label = tk.Label(figures, text=item.field.unit, bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.unit_label.pack(side="left", padx=4, pady=(12, 0))
        chart = tk.Frame(figures, bg=self.p.surface)
        chart.pack(side="right")
        tk.Label(chart, text="LAST 60 SAMPLES", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
        self.spark = tk.Canvas(chart, width=180, height=36, bg=self.p.surface, highlightthickness=0)
        self.spark.pack()
        ends = tk.Frame(chart, bg=self.p.surface)
        ends.pack(fill="x")
        self.min_label = tk.Label(ends, text="MIN —", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.min_label.pack(side="left")
        self.max_label = tk.Label(ends, text="MAX —", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.max_label.pack(side="right")
        self.text_value = None
        if item.field.kind == 'TEXT':
            self.value_label.pack_forget()
            self.unit_label.pack_forget()
            chart.pack_forget()
            text_box = tk.Frame(figures, bg=self.p.surface)
            text_box.pack(fill='x', expand=True)
            bar = StudioScrollbar(text_box, self.p, orient='vertical')
            bar.pack(side='right', fill='y')
            self.text_value = tk.Text(text_box, height=7, width=1, wrap='word', font=DATA,
                                      bg=self.p.void, fg=self.p.text1, relief='flat',
                                      yscrollcommand=bar.set, state='disabled')
            self.text_value.pack(side='left', fill='both', expand=True)
            bar.configure(command=self.text_value.yview)

        meta = tk.Frame(self.detail, bg=self.p.surface)
        meta.pack(fill="x", padx=12, pady=8)
        self.hardware_label = self._meta(meta, "HARDWARE", 0, 0)
        self.path_label = self._meta(meta, "SENSOR PATH", 0, 1)
        self.unit_meta = self._meta(meta, "UNIT", 0, 2)
        self.provider_label = self._meta(meta, "PROVIDER", 1, 0)
        self.sampled_label = self._meta(meta, "SAMPLED", 1, 1)
        self.status_label = self._meta(meta, "STATUS", 1, 2)

        form = tk.Frame(self.detail, bg=self.p.surface)
        form.pack(fill="x", padx=12, pady=(0, 12))
        name_box = tk.Frame(form, bg=self.p.surface)
        name_box.pack(side="left", fill="x", expand=True, padx=(0, 8))
        tk.Label(name_box, text="DISPLAY NAME", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
        self.name_entry = tk.Entry(
            name_box,
            bg=self.p.void,
            fg=self.p.text1,
            insertbackground=self.p.text1,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.p.line,
            font=DATA,
        )
        self.name_entry.pack(fill="x", ipady=4, pady=(2, 0))
        self.name_entry.insert(0, item.display)
        self.name_entry.bind("<FocusOut>", lambda _event: self._save_field())
        self.name_entry.bind("<Return>", lambda _event: self._save_field())
        smooth = tk.Frame(form, bg=self.p.surface)
        smooth.pack(side="left", fill="x", expand=True)
        tk.Label(smooth, text="SMOOTHING", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
        self.smoothing.set(item.smoothing)
        self.smooth_menu = tk.OptionMenu(smooth, self.smoothing, *SMOOTHING)
        self.smooth_menu.configure(bg=self.p.void, fg=self.p.text1, highlightthickness=0, font=DATA)
        self.smooth_menu.pack(anchor="w", pady=(2, 0))
        interval = tk.Frame(self.detail, bg=self.p.surface)
        interval.pack(fill="x", padx=12, pady=(0, 8))
        tk.Label(interval, text="SAMPLE EVERY", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="left")
        self.sample_entry = tk.Entry(
            interval,
            width=8,
            bg=self.p.void,
            fg=self.p.text1,
            insertbackground=self.p.text1,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.p.line,
            font=DATA,
        )
        self.sample_entry.pack(side="right")
        self.sample_entry.insert(0, str(item.sample_ms))
        if view.plugin.id == 'weather':
            self.sample_entry.configure(state='disabled')
            self.smooth_menu.configure(state='disabled')
        self.sample_entry.bind("<FocusOut>", lambda _event: self._save_field())
        self.sample_entry.bind("<Return>", lambda _event: self._save_field())
        self.picker_var.set(item.picker)
        self.picker_row = CheckRow(self.detail, self.p, self.picker_var, "SHOW IN WIDGET PICKER", self._save_field)
        self.picker_row.pack(anchor="w", padx=12, pady=(0, 12))

    def _meta(self, parent: tk.Frame, caption: str, row: int, column: int) -> tk.Label:
        cell = tk.Frame(parent, bg=self.p.surface)
        cell.grid(row=row, column=column, sticky="nw", padx=(0, 12), pady=2)
        tk.Label(cell, text=caption, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
        value = tk.Label(cell, text="—", bg=self.p.surface, fg=self.p.text1, font=DATA, wraplength=160, justify="left")
        value.pack(anchor="w")
        return value

    def _paint(self) -> None:
        self._subtitle()
        if self.weather_panel is not None and self.weather_panel.winfo_exists():
            self.weather_panel.refresh()
        plugin_id, field_id = self.selected
        view = self.library.view(plugin_id)
        item = next(field for field in view.fields if field.field.id == field_id)
        reading = self._shown_reading(view.plugin.id, item)
        if self.tab == "monitor":
            monitor = self.library.view("system-monitor")
            for field in monitor.fields:
                label = self._value_labels.get(field.field.id)
                if label is None:
                    continue
                current = self._shown_reading("system-monitor", field)
                unit = f" {field.field.unit}" if field.field.unit and current.value != "—" else ""
                value = current.value
                if field.field.kind == 'TEXT':
                    first = value.splitlines()[0] if value else '—'
                    value = first[:60] + (' …' if '\n' in value or len(first) > 60 else '')
                label.configure(text=f"{value}{unit}")
        if hasattr(self, "value_label"):
            self.value_label.configure(text=reading.value)
            if self.text_value is not None and self.text_value.get('1.0', 'end-1c') != reading.value:
                position = self.text_value.yview()[0]
                self.text_value.configure(state='normal')
                self.text_value.delete('1.0', 'end')
                self.text_value.insert('1.0', reading.value)
                self.text_value.configure(state='disabled')
                self.text_value.yview_moveto(position)
            self.unit_label.configure(text=item.field.unit)
            self.min_label.configure(text=f"MIN {reading.minimum}")
            self.max_label.configure(text=f"MAX {reading.maximum}")
            self.hardware_label.configure(text=reading.hardware)
            self.path_label.configure(text=reading.path or "—")
            self.unit_meta.configure(text=item.field.unit or "—")
            self.provider_label.configure(text=reading.provider)
            self.sampled_label.configure(text=f"EVERY {item.sample_ms} MS")
            self.status_label.configure(text=f"● {reading.status}")
            _spark(self.spark, reading.history, self.p.cyan)
            origin = reading.provider if reading.status == "READING" else view.plugin.origin
            self.summary_meta.configure(text=f"{view.plugin.version} · {len(view.fields)} SENSORS · {origin}")
        self._paint_agent()
        self._draw_used()

    def _shown_reading(self, plugin_id: str, item) -> Reading:
        reading = self.library.reading(plugin_id, item.field.id)
        if not isinstance(reading, Reading):
            if plugin_id == 'weather':
                from ax206_dashboard.weather import weather_reading
                return weather_reading(self._weather_state)
            return Reading(item.field.value or "—", None, 0, "EXAMPLE", "—", item.field.path, view_origin(plugin_id), (), "—", "—")
        value = displayed_value(reading, item.smoothing)
        if value == reading.value:
            return reading
        return Reading(
            value,
            reading.number,
            reading.decimals,
            reading.status,
            reading.hardware,
            reading.path,
            reading.provider,
            reading.history,
            reading.minimum,
            reading.maximum,
        )

    def _paint_agent(self) -> None:
        self.agent_cpu_label.configure(text=f"{self._agent_cpu} %")
        self.agent_calls_label.configure(text=self._calls)
        self.agent_note.configure(text=self._provider_line)
        _bar(self.agent_cpu_label.bar, self._agent_cpu, self.p)
        _bar(self.agent_calls_label.bar, self._calls, self.p, cap=30)
        live = self._agent_cpu != "—" or self._calls not in ("", "0")
        self.agent_state.configure(text="LIVE" if live else "IDLE", fg=self.p.cyan if live else self.p.text3)

    def _draw_used(self) -> None:
        if not hasattr(self, "used_body"):
            return
        hits = self._used_widgets()
        signature = (self.selected, tuple((item.get('id'), item.get('label'), item.get('kind')) for item in hits))
        if getattr(self, '_used_signature', None) == signature:
            return
        self._used_signature = signature
        for child in self.used_body.winfo_children():
            child.destroy()
        self.used_count.configure(text=f"{len(hits):02d}")
        if not hits:
            tk.Label(self.used_body, text="NO DASHBOARD USES THIS SENSOR", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
            return
        for widget in hits:
            row = tk.Frame(self.used_body, bg=self.p.surface)
            row.pack(fill="x", pady=1)
            tk.Label(row, text=f"CANVAS · {widget.get('label', '')}", bg=self.p.surface, fg=self.p.text1, font=DATA).pack(side="left")
            tk.Label(row, text=str(widget.get("kind", "")), bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="right")

    def _used_widgets(self) -> list[dict]:
        page = getattr(self.shell, "designer_page", None)
        if page is None:
            return []
        plugin_id, field_id = self.selected
        try:
            item = next(field for field in self.library.view(plugin_id).fields if field.field.id == field_id)
        except (KeyError, StopIteration):
            return []
        hits = []
        from ax206_dashboard.compound import leaf_paths
        for parent in page.widgets:
            for path in leaf_paths([parent]):
                widget = path[-1]
                same_source = item.field.source in (widget.get('source'), widget.get('secondary_source'))
                if parent.get('kind') == 'COMPOUND':
                    same_source = same_source and widget.get('plugin') in ('', plugin_id,
                        'basic' if item.field.source == 'HOST NAME' and plugin_id == 'system-monitor' else plugin_id)
                same_plugin = parent.get('kind') != 'COMPOUND' and widget.get("plugin") == plugin_id and widget.get("label") in (item.display, item.field.label)
                if same_source or same_plugin:
                    hits.append(dict(widget, label=' / '.join(node['label'] for node in path)) if parent.get('kind') == 'COMPOUND' else widget)
        return hits

    def _toggle_enabled(self) -> None:
        if self._loading:
            return
        error = self.library.set_enabled(self.selected[0], bool(self.enabled_var.get()))
        self._tell(error or "")
        if self.selected[0] == 'weather':
            self.weather_changed()
        self._refresh_designer()

    def _uninstall(self) -> None:
        error = self.library.remove(self.selected[0])
        if error:
            self._tell(error)
            return
        self._tell("Plugin removed.")
        self.selected = ("system-monitor", "cpu-load")
        self.tab = "monitor"
        self._draw_tabs()
        self._draw_list()
        self._draw_center()
        self._refresh_designer()

    def _save_field(self) -> None:
        if self._loading or not hasattr(self, "name_entry"):
            return
        plugin_id, field_id = self.selected
        text = self.sample_entry.get()
        digits = "".join(character for character in text if character.isdigit())
        sample = int(digits) if digits else 0
        error = self.library.set_field(
            plugin_id,
            field_id,
            display=self.name_entry.get(),
            smoothing=self.smoothing.get(),
            sample_ms=sample,
            picker=bool(self.picker_var.get()),
        )
        self._tell(error or "")
        if error:
            return
        self._draw_list()
        self._refresh_designer()
        self._paint()

    def _subtitle(self) -> None:
        count = len(self.library.views())
        host = platform.system().upper() or "HOST"
        self.subtitle.configure(text=f"{count} PLUGINS · SYSTEM MONITOR BUNDLED · LOCAL SAMPLER ON {host}")

    def _push_designer(self) -> None:
        page = getattr(self.shell, "designer_page", None)
        if page is None or not hasattr(page, "apply_sensor_values"):
            return
        values = {}
        histories = {}
        numbers = {}
        fields = self.library.view('system-monitor').fields + self.library.view('weather').fields
        for item in fields:
            field = item.field
            reading = self.library.reading('weather' if field.id == 'outdoor' else 'system-monitor', field.id)
            if isinstance(reading, Reading):
                values[field.source] = displayed_value(reading, item.smoothing)
                histories[field.source] = reading.history
                numbers[field.source] = reading.number
        from ax206_dashboard.network_display import interface_contexts
        page.apply_sensor_values(values, histories, numbers, network=interface_contexts(fields, values), weather=self._weather_state)

    def _refresh_designer(self) -> None:
        page = getattr(self.shell, "designer_page", None)
        if page is not None and hasattr(page, "refresh_catalog"):
            page.refresh_catalog()

    def _open_install(self, title: str) -> None:
        root = self.parent.winfo_toplevel()
        dialog = tk.Toplevel(root)
        dialog.title(title)
        dialog.configure(bg=self.p.bg)
        dialog.transient(root)
        tk.Label(dialog, text=title, bg=self.p.bg, fg=self.p.text1, font=NAV).pack(anchor="w", padx=16, pady=(12, 4))
        tk.Label(
            dialog,
            text=self.library.official_note(),
            bg=self.p.bg,
            fg=self.p.text2,
            font=DATA,
            wraplength=360,
            justify="left",
        ).pack(anchor="w", padx=16)
        tk.Label(
            dialog,
            text="A plugin zip has plugin.json at the top. The file is data. It is not run.",
            bg=self.p.bg,
            fg=self.p.text3,
            font=DATA,
            wraplength=360,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(4, 8))

        def pick() -> None:
            chosen = filedialog.askopenfilename(
                parent=dialog,
                title=title,
                filetypes=[("Plugin zip", "*.zip")],
            )
            dialog.destroy()
            if chosen:
                self.install_zip(Path(chosen))

        self.shell._button(dialog, "INSTALL FROM ZIP", pick, small=True).pack(anchor="w", padx=16, pady=(0, 12))
        self.report_official()

    def _tell(self, text: str) -> None:
        if hasattr(self, "notice"):
            self.notice.configure(text=text, fg=self.p.amber)
        status = getattr(self.shell, "status", None)
        if status is not None and text:
            status.configure(text=text)

    def _query(self) -> str:
        text = self.filter_box.get().strip()
        if text == FILTER_HINT:
            return ""
        return text.upper()

    def _focus_filter(self, _event) -> None:
        if self.filter_box.get() == FILTER_HINT:
            self.filter_box.delete(0, "end")
            self.filter_box.configure(fg=self.p.text1)

    def _blur_filter(self, _event) -> None:
        if not self.filter_box.get().strip():
            self.filter_box.insert(0, FILTER_HINT)
            self.filter_box.configure(fg=self.p.text3)
            self._draw_list()


def view_origin(plugin_id: str) -> str:
    if plugin_id == "system-monitor":
        return "LOCAL SENSORS"
    return "API"


def _installed_id(path: Path) -> str | None:
    try:
        from ax206_dashboard.plugins import _read_zip

        return _read_zip(Path(path)).id
    except ValueError:
        return None


def _card(parent: tk.Misc, palette) -> tk.Frame:
    return tk.Frame(parent, bg=palette.surface, highlightthickness=1, highlightbackground=palette.line)


def _badge(parent: tk.Misc, palette, text: str) -> tk.Label:
    return tk.Label(parent, text=text, bg=palette.void, fg=palette.cyan, font=DATA, padx=4, pady=1)


def _spark(canvas: tk.Canvas, history: tuple[float, ...], colour: str) -> None:
    canvas.delete("all")
    if len(history) < 2:
        return
    width = int(canvas.cget("width"))
    height = int(canvas.cget("height"))
    low = min(history)
    high = max(history)
    span = high - low or 1
    step = (width - 4) / (len(history) - 1)
    points: list[float] = []
    for index, value in enumerate(history):
        points.append(2 + index * step)
        points.append(height - 4 - ((value - low) / span) * (height - 8))
    canvas.create_line(*points, fill=colour, width=1)


def _bar(canvas: tk.Canvas, text: str, palette, cap: int = 100) -> None:
    canvas.delete("all")
    canvas.configure(bg=palette.void)
    digits = "".join(character for character in str(text) if character.isdigit())
    if not digits:
        return
    ratio = min(1.0, int(digits) / cap)
    width = int(canvas.cget("width"))
    canvas.create_rectangle(0, 0, max(1, int(width * ratio)), 8, fill=palette.cyan, outline="")
