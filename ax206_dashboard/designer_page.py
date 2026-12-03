"""Designer page. Widgets come from the bundled data-source plugins."""

from __future__ import annotations

import tkinter as tk
import json
import uuid
from dataclasses import replace

from PIL import Image, ImageDraw, ImageTk

from ax206_dashboard.dashboard_art import DESIGN_H, DESIGN_W, default_widgets
from ax206_dashboard.editor_history import EditorHistory
from ax206_dashboard.plugins import bundled_plugins, field_sources, find_field
from ax206_dashboard.present import scale_brightness
from ax206_dashboard.render import frame_image, render_dashboard
from ax206_dashboard.scroll_list import scroll_list
from ax206_dashboard.scrollbar import StudioScrollbar
from ax206_dashboard.settings_ui import CheckRow
from ax206_dashboard.theme import register_brand_fonts

DATA = ("Share Tech Mono", 9)
NAV = ("Rajdhani", 11, "bold")
FIELD = ("JetBrains Mono", 10)
ZOOMS = (100, 125, 150, 200)
ACCENTS = (("WHITE", "#e8ecef"), ("CYAN", "#7fe7ff"), ("AMBER", "#ffc857"))
SEARCH_HINT = "CPU, TEMP, CLOCK…"


class DesignerPage:
    def __init__(self, parent: tk.Frame, shell, toolbar_parent=None) -> None:
        register_brand_fonts()
        self.shell = shell
        self.p = shell.p
        self.widgets = default_widgets()
        self.canvas_entry = None
        self.canvas_name = 'Untitled'
        self._saved_canvas_signature = None
        self.selected = "w1"
        self.selection = {'w1'}
        self.zoom = 125
        self.grid = tk.BooleanVar(value=True)
        self.guides = tk.BooleanVar(value=True)
        self.snap = tk.BooleanVar(value=True)
        self._boxes: list[dict] = []
        self._view = (600, 400)
        self._drag = None
        self._catalog_drag = None
        self._catalog_pending = False
        self.history = EditorHistory()
        self._sensor_feed = None
        self._network_contexts = {}
        self._weather_snapshot = None
        self._close: tuple[float, float, float] | None = None
        self._loading = False
        self._backlight = 100
        self._portrait = False
        self._tab = "data"
        self._open = {plugin.id: plugin.default for plugin in bundled_plugins()}
        self.add_buttons: dict[str, tk.Button] = {}
        self.remove_buttons: dict[str, tk.Button] = {}

        self.shell.target_name = tk.StringVar(value="")
        page = parent
        bar = _card(page if toolbar_parent is None else toolbar_parent, self.p)
        bar.pack(fill="x", padx=24, pady=(16, 8))
        canvas_head = tk.Frame(bar, bg=self.p.surface)
        canvas_head.pack(fill='x', padx=12, pady=(12, 6))
        tk.Label(canvas_head, text='CANVAS', bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side='left', padx=(0, 8))
        self.canvas_title = tk.Label(canvas_head, text='Untitled', bg=self.p.surface, fg=self.p.text1, font=NAV, width=28, anchor='w')
        self.canvas_title.pack(side='left', fill='x', expand=True)
        modes = tk.Frame(canvas_head, bg=self.p.void, padx=2, pady=2)
        modes.pack(side='right')
        self.mode_buttons = {}
        if toolbar_parent is not None:
            self.mode_buttons['edit'] = shell._button(modes, 'EDIT', lambda: shell.set_workspace_mode('edit'))
            self.mode_buttons['edit'].pack(side='left')
        self.preview_button = shell._button(modes, 'PREVIEW', lambda: shell.show('preview'))
        self.mode_buttons['preview'] = self.preview_button
        self.preview_button.pack(side='left')
        files = tk.Frame(bar, bg=self.p.surface)
        files.pack(fill='x', padx=12, pady=(0, 10))
        self.save_button = shell._button(files, 'SAVE', self.save_canvas, small=True)
        self.save_button.pack(side='left')
        self.save_as_button = shell._button(files, 'SAVE AS…', lambda: self.save_canvas(save_as=True), small=True)
        self.save_as_button.pack(side='left', padx=6)
        self.load_button = shell._button(files, 'OPEN CANVAS…', self.open_canvases, small=True)
        self.load_button.pack(side='left')
        self.templates_button = shell._button(files, 'CHOOSE TEMPLATE…', self._templates, small=True)
        self.templates_button.pack(side='left', padx=6)
        self.save_template_button = shell._button(files, 'SAVE AS TEMPLATE · DEV', self.save_template, small=True)
        self.save_template_button.pack(side='left', padx=(12, 0))
        tk.Frame(bar, bg=self.p.line, height=1).pack(fill='x', padx=12)
        top = tk.Frame(bar, bg=self.p.surface)
        top.pack(fill='x', padx=12, pady=10)
        tk.Label(top, text='DEVICE', bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side='left')
        self.shell.target_menu = tk.OptionMenu(top, self.shell.target_name, '')
        self.shell.target_menu.configure(bg=self.p.void, fg=self.p.text1, highlightthickness=0, font=DATA, activebackground=self.p.raised)
        self.shell.target_menu.pack(side='left', padx=8)
        self.shell.link = tk.Label(top, text='NO TARGET', bg=self.p.surface, fg=self.p.amber, font=DATA)
        self.shell.link.pack(side='left')
        self.meta = tk.Label(top, text='', bg=self.p.surface, fg=self.p.text2, font=DATA)
        self.meta.pack(side='left', padx=8)
        self.push_button = shell._button(top, '↑  PUSH TO DISPLAY', shell._push_target)
        self.push_button.pack(side='left', padx=8)
        shell._button(top, 'STOP UPDATES', lambda: shell._stop_live()).pack(side='left')
        self.live_status = tk.Label(top, text='UPDATES STOPPED', bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.live_status.pack(side='right')

        body = tk.Frame(page, bg=self.p.bg)
        body.pack(fill="both", expand=True, padx=24, pady=(0, 16))
        left = tk.Frame(body, bg=self.p.bg, width=260)
        left.pack(side="left", fill="y", padx=(0, 12))
        left.pack_propagate(False)
        self._build_library(left)
        self._build_layers(left)

        centre = _card(body, self.p)
        centre.pack(side="left", fill="both", expand=True, padx=(0, 12))
        head = tk.Frame(centre, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 0))
        tk.Label(head, text="CANVAS", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        self.header_name = tk.Label(head, text="480×320", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.header_name.pack(side="right")
        tools = tk.Frame(head, bg=self.p.surface)
        tools.pack(side="left", padx=12)
        shell._button(tools, "−", lambda: self._step_zoom(-1), small=True).pack(side="left")
        self.zoom_label = tk.Label(tools, text="125%", bg=self.p.surface, fg=self.p.text1, font=DATA)
        self.zoom_label.pack(side="left", padx=6)
        shell._button(tools, "+", lambda: self._step_zoom(1), small=True).pack(side="left")
        view_row = tk.Frame(centre, bg=self.p.surface)
        view_row.pack(fill='x', padx=12, pady=(8, 0))
        self.edit_tools = tk.Frame(view_row, bg=self.p.surface)
        self.edit_tools.pack(side='left')
        self.view_toggles = {}
        for name, variable, label, command in (
            ('grid', self.grid, 'GRID', self._redraw),
            ('snap', self.snap, 'SNAP 8 PX', lambda: None),
            ('guides', self.guides, 'GUIDES', self._redraw),
        ):
            button = tk.Checkbutton(
                self.edit_tools, text=label, variable=variable, command=command,
                indicatoron=False, bg=self.p.void, fg=self.p.text1,
                selectcolor=self.p.raised, activebackground=self.p.raised,
                activeforeground=self.p.text1, relief='sunken', offrelief='flat',
                borderwidth=1, highlightthickness=1, highlightbackground=self.p.line,
                highlightcolor=self.p.cyan, padx=8, pady=4, font=DATA, takefocus=True,
            )
            button.pack(side='left', padx=(0, 6))
            self.view_toggles[name] = button
            variable.trace_add('write', lambda *_args: self._paint_view_toggles())
        self._paint_view_toggles()
        history_row = tk.Frame(centre, bg=self.p.surface)
        history_row.pack(fill='x', padx=12, pady=(6, 0))
        self.history_tools = tk.Frame(history_row, bg=self.p.surface)
        self.history_tools.pack(side='left')
        self.undo_button = shell._button(self.history_tools, '↶ UNDO', self.undo, small=True)
        self.undo_button.pack(side='left', padx=(0, 6))
        self.redo_button = shell._button(self.history_tools, '↷ REDO', self.redo, small=True)
        self.redo_button.pack(side='left')
        chips = tk.Frame(centre, bg=self.p.surface)
        chips.pack(fill="x", padx=12, pady=8)
        self.example_chip = _chip(chips, self.p, "EXAMPLE DATA", self.p.amber)
        self.example_chip.pack(side="left")
        self.count_chip = _chip(chips, self.p, "8 WIDGETS", self.p.text2)
        self.count_chip.pack(side="left", padx=8)
        self.xy = tk.Label(chips, text="X  8  ·  Y  22", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.xy.pack(side="right")
        self._build_arrange(centre)
        self.shell.designer_lcd = tk.Frame(centre, bg=self.p.void)
        self.shell.designer_lcd.pack(padx=12)
        self.canvas = tk.Canvas(
            self.shell.designer_lcd, width=600, height=400, bg="#07080a", highlightthickness=0, takefocus=True
        )
        self.canvas.pack()
        scroll = StudioScrollbar(self.shell.designer_lcd, self.p, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=scroll.set)
        scroll.pack(fill="x")
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        for key, dx, dy in (('Left', -1, 0), ('Right', 1, 0), ('Up', 0, -1), ('Down', 0, 1)):
            self.canvas.bind('<' + key + '>', lambda event, dx=dx, dy=dy: self._nudge(event, dx, dy))
        self.canvas.bind('<Control-a>', self._select_all)
        self.canvas.bind('<Control-g>', lambda event: self._group_shortcut(False))
        self.canvas.bind('<Control-Shift-G>', lambda event: self._group_shortcut(True))
        self.canvas.bind("<Delete>", self._on_delete)
        self.canvas.bind("<BackSpace>", self._on_delete)
        toplevel = parent.winfo_toplevel()
        toplevel.bind("<Delete>", self._on_delete, add="+")
        toplevel.bind("<BackSpace>", self._on_delete, add="+")
        toplevel.bind('<Control-z>', self._history_shortcut, add='+')
        toplevel.bind('<Control-y>', lambda event: self._history_shortcut(event, True), add='+')
        toplevel.bind('<Control-Shift-Z>', lambda event: self._history_shortcut(event, True), add='+')
        toplevel.bind('<Escape>', self._cancel_catalog_drag, add='+')
        self.footer = tk.Label(
            centre,
            text="VID 1908 · PID 0102 · 480×320 · RGB565",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
        )
        self.footer.pack(anchor="w", padx=12, pady=8)

        right = _card(body, self.p)
        right.pack(side="right", fill="y")
        right.configure(width=260)
        self._build_inspector(right)

        self._displays: list[dict] = []
        self.shell.target_name.trace_add("write", self._on_target)
        self._redraw()
        self._mark_canvas_saved()

    def fill(self, data: dict) -> None:
        self._displays = list(data.get("displays") or [])
        menu = self.shell.target_menu["menu"]
        menu.delete(0, "end")
        if not self._displays:
            self.shell.target_name.set("")
        for item in self._displays:
            menu.add_command(label=_pretty(item), command=lambda name=item["name"]: self.shell.target_name.set(name))
        self._on_target()

    def sync(self, item: dict | None) -> None:
        self._portrait = bool(item and item.get("orientation") in (90, 270))
        if item is None or "present" not in item:
            self.shell.link.configure(text="NO TARGET", fg=self.p.amber)
            self.meta.configure(text="")
            self._backlight = 100
            self.footer.configure(text="VID 1908 · PID 0102 · 480×320 · RGB565")
        elif item["present"]:
            portrait = item.get("orientation") in (90, 270)
            geometry = "320 × 480 · PORTRAIT · RGB565" if portrait else "480 × 320 · LANDSCAPE · RGB565"
            self.shell.link.configure(text="CONNECTED", fg=self.p.cyan)
            self.meta.configure(text=geometry)
            self._backlight = int(item["backlight"]) if "backlight" in item else 100
            self.footer.configure(text=f"VID 1908 · PID 0102 · 480×320 · RGB565 · BACKLIGHT {self._backlight}%")
        else:
            self.shell.link.configure(text="OFFLINE", fg=self.p.amber)
            self.meta.configure(text="")
            self._backlight = 100
            self.footer.configure(text="VID 1908 · PID 0102 · 480×320 · RGB565")
        name = self.shell.target_name.get()
        geometry = "320×480" if self._portrait else "480×320"
        self.header_name.configure(text=f"{name}   {geometry}" if name else geometry)
        self._redraw()

    def _on_target(self, *_args) -> None:
        name = self.shell.target_name.get()
        item = next((row for row in self._displays if row["name"] == name), None)
        self.sync(item)

    def _build_library(self, parent: tk.Frame) -> None:
        card = _card(parent, self.p)
        card.pack(fill="x", pady=(0, 12))
        head = tk.Frame(card, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(head, text="WIDGETS", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        self.plugin_count = tk.Label(head, text="", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.plugin_count.pack(side="right")
        tk.Label(card, text="FIND A WIDGET", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", padx=12)
        self.search = tk.Entry(
            card,
            bg=self.p.void,
            fg=self.p.text3,
            insertbackground=self.p.text1,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.p.line,
            font=DATA,
        )
        self.search.pack(fill="x", padx=12, pady=(2, 8), ipady=4)
        self.search.insert(0, SEARCH_HINT)
        self.search.bind("<FocusIn>", self._focus_search)
        self.search.bind("<FocusOut>", self._blur_search)
        self.search.bind("<KeyRelease>", lambda _event: self._draw_plugins())
        plugin_scroll, self.plugin_body = scroll_list(card, self.p, height=320)
        plugin_scroll.pack(fill="x", padx=8)
        links = tk.Frame(card, bg=self.p.surface)
        links.pack(fill="x", padx=12, pady=(8, 0))
        add_plugin = tk.Label(links, text="+ ADD PLUGIN", bg=self.p.surface, fg=self.p.cyan, font=DATA, cursor="hand2")
        add_plugin.pack(side="left")
        add_plugin.bind("<Button-1>", lambda _event: self._note_plugins())
        new_widget = tk.Label(links, text="+ NEW WIDGET", bg=self.p.surface, fg=self.p.cyan, font=DATA, cursor="hand2")
        new_widget.pack(side="right")
        new_widget.bind("<Button-1>", lambda _event: self._add_field("basic", "host"))
        compound_links = tk.Frame(card, bg=self.p.surface)
        compound_links.pack(fill='x', padx=12, pady=(6, 0))
        self.shell._button(compound_links, 'NEW COMPOUND', self._new_compound, small=True).pack(fill='x')
        self.shell._button(compound_links, 'SAVED WIDGETS…', self._open_widgets, small=True).pack(fill='x', pady=3)
        self.plugin_note = tk.Label(card, text="", bg=self.p.surface, fg=self.p.text3, font=DATA, wraplength=220, justify="left")
        self.plugin_note.pack(anchor="w", padx=12)
        tk.Label(
            card,
            text="Click + to add, or drag a widget onto the canvas. Drag to move, use the corner to resize, × or Delete to remove.",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
            wraplength=220,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(4, 12))
        self._draw_plugins()

    def _build_layers(self, parent: tk.Frame) -> None:
        card = _card(parent, self.p)
        card.pack(fill="both", expand=True)
        head = tk.Frame(card, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(head, text="LAYERS", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        self.layer_count = tk.Label(head, text="08", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.layer_count.pack(side="right")
        self.layer_body = tk.Frame(card, bg=self.p.surface)
        self.layer_body.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def _build_inspector(self, parent: tk.Frame) -> None:
        head = tk.Frame(parent, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(head, text="INSPECTOR", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        self.inspector_id = tk.Label(head, text="GAUGE · w1", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.inspector_id.pack(side="right")
        tabs = tk.Frame(parent, bg=self.p.surface)
        tabs.pack(fill="x", padx=12)
        self._tabs = {}
        for name in ("data", "style", "layout"):
            button = tk.Button(
                tabs,
                text=name.upper(),
                command=lambda chosen=name: self._show_tab(chosen),
                bg=self.p.surface,
                fg=self.p.text1,
                activebackground=self.p.raised,
                relief="flat",
                font=DATA,
            )
            button.pack(side="left")
            self._tabs[name] = button
        self.empty = tk.Label(parent, text="Select a widget.", bg=self.p.surface, fg=self.p.text3, font=DATA)
        inspector_scroll, inspector_body = scroll_list(parent, self.p, height=540)
        inspector_scroll.pack(fill='both', expand=True)
        # The list canvas has an explicit width so its large default request
        # cannot squeeze the dashboard out of the workspace.
        next(child for child in inspector_scroll.winfo_children() if isinstance(child, tk.Canvas)).configure(width=250)
        self._forms = {
            "data": self._data_form(inspector_body),
            "style": self._style_form(inspector_body),
            "layout": self._layout_form(inspector_body),
        }
        self._show_tab("data")

    def _data_form(self, parent: tk.Frame) -> tk.Frame:
        frame = tk.Frame(parent, bg=self.p.surface)
        tk.Label(frame, text="DATA SOURCE", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", padx=12, pady=(8, 0))
        self.source = tk.StringVar()
        self.source_menu = tk.OptionMenu(frame, self.source, *self._source_names())
        self.source_menu.configure(bg=self.p.void, fg=self.p.text1, highlightthickness=0, font=DATA)
        self.source_menu.pack(fill="x", padx=12, pady=2)
        self.source.trace_add("write", self._on_source)
        self.compound_actions = tk.Frame(frame, bg=self.p.surface)
        self.shell._button(self.compound_actions, 'EDIT CONTENTS…', self._edit_compound, small=True).pack(fill='x', padx=12, pady=3)
        self.shell._button(self.compound_actions, 'SAVE WIDGET…', self._save_widget, small=True).pack(fill='x', padx=12, pady=3)
        tk.Label(
            frame,
            text="LOCAL SENSORS AND API FIELDS · MANAGE IN DATA SOURCES",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
            wraplength=230,
            justify="left",
        ).pack(anchor="w", padx=12, pady=4)
        self.label_entry = self._entry(frame, "LABEL", "label")
        self.weather_options = tk.Frame(frame, bg=self.p.surface)
        self.weather_location_entry = self._entry(self.weather_options, 'LOCATION', 'weather_location')
        self.weather_country_entry = self._entry(self.weather_options, 'COUNTRY', 'weather_country')
        self.weather_location_entry.configure(state='disabled')
        self.weather_country_entry.configure(state='disabled')
        self.shell._button(self.weather_options, 'CHOOSE WEATHER LOCATION…', self._choose_weather,
                           small=True).pack(fill='x', padx=12, pady=(0, 6))
        self.refresh_entry = self._entry(frame, "REFRESH INTERVAL", "refresh")
        row = tk.Frame(frame, bg=self.p.surface)
        row.pack(fill="x", padx=12)
        self.caution_entry = self._entry(row, "CAUTION AT", "caution")
        self.critical_entry = self._entry(row, "CRITICAL AT", "critical")
        tk.Label(frame, text="LIVE VALUE", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", padx=12)
        self.live_value = tk.Label(frame, text="", bg=self.p.void, fg=self.p.text1, font=("Orbitron", 16), anchor="w")
        self.live_value.pack(fill="x", padx=12, pady=(2, 12), ipady=8)
        return frame

    def _style_form(self, parent: tk.Frame) -> tk.Frame:
        frame = tk.Frame(parent, bg=self.p.surface)
        tk.Label(frame, text='DISPLAY AS', bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor='w', padx=12, pady=(8, 0))
        self.widget_kind = tk.StringVar(value='READOUT')
        self.widget_kind_menu = tk.OptionMenu(frame, self.widget_kind, 'READOUT', 'GAUGE', 'METER', 'SPARKLINE', 'TEXT', 'CLOCK', 'COMPOUND', command=self._set_kind)
        self.widget_kind_menu.pack(fill='x', padx=12)
        tk.Label(frame, text="ACCENT", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", padx=12, pady=(8, 0))
        row = tk.Frame(frame, bg=self.p.surface)
        row.pack(fill="x", padx=12, pady=(2, 12))
        for name, colour in ACCENTS:
            self.shell._button(row, name, lambda value=colour: self._set_accent(value), small=True).pack(side="left", padx=2)
        self.network_options = tk.Frame(frame, bg=self.p.surface)
        self.network_option_vars = {}
        self.network_option_rows = {}
        for key, title in (('show_interface_name', 'SHOW INTERFACE NAME'), ('show_ip_address', 'SHOW IP ADDRESS')):
            variable = tk.BooleanVar(value=True)
            control = CheckRow(self.network_options, self.p, variable, title,
                               lambda key=key: self._set_network_option(key))
            control.pack(fill='x', padx=12, pady=(0, 8))
            self.network_option_vars[key] = variable
            self.network_option_rows[key] = control
        from ax206_dashboard.widget_style_ui import WidgetStyleControls
        self.style_controls = WidgetStyleControls(self, frame)
        return frame

    def _choose_weather(self):
        self.shell.show('sources')
        sources = getattr(self.shell, 'sources_page', None)
        if sources is not None:
            sources.select('weather', 'outdoor')

    def _set_network_option(self, key):
        from ax206_dashboard.network_display import is_network_graph
        widget = self._selected_widget()
        if self._loading or not self._can_edit() or widget is None or not is_network_graph(widget):
            return
        widget[key] = self.network_option_vars[key].get()
        self._redraw()

    def _layout_form(self, parent: tk.Frame) -> tk.Frame:
        frame = tk.Frame(parent, bg=self.p.surface)
        self.x_entry = self._entry(frame, "X", "x", integer=True)
        self.y_entry = self._entry(frame, "Y", "y", integer=True)
        self.w_entry = self._entry(frame, "W", "w", integer=True)
        self.h_entry = self._entry(frame, "H", "h", integer=True)
        from ax206_dashboard.widget_style_ui import WidgetDefaultControls
        self.default_controls = WidgetDefaultControls(self, frame)
        return frame

    def _entry(self, parent: tk.Misc, caption: str, key: str, integer: bool = False) -> tk.Entry:
        block = tk.Frame(parent, bg=self.p.surface)
        block.pack(fill="x", padx=12, pady=2)
        tk.Label(block, text=caption, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
        entry = tk.Entry(
            block,
            bg=self.p.void,
            fg=self.p.text1,
            insertbackground=self.p.text1,
            relief="flat",
            font=FIELD,
        )
        entry.pack(fill="x", ipady=3)
        entry._designer_field = (key, integer)
        entry.bind("<Return>", lambda _event, widget=entry, field=key, whole=integer: self._commit(widget, field, whole))
        entry.bind("<FocusOut>", lambda _event, widget=entry, field=key, whole=integer: self._commit(widget, field, whole))
        return entry

    def _show_tab(self, name: str) -> None:
        self._tab = name
        for key, button in self._tabs.items():
            button.configure(bg=self.p.raised if key == name else self.p.surface)
        for frame in self._forms.values():
            frame.pack_forget()
        self.empty.pack_forget()
        if self.selected:
            self._forms[name].pack(fill="x")
        else:
            self.empty.pack(anchor="w", padx=12, pady=12)

    def _redraw(self, data_only=False) -> None:
        if not data_only and self._sensor_feed is not None:
            from ax206_dashboard.network_display import graph_identity
            for widget in self.widgets:
                widget.update(graph_identity(widget, self._sensor_feed[0], self._network_contexts))
        if not data_only:
            from ax206_dashboard.weather import widget_weather
            from ax206_dashboard.compound import leaves
            for widget in leaves(self.widgets):
                if widget.get('plugin', '') in ('', 'weather'):
                    widget.update(widget_weather(widget, self._weather_snapshot))
        selected_ids = self._selected_ids()
        if not data_only:
            self._update_canvas_title()
        logical_w, logical_h = (DESIGN_H, DESIGN_W) if self._portrait else (DESIGN_W, DESIGN_H)
        width = round(logical_w * self.zoom / 100)
        height = round(logical_h * self.zoom / 100)
        self._view = (width, height)
        self.canvas.configure(width=width, height=height, scrollregion=(0, 0, width, height))
        self.zoom_label.configure(text=f"{self.zoom}%")
        structure = tuple((item['id'], item['kind'], item.get('source'), item.get('label')) for item in self.widgets)
        self._render_spec = (logical_w, logical_h, width, height, self._backlight, structure)
        spec = self._render_spec
        renderer = getattr(self.shell, 'frame_renderer', None)
        if renderer is not None:
            renderer.request('designer', self.widgets, width=logical_w, height=logical_h,
                             backlight=self._backlight, callback=lambda image: self._apply_raster(image, spec))
        else:
            pixels = scale_brightness(render_dashboard(self.widgets, logical_w, logical_h), self._backlight)
            self._apply_raster(frame_image(pixels, logical_w, logical_h), spec)
        if data_only:
            self._update_live_value()
            return
        self.canvas.delete('editor-overlay')
        if self.grid.get():
            for x in range(0, DESIGN_W + 1, 8):
                px = x * width / DESIGN_W
                self.canvas.create_line(px, 0, px, height, fill="#1c2026", tags=('art', 'editor-overlay'))
            for y in range(0, DESIGN_H + 1, 8):
                py = y * height / DESIGN_H
                self.canvas.create_line(0, py, width, py, fill="#1c2026", tags=('art', 'editor-overlay'))
        if self.guides.get():
            # Tk canvas lines have no alpha. A separate RGBA overlay blends
            # over both artwork and grid without changing the device raster.
            overlay = Image.new('RGBA', (width, height))
            draw = ImageDraw.Draw(overlay)
            color = self.canvas.winfo_rgb(self.p.cyan)
            ink = tuple(value // 257 for value in color) + (128,)
            draw.line((width // 2, 0, width // 2, height - 1), fill=ink)
            draw.line((0, height // 2, width - 1, height // 2), fill=ink)
            self._guides_photo = ImageTk.PhotoImage(overlay, master=self.canvas)
            self.canvas.create_image(0, 0, image=self._guides_photo, anchor='nw', tags=('art', 'editor-overlay', 'center-guide'))
        self._boxes = [
            {"id": widget["id"], "x": widget["x"] * width / DESIGN_W, "y": widget["y"] * height / DESIGN_H,
             "w": widget["w"] * width / DESIGN_W, "h": widget["h"] * height / DESIGN_H}
            for widget in self.widgets
        ]
        for box in self._boxes:
            if box["id"] in selected_ids:
                x, y, w, h = (box[key] for key in ("x", "y", "w", "h"))
                handle = max(6, 8 * min(width / DESIGN_W, height / DESIGN_H))
                self.canvas.create_rectangle(x, y, x + w, y + h, outline=self.p.cyan, width=2, tags=('art', 'editor-overlay'))
                if len(selected_ids) == 1:
                    self.canvas.create_rectangle(x + w - handle, y + h - handle, x + w, y + h, fill=self.p.cyan, outline="", tags=("art", 'editor-overlay', "handle"))
        if len(selected_ids) > 1:
            from ax206_dashboard.arrange import bounds
            x, y, w, h = bounds([item for item in self.widgets if item['id'] in selected_ids])
            self.canvas.create_rectangle(x * width / DESIGN_W, y * height / DESIGN_H,
                                         (x + w) * width / DESIGN_W, (y + h) * height / DESIGN_H,
                                         outline=self.p.cyan, dash=(4, 2), tags=('art', 'editor-overlay'))
        self.count_chip.configure(text=f"{len(self.widgets)} WIDGETS")
        current = self._selected_widget()
        if current is None:
            self.xy.configure(text="X  —  ·  Y  —")
        else:
            self.xy.configure(text=f"X  {current['x']}  ·  Y  {current['y']}")
        self._draw_close()
        self._draw_layers()
        self._load_inspector()
        self._update_arrange()
        self._remember_edit()

    def _paint_view_toggles(self):
        for name, button in self.view_toggles.items():
            on = getattr(self, name).get()
            label = {'grid': 'GRID', 'snap': 'SNAP 8 PX', 'guides': 'GUIDES'}[name]
            button.configure(text=f'{label} · {"ON" if on else "OFF"}',
                             fg=self.p.cyan if on else self.p.text3,
                             activeforeground=self.p.cyan if on else self.p.text2,
                             highlightbackground=self.p.cyan if on else self.p.line)

    def _remember_edit(self):
        if not self._drag or self._drag[0] not in ('move', 'resize'):
            self.history.remember(self.widgets, self.selection, self.selected)
        self.undo_button.configure(state='normal' if self.history.undo else 'disabled')
        self.redo_button.configure(state='normal' if self.history.redo else 'disabled')

    def _history_shortcut(self, event, redo=False):
        if not self.canvas.winfo_exists() or not self._can_edit():
            return None
        if isinstance(self.canvas.focus_get(), (tk.Entry, tk.Text, tk.Spinbox)):
            return None
        self.redo() if redo else self.undo()
        return 'break'

    def undo(self):
        self._step_history()

    def redo(self):
        self._step_history(True)

    def _step_history(self, redo=False):
        if not self._can_edit() or self._drag or self._catalog_drag:
            return
        focused = self.canvas.focus_get()
        pending = getattr(focused, '_designer_field', None)
        if pending is not None:
            self._commit(focused, *pending)
        commit = getattr(focused, '_designer_commit', None)
        if commit is not None:
            commit()
        state = self.history.step(redo)
        if state is None:
            return
        self.widgets, selection, selected = state
        self._choose(selection, selected)
        if self._sensor_feed is not None:
            self.apply_sensor_values(*self._sensor_feed, network=self._network_contexts, weather=self._weather_snapshot, redraw=False)
        self.canvas.focus_set()
        self._redraw()

    def _apply_raster(self, image, spec):
        if not self.canvas.winfo_exists() or spec != self._render_spec:
            return
        image = image.resize((spec[2], spec[3]), Image.Resampling.NEAREST)
        photo = ImageTk.PhotoImage(image, master=self.canvas)
        item = getattr(self, '_raster_item', None)
        if item is None:
            self._raster_item = self.canvas.create_image(0, 0, image=photo, anchor='nw', tags=('art', 'raster'))
        else:
            self.canvas.itemconfigure(item, image=photo)
        self._photo = photo
        self.canvas.tag_lower(self._raster_item)

    def _draw_layers(self) -> None:
        signature = tuple((item['id'], item['label'], item['kind'], item.get('group'),
                           item['id'] in self.selection) for item in self.widgets)
        if getattr(self, '_layer_signature', None) == signature:
            return
        self._layer_signature = signature
        rows = getattr(self, '_layer_rows', {})
        ids = [widget['id'] for widget in self.widgets]
        for ident in set(rows) - set(ids):
            rows.pop(ident)[0].destroy()
            self.remove_buttons.pop(ident, None)
        self.layer_count.configure(text=f"{len(self.widgets):02d}")
        for widget in self.widgets:
            ident = widget['id']
            bg = self.p.raised if widget["id"] in self.selection else self.p.surface
            if ident not in rows:
                row = tk.Frame(self.layer_body, bg=bg)
                label = tk.Label(row, bg=bg, fg=self.p.text1, font=DATA)
                label.pack(side='left')
                close = tk.Button(row, text='×', command=lambda ident=ident: self._remove(ident),
                                  bg=bg, fg=self.p.text3, activebackground=self.p.raised,
                                  relief='flat', font=DATA, padx=2)
                close.pack(side='right')
                kind = tk.Label(row, bg=bg, fg=self.p.text3, font=DATA)
                kind.pack(side='right', padx=8)
                rows[ident] = row, label, kind, close
                self.remove_buttons[ident] = close
                for part in (row, label, kind):
                    part.bind('<Button-1>', lambda event, ident=ident: self._select(ident, bool(event.state & 1)))
            row, label, kind, close = rows[ident]
            for part in (row, label, kind, close):
                part.configure(bg=bg)
            label.configure(text=widget['label'])
            kind.configure(text=('GROUP · ' if widget.get('group') else '') + widget['kind'])
        if getattr(self, '_layer_order', None) != tuple(ids):
            for parts in rows.values():
                parts[0].pack_forget()
            for ident in ids:
                rows[ident][0].pack(fill='x', pady=1)
        self._layer_rows = rows
        self._layer_order = tuple(ids)

    def _load_inspector(self) -> None:
        widget = self._selected_widget()
        self._loading = True
        from ax206_dashboard.network_display import is_network_graph
        if widget is not None and is_network_graph(widget):
            for key, variable in self.network_option_vars.items():
                variable.set(widget.get(key, True))
                self.network_option_rows[key].apply_palette(self.p)
            self.network_options.pack(fill='x')
        else:
            self.network_options.pack_forget()
        if widget is None:
            self.inspector_id.configure(text="")
            self.weather_options.pack_forget()
            self._show_tab(self._tab)
            self._loading = False
            return
        prefix = f'{len(self.selection)} SELECTED · PRIMARY ' if len(self.selection) > 1 else ''
        self.inspector_id.configure(text=prefix + f"{widget['kind']} · {widget['id']}")
        self.widget_kind.set(widget['kind'])
        compound = widget['kind'] == 'COMPOUND'
        self.source_menu.configure(state='disabled' if compound else 'normal')
        self.widget_kind_menu.configure(state='disabled' if compound else 'normal')
        if compound:
            self.compound_actions.pack(fill='x', after=self.source_menu)
        else:
            self.compound_actions.pack_forget()
        self.style_controls.load(widget)
        self.default_controls.load(widget)
        self.source.set('ELEMENT BINDINGS' if compound else widget.get("source") or field_sources()[0])
        self._put(self.label_entry, widget.get("label", ""))
        if widget.get('source') == 'OUTDOOR °C':
            self._put(self.weather_location_entry, widget.get('weather_live_location', ''))
            self._put(self.weather_country_entry, widget.get('weather_live_country', ''))
            self.weather_options.pack(fill='x', after=self.label_entry.master)
        else:
            self.weather_options.pack_forget()
        self._put(self.refresh_entry, widget.get("refresh", ""))
        self._put(self.caution_entry, widget.get("caution", ""))
        self._put(self.critical_entry, widget.get("critical", ""))
        for entry in (self.refresh_entry, self.caution_entry, self.critical_entry):
            entry.configure(state='disabled' if compound else 'normal')
        self._put(self.x_entry, widget["x"])
        self._put(self.y_entry, widget["y"])
        self._put(self.w_entry, widget["w"])
        self._put(self.h_entry, widget["h"])
        for entry in (self.w_entry, self.h_entry):
            entry.configure(state='disabled' if len(self.selection) > 1 else 'normal')
        self._update_live_value()
        self._show_tab(self._tab)
        self._loading = False

    def _update_live_value(self):
        widget = self._selected_widget()
        if widget is None:
            self.live_value.configure(text='—')
            return
        if widget['kind'] == 'COMPOUND':
            self.live_value.configure(text=f"{len(widget['compound']['children'])} ELEMENTS · INDEPENDENT SOURCES")
            return
        if widget.get('source') == 'OUTDOOR °C':
            self._put(self.weather_location_entry, widget.get('weather_live_location', ''))
            self._put(self.weather_country_entry, widget.get('weather_live_country', ''))
        unit = widget.get("unit") or ""
        value = f"{widget.get('value', '')} {unit}".strip()
        if widget.get('secondary_source'):
            value = f"IN {value} · OUT {widget.get('secondary_value', '—')} {unit}".strip()
        self.live_value.configure(text=value)

    def _put(self, entry: tk.Entry, value) -> None:
        state = str(entry.cget('state'))
        if state == 'disabled':
            entry.configure(state='normal')
        entry.delete(0, "end")
        entry.insert(0, str(value))
        if state == 'disabled':
            entry.configure(state=state)

    def _select(self, ident: str, toggle=False) -> None:
        from ax206_dashboard.arrange import expand_selection
        unit = expand_selection(self.widgets, {ident})
        current = self._selected_ids()
        self._choose(current - unit if toggle and unit <= current else current | unit if toggle else unit, ident)
        self.canvas.focus_set()
        self._redraw()

    def _field_size(self, field, kind, secondary_source):
        try:
            preset = self.default_controls.store().load().get(kind)
        except (OSError, ValueError):
            preset = None
        if preset is not None:
            return preset['w'], preset['h']
        if field.source == 'OUTDOOR °C' and kind == 'READOUT':
            return 240, 88
        if field.id == 'network-interfaces':
            return 480, 240
        if kind == 'SPARKLINE' and field.source in ('NET DOWN', 'NET UP'):
            return 320, 144
        if field.id.startswith('interface-'):
            if field.id.endswith('-ip'):
                return 320, 104
            if kind == 'SPARKLINE':
                return 320, 128
        return (240, 96) if kind == 'SPARKLINE' else (148, 148) if kind == 'GAUGE' else (160, 72)

    def _add_field(self, plugin_id: str, field_id: str, kind=None, secondary_source=None, position=None) -> None:
        _plugin, field = self._resolve(plugin_id, field_id)
        kind = field.kind if kind is None else kind
        widget = {
            "id": self._next_id(),
            "kind": kind,
            "label": field.label,
            "value": field.value,
            "unit": field.unit,
            "source": field.source,
            "plugin": plugin_id,
            "x": 0,
            "y": 0,
            "w": 240 if kind == 'SPARKLINE' else 148 if kind == "GAUGE" else 160,
            "h": 96 if kind == 'SPARKLINE' else 148 if kind == "GAUGE" else 72,
            "accent": field.accent,
            "caution": field.caution,
            "critical": field.critical,
            "refresh": field.refresh,
        }
        library = getattr(self.shell, 'plugins', None)
        widget['w'], widget['h'] = self._field_size(field, kind, secondary_source)
        try:
            self.default_controls.store().apply(widget)
        except (OSError, ValueError):
            pass  # Factory defaults remain usable; Inspector shows the error.
        reading = library.reading(plugin_id, field_id) if library is not None else None
        if reading is not None and getattr(reading, 'status', '') == 'READING' and getattr(reading, 'number', None) is not None:
            widget['history'] = list(reading.history)
        if secondary_source is not None:
            label = 'NET IN / OUT' if field.id == 'net' else field.label.removesuffix(' IN') + ' IN / OUT'
            widget.update(label=label, secondary_source=secondary_source)
            outgoing_id = next((item.field.id for item in library.view(plugin_id).fields
                                if item.field.source == secondary_source), None) if library is not None else None
            outgoing = library.reading(plugin_id, outgoing_id) if outgoing_id is not None else None
            widget['secondary_value'] = getattr(outgoing, 'value', '—')
            widget['secondary_history'] = list(getattr(outgoing, 'history', ()))
        if position is None:
            widget['x'], widget['y'] = self._free_slot()
        else:
            widget['x'] = max(0, min(DESIGN_W - widget['w'], self._units(position[0])))
            widget['y'] = max(0, min(DESIGN_H - widget['h'], self._units(position[1])))
        self.widgets.append(widget)
        self.selected = widget["id"]
        self.canvas.focus_set()
        self._redraw()

    def _remove(self, ident: str | None = None) -> None:
        from ax206_dashboard.arrange import expand_selection
        removed = self._selected_ids() if ident is None else expand_selection(self.widgets, {ident})
        if not removed:
            return
        self.widgets = [widget for widget in self.widgets if widget['id'] not in removed]
        if self.selected in removed:
            self._choose({self.widgets[-1]['id']} if self.widgets else set())
        self._redraw()

    def _on_delete(self, _event=None) -> str | None:
        if not self.canvas.winfo_exists():
            return None
        if getattr(self.shell, "_page", "designer") != "designer":
            return None
        if getattr(self.shell, 'workspace_mode', 'edit') != 'edit':
            return None
        focused = self.canvas.focus_get()
        if isinstance(focused, (tk.Entry, tk.Text)):
            return None
        self._remove()
        return "break"

    def _draw_plugins(self) -> None:
        if self._catalog_drag:
            self._catalog_pending = True
            return
        for child in self.plugin_body.winfo_children():
            child.destroy()
        self.add_buttons = {}
        query = self._query()
        plugins = self._plugins()
        self.plugin_count.configure(text=f"{len(plugins)} PLUGINS")
        for plugin in plugins:
            variants = []
            graph_names = {'cpu-load': 'CPU LOAD', 'gpu-load': 'GPU LOAD', 'ram-used': 'RAM USED', 'vram-used': 'VRAM USED'}
            for field in plugin.fields:
                variants.append((field, field.id, field.id))
                if plugin.id == 'system-monitor' and field.id == 'net':
                    variants.append((replace(field, label='NET IN / OUT'), field.id, 'net-io'))
                if plugin.id == 'system-monitor' and field.id.startswith('interface-') and field.id.endswith('-in'):
                    graph = replace(field, label=field.label.removesuffix(' IN') + ' IN / OUT')
                    variants.append((graph, field.id, field.id.removesuffix('-in') + '-io'))
                if plugin.id == 'system-monitor' and field.id in graph_names:
                    graph = replace(field, label=graph_names[field.id], kind='SPARKLINE')
                    variants.append((graph, field.id, field.id + '-sparkline'))
            fields = [(field, source_id, key) for field, source_id, key in variants if _matches(field, query)]
            if query and not fields:
                continue
            head = tk.Frame(self.plugin_body, bg=self.p.surface)
            head.pack(fill="x", pady=(4, 0))
            mark = "▾" if self._open.get(plugin.id) else "▸"
            title = tk.Label(
                head,
                text=f"{mark}  {plugin.name}",
                bg=self.p.surface,
                fg=self.p.text1,
                font=NAV,
                cursor="hand2",
            )
            title.pack(side="left")
            title.bind("<Button-1>", lambda _event, ident=plugin.id: self._toggle_plugin(ident))
            tk.Label(
                head,
                text=f"{len(variants)}",
                bg=self.p.surface,
                fg=self.p.text3,
                font=DATA,
            ).pack(side="right")
            if not self._open.get(plugin.id):
                continue
            if plugin.bundled:
                badge = tk.Label(self.plugin_body, text="BUNDLED", bg=self.p.void, fg=self.p.cyan, font=DATA, padx=4)
                badge.pack(anchor="w", padx=16)
            meta = f"{plugin.version} · DEFAULT" if plugin.default else plugin.version
            tk.Label(
                self.plugin_body,
                text=f"{meta}    {plugin.origin}",
                bg=self.p.surface,
                fg=self.p.text3,
                font=DATA,
            ).pack(anchor="w", padx=16)
            for field, source_id, key in fields:
                row = tk.Frame(self.plugin_body, bg=self.p.surface)
                row.pack(fill="x", padx=8, pady=1)
                secondary_source = 'NET UP' if key == 'net-io' else None
                if key.startswith('interface-') and key.endswith('-io'):
                    secondary_source = field.source.removesuffix('/IN') + '/OUT'
                button = tk.Button(
                    row,
                    text="+",
                    command=lambda plugin_id=plugin.id, field_id=source_id, kind=field.kind, secondary=secondary_source: self._add_field(plugin_id, field_id, kind, secondary),
                    bg=self.p.surface,
                    fg=self.p.text1,
                    activebackground=self.p.raised,
                    relief="flat",
                    font=DATA,
                    padx=4,
                )
                button.pack(side="right")
                kind_label = tk.Label(row, text=field.kind, bg=self.p.surface, fg=self.p.text3, font=DATA)
                kind_label.pack(side='right', padx=(2, 0))
                icon = tk.Canvas(row, width=16, height=16, bg=self.p.surface, highlightthickness=0)
                icon.pack(side='left')
                _glyph(icon, field.kind, self.p.text2)
                label = tk.Label(row, text=field.label, bg=self.p.surface, fg=self.p.text2,
                                 font=DATA, width=1, anchor='w', justify='left')
                label.pack(side='left', fill='x', expand=True, padx=4)
                label.bind('<Configure>', lambda event, label=label: label.configure(wraplength=max(1, event.width)))
                payload = (plugin.id, source_id, field.kind, secondary_source)
                for handle in (row, icon, label, kind_label):
                    handle.configure(cursor='hand2')
                    handle.bind('<Button-1>', lambda event, payload=payload: self._start_catalog_drag(event, payload))
                    handle.bind('<B1-Motion>', self._move_catalog_drag)
                    handle.bind('<ButtonRelease-1>', self._drop_catalog_drag)
                self.add_buttons[key] = button

    def _start_catalog_drag(self, event, payload):
        if not self._can_edit():
            return
        self._cancel_catalog_drag()
        self._catalog_drag = dict(payload=payload, x=event.x_root, y=event.y_root,
                                  handle=event.widget, active=False)
        event.widget.grab_set()

    def _catalog_position(self, event):
        if not self._can_edit() or not self.canvas.winfo_ismapped():
            return None
        x = event.x_root - self.canvas.winfo_rootx()
        y = event.y_root - self.canvas.winfo_rooty()
        if not (0 <= x < self.canvas.winfo_width() and 0 <= y < self.canvas.winfo_height()):
            return None
        return (self.canvas.canvasx(x) * DESIGN_W / self._view[0],
                self.canvas.canvasy(y) * DESIGN_H / self._view[1])

    def _move_catalog_drag(self, event):
        drag = self._catalog_drag
        if drag is None:
            return
        if max(abs(event.x_root - drag['x']), abs(event.y_root - drag['y'])) < 5 and not drag['active']:
            return
        drag['active'] = True
        drag['handle'].configure(cursor='fleur')
        self.canvas.delete('catalog-drop')
        position = self._catalog_position(event)
        if position is None:
            return
        plugin_id, field_id, kind, secondary = drag['payload']
        _plugin, field = self._resolve(plugin_id, field_id)
        w, h = self._field_size(field, kind, secondary)
        x = max(0, min(DESIGN_W - w, self._units(position[0])))
        y = max(0, min(DESIGN_H - h, self._units(position[1])))
        sx, sy = self._view[0] / DESIGN_W, self._view[1] / DESIGN_H
        self.canvas.create_rectangle(x * sx, y * sy, (x + w) * sx, (y + h) * sy,
                                     outline=self.p.cyan, width=2, dash=(4, 2), tags='catalog-drop')

    def _drop_catalog_drag(self, event):
        drag = self._catalog_drag
        position = self._catalog_position(event) if drag and drag['active'] else None
        payload = drag['payload'] if drag else None
        self._cancel_catalog_drag()
        if position is not None:
            try:
                self._add_field(*payload, position=position)
            except KeyError:
                # A hot-plugged source may disappear during the gesture.
                pass

    def _cancel_catalog_drag(self, _event=None):
        drag = self._catalog_drag
        if not drag:
            return None
        self._catalog_drag = None
        handle = drag['handle']
        if handle.winfo_exists():
            handle.grab_release()
            handle.configure(cursor='hand2')
        self.canvas.delete('catalog-drop')
        if self._catalog_pending:
            self._catalog_pending = False
            self._draw_plugins()
        return 'break'

    def _toggle_plugin(self, ident: str) -> None:
        self._open[ident] = not self._open.get(ident, False)
        self._draw_plugins()

    def _query(self) -> str:
        text = self.search.get().strip()
        if text == SEARCH_HINT:
            return ""
        return text.upper()

    def _focus_search(self, _event) -> None:
        if self.search.get() == SEARCH_HINT:
            self.search.delete(0, "end")
            self.search.configure(fg=self.p.text1)

    def _blur_search(self, _event) -> None:
        if not self.search.get().strip():
            self.search.insert(0, SEARCH_HINT)
            self.search.configure(fg=self.p.text3)
            self._draw_plugins()

    def _plugins(self):
        library = getattr(self.shell, "plugins", None)
        plugins = bundled_plugins() if library is None else library.picker_plugins()
        for plugin in plugins:
            self._open.setdefault(plugin.id, plugin.default)
        return plugins

    def _source_names(self) -> tuple[str, ...]:
        library = getattr(self.shell, "plugins", None)
        if library is None:
            return field_sources()
        return library.sources()

    def _resolve(self, plugin_id: str, field_id: str):
        library = getattr(self.shell, "plugins", None)
        if library is None:
            return find_field(plugin_id, field_id)
        return library.find(plugin_id, field_id)

    def refresh_catalog(self) -> None:
        self.default_controls._loaded = None
        widget = self._selected_widget()
        if widget is not None:
            self.default_controls.load(widget)
        self._draw_plugins()
        names = self._source_names()
        if not hasattr(self, "source_menu"):
            return
        menu = self.source_menu["menu"]
        menu.delete(0, "end")
        for name in names:
            menu.add_command(label=name, command=lambda value=name: self.source.set(value))

    def apply_sensor_values(self, values: dict[str, str], histories=None, numbers=None, *, network=None, weather=None, redraw=True) -> int:
        from ax206_dashboard.sensors import secondary_series_data, sparkline_maximum
        from ax206_dashboard.network_display import graph_identity
        changed = 0
        self._sensor_feed = (values, histories, numbers)
        self._network_contexts = network or {}
        self._weather_snapshot = weather
        for widget in self.widgets:
            for key, value in graph_identity(widget, values, self._network_contexts).items():
                if widget.get(key) != value:
                    widget[key] = value
                    changed += 1
            for key, value in secondary_series_data(widget, values, histories).items():
                if widget.get(key) != value:
                    widget[key] = value
                    changed += 1
            if numbers is not None and widget.get('kind') == 'SPARKLINE':
                maximum = sparkline_maximum(str(widget.get('source', '')), numbers)
                if widget.get('history_max') != maximum:
                    if maximum is None:
                        widget.pop('history_max', None)
                    else:
                        widget['history_max'] = maximum
                    changed += 1
            if histories is not None:
                history = list(histories.get(str(widget.get('source', '')), ()))
                if widget.get('history') != history:
                    widget['history'] = history
                    changed += 1
            source = str(widget.get('source', ''))
            value = values.get(source, '—' if source.startswith('/NET/INTERFACE/') else None)
            if not value or value == widget.get("value"):
                continue
            widget["value"] = value
            changed += 1
        from ax206_dashboard.weather import widget_weather
        for widget in self.widgets:
            for key, value in widget_weather(widget, weather).items():
                if widget.get(key) != value:
                    widget[key] = value
                    changed += 1
        from ax206_dashboard.compound import refresh_compounds, qualified_readings
        library = getattr(self.shell, 'plugins', None)
        qualified = qualified_readings(library) if any(widget['kind'] == 'COMPOUND' for widget in self.widgets) and library is not None and hasattr(library, 'views') else None
        changed += refresh_compounds(self.widgets, values, histories, numbers, qualified=qualified,
                                     network=self._network_contexts, weather=weather)
        if changed:
            self.example_chip.configure(text="SENSOR DATA", fg=self.p.cyan)
            visible = getattr(self.shell, '_page', 'designer') == 'designer' and getattr(self.shell, 'workspace_mode', 'edit') == 'edit'
            if visible and redraw:
                self._redraw(data_only=True)
            else:
                self._update_live_value()
        return changed

    def _set_kind(self, kind):
        widget = self._selected_widget()
        if kind == 'COMPOUND':
            self._make_compound()
            return
        if widget is not None and widget['kind'] == 'COMPOUND':
            return
        if widget is not None:
            widget['kind'] = kind
            self._redraw()

    def _note_plugins(self) -> None:
        show = getattr(self.shell, "show", None)
        if callable(show):
            show("sources")
            return
        self.plugin_note.configure(text="Open Data sources to install a plugin.")

    def _draw_close(self) -> None:
        self.canvas.delete("chrome")
        self._close = None
        if len(self.selection) > 1:
            return
        box = next((item for item in self._boxes if item["id"] == self.selected), None)
        widget = self._selected_widget()
        if box is None or widget is None:
            return
        size = 14
        x = box["x"] + box["w"] - size
        y = max(0, box["y"] - size - 2)
        self.canvas.create_rectangle(x, y, x + size, y + size, outline=self.p.cyan, fill=self.p.void, tags="chrome")
        self.canvas.create_text(x + size / 2, y + size / 2, text="×", fill=self.p.cyan, font=DATA, tags="chrome")
        self.canvas.create_text(
            box["x"],
            y + size,
            text=f"{widget['kind']} · {int(widget['w'])}×{int(widget['h'])}",
            anchor="sw",
            fill=self.p.cyan,
            font=DATA,
            tags="chrome",
        )
        self._close = (x, y, size)

    def _next_id(self) -> str:
        numbers = []
        for widget in self.widgets:
            suffix = widget["id"].removeprefix("w")
            if suffix.isdigit():
                numbers.append(int(suffix))
        return f"w{max(numbers, default=0) + 1}"

    def _free_slot(self) -> tuple[int, int]:
        for y in range(0, DESIGN_H, 8):
            for x in range(0, DESIGN_W, 8):
                if not any(self._covers(item, x, y) for item in self.widgets):
                    return x, y
        return 0, 0

    def _covers(self, item: dict, x: int, y: int) -> bool:
        return item["x"] <= x < item["x"] + item["w"] and item["y"] <= y < item["y"] + item["h"]

    def _build_arrange(self, parent):
        from ax206_dashboard.icons import icon_image
        self.arrange_tools = tk.Frame(parent, bg=self.p.surface)
        self.arrange_tools.pack(fill='x', padx=12, pady=(0, 8))
        row = tk.Frame(self.arrange_tools, bg=self.p.surface)
        row.pack(fill='x')
        actions = tk.Frame(self.arrange_tools, bg=self.p.surface)
        actions.pack(fill='x', pady=(4, 0))
        tk.Label(row, text='ALIGN TO', bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side='left')
        self.align_reference = tk.StringVar(value='canvas')
        reference = tk.OptionMenu(row, self.align_reference, 'canvas', 'selection')
        reference.configure(bg=self.p.void, fg=self.p.text1, highlightthickness=0, font=DATA)
        reference.pack(side='left', padx=(4, 8))
        self.arrange_buttons = {}
        self.arrange_icons = {}
        for action in ('left', 'center', 'right', 'top', 'middle', 'bottom', 'horizontal', 'vertical'):
            distribute = action in ('horizontal', 'vertical')
            icon = ('distribute-' if distribute else 'align-') + action
            photo = icon_image(icon, self.p.text2)
            self.arrange_icons[action] = photo
            title = ('Distribute equal gaps: ' if distribute else 'Align: ') + action
            command = (lambda axis=action: self._distribute(axis)) if distribute else (lambda edge=action: self._align(edge))
            button = self.shell._button(actions if distribute else row, '', command, small=True)
            button.configure(image=photo, text=title, compound='none', padx=3, pady=2, takefocus=True)
            button.pack(side='left', padx=(8 if action == 'horizontal' else 1, 1))
            button.bind('<Enter>', lambda event, text=title: self.arrange_hint.configure(text=text))
            button.bind('<Leave>', lambda event: self._arrange_help())
            self.arrange_buttons[action] = button
        position = tk.Menubutton(actions, text='POSITION ▾', bg=self.p.void, fg=self.p.text1, font=DATA, relief='flat')
        menu = tk.Menu(position, tearoff=False, bg=self.p.raised, fg=self.p.text1, font=DATA)
        position.configure(menu=menu)
        position.pack(side='left', padx=8)
        for vertical in ('top', 'middle', 'bottom'):
            for horizontal in ('left', 'center', 'right'):
                menu.add_command(label=f'{vertical.title()} {horizontal}',
                                 command=lambda h=horizontal, v=vertical: self._position(h, v))
        self.group_button = self.shell._button(actions, 'GROUP', lambda: self._group(False), small=True)
        self.group_button.pack(side='left', padx=4)
        self.ungroup_button = self.shell._button(actions, 'UNGROUP', lambda: self._group(True), small=True)
        self.ungroup_button.pack(side='left')
        self.compound_button = self.shell._button(actions, 'MAKE COMPOUND', self._make_compound, small=True)
        self.compound_button.pack(side='left', padx=4)
        self.arrange_hint = tk.Label(self.arrange_tools, bg=self.p.surface, fg=self.p.text3, font=DATA, anchor='w', wraplength=480, justify='left')
        self.arrange_hint.pack(fill='x', pady=(4, 0))

    def _selected_ids(self):
        from ax206_dashboard.arrange import expand_selection
        valid = {item['id'] for item in self.widgets}
        if self.selected is None:
            self.selection = set()
        elif self.selected not in self.selection:
            self.selection = {self.selected}
        self.selection = expand_selection(self.widgets, self.selection & valid)
        return set(self.selection)

    def _choose(self, ids, primary=None):
        from ax206_dashboard.arrange import expand_selection
        self.selection = expand_selection(self.widgets, set(ids))
        self.selected = primary if primary in self.selection else next(
            (item['id'] for item in reversed(self.widgets) if item['id'] in self.selection), None)

    def _can_edit(self):
        return getattr(self.shell, '_page', 'designer') == 'designer' and getattr(self.shell, 'workspace_mode', 'edit') == 'edit'

    def _arrange_help(self):
        self.arrange_hint.configure(text=f'{len(self.selection)} SELECTED · SHIFT-CLICK / DRAG EMPTY SPACE TO SELECT · ARROWS 1 PX · SHIFT 10 PX · CTRL+G GROUP')

    def _update_arrange(self):
        from ax206_dashboard.arrange import units
        count = len(units(self.widgets, self.selection))
        for action, button in self.arrange_buttons.items():
            minimum = 3 if action in ('horizontal', 'vertical') else 1
            button.configure(state='normal' if self._can_edit() and count >= minimum else 'disabled')
        self.group_button.configure(state='normal' if count >= 2 else 'disabled')
        grouped = any(item.get('group') for item in self.widgets if item['id'] in self.selection)
        self.ungroup_button.configure(state='normal' if grouped else 'disabled')
        can_combine = 1 <= len(self.selection) <= 32
        self.compound_button.configure(state='normal' if self._can_edit() and can_combine else 'disabled')
        self._arrange_help()

    def _align(self, edge):
        from ax206_dashboard.arrange import align
        if self._can_edit():
            align(self.widgets, self._selected_ids(), edge, self.align_reference.get())
            self.canvas.focus_set()
            self._redraw()

    def _position(self, horizontal, vertical):
        self._align(horizontal)
        self._align(vertical)

    def _distribute(self, axis):
        from ax206_dashboard.arrange import distribute
        if self._can_edit():
            distribute(self.widgets, self._selected_ids(), axis)
            self.canvas.focus_set()
            self._redraw()

    def _group(self, ungroup=False):
        if not self._can_edit():
            return
        ids = self._selected_ids()
        if len(ids) < 2 and not ungroup:
            return
        group = 'g-' + uuid.uuid4().hex
        for item in self.widgets:
            if item['id'] in ids:
                if ungroup:
                    item.pop('group', None)
                else:
                    item['group'] = group
        self.canvas.focus_set()
        self._redraw()

    def _make_compound(self):
        from tkinter import messagebox
        from ax206_dashboard.compound import make_compound
        from ax206_dashboard.session import clean_widgets
        if not self._can_edit():
            return None
        ids = self._selected_ids()
        items = [widget for widget in self.widgets if widget['id'] in ids]
        try:
            compound = make_compound(items, self._next_id())
            clean_widgets([widget for widget in self.widgets if widget['id'] not in ids] + [compound])
        except ValueError as exc:
            messagebox.showerror('Could not make compound', str(exc), parent=self.canvas.winfo_toplevel())
            return None
        index = min(i for i, widget in enumerate(self.widgets) if widget['id'] in ids)
        self.widgets = [widget for widget in self.widgets if widget['id'] not in ids]
        self.widgets.insert(index, compound)
        self._choose({compound['id']}, compound['id'])
        self.canvas.focus_set()
        self._redraw()
        return compound

    def _insert_compound(self, widget, *, preserve_editor_id=False):
        from copy import deepcopy
        widget = deepcopy(widget)
        widget['id'] = self._next_id()
        if not preserve_editor_id:
            from ax206_dashboard.compound import fresh_editor_ids
            fresh_editor_ids([widget])
        from ax206_dashboard.session import clean_widgets
        clean_widgets(self.widgets + [widget])
        x, y = self._free_slot()
        widget['x'], widget['y'] = max(0, min(DESIGN_W - widget['w'], x)), max(0, min(DESIGN_H - widget['h'], y))
        self.widgets.append(widget)
        self._choose({widget['id']}, widget['id'])
        if self._sensor_feed is not None:
            self.apply_sensor_values(*self._sensor_feed, network=self._network_contexts, weather=self._weather_snapshot, redraw=False)
        self._redraw()
        return widget

    def _new_compound(self):
        from ax206_dashboard.compound import make_compound
        if not self._can_edit():
            return None
        placeholder = dict(default_widgets()[-1], x=0, y=0, w=320, h=160, source='', plugin='', value='')
        widget = make_compound([placeholder], self._next_id())
        widget['compound']['children'] = []
        try:
            self.default_controls.store().apply(widget)
        except (OSError, ValueError):
            pass
        from ax206_dashboard.compound_ui import CompoundEditor
        return CompoundEditor(self, widget, new=True)

    def _edit_compound(self):
        from ax206_dashboard.compound_ui import CompoundEditor
        widget = self._selected_widget()
        if self._can_edit() and widget is not None and widget['kind'] == 'COMPOUND':
            return CompoundEditor(self, widget)

    def widget_library(self):
        from ax206_dashboard.compound import WidgetLibrary
        return WidgetLibrary(self.canvas_library().saved.parent)

    def _save_widget(self):
        from tkinter import simpledialog, messagebox
        widget = self._selected_widget()
        if widget is None or widget['kind'] != 'COMPOUND' or not self._can_edit():
            return False
        name = simpledialog.askstring('Save compound widget', 'Widget name', initialvalue=widget['label'], parent=self.canvas.winfo_toplevel())
        if name is None:
            return False
        try:
            library = self.widget_library()
            entry = next((entry for entry in library.entries() if entry.name.casefold() == name.strip().casefold()), None)
            if entry is not None and not messagebox.askyesno('Replace saved widget?', f'Replace "{entry.name}" with this design?',
                    parent=self.canvas.winfo_toplevel(), default='no'):
                return False
            library.save(name, widget, entry)
        except (ValueError, OSError) as exc:
            messagebox.showerror('Could not save widget', str(exc), parent=self.canvas.winfo_toplevel())
            return False
        return True

    def _open_widgets(self):
        from ax206_dashboard.compound_ui import SavedWidgetBrowser
        return SavedWidgetBrowser(self)

    def _group_shortcut(self, ungroup):
        if self._can_edit():
            self._group(ungroup)
            return 'break'

    def _select_all(self, event=None):
        if self._can_edit():
            self._choose({item['id'] for item in self.widgets})
            self._redraw()
            return 'break'

    def _nudge(self, event, dx, dy):
        from ax206_dashboard.arrange import move
        if self._can_edit():
            ids = self._selected_ids()
            step = 10 if event.state & 1 else 1
            move([item for item in self.widgets if item['id'] in ids], dx * step, dy * step)
            self._redraw()
            return 'break'

    def _templates(self) -> None:
        self.open_canvases(templates=True)

    def canvas_library(self):
        from ax206_dashboard.canvas_library import CanvasLibrary
        from ax206_dashboard.settings import default_library_folder
        studio = getattr(self.shell, 'studio', None)
        return CanvasLibrary(studio.settings.library_folder if studio is not None else default_library_folder())

    def canvas_document(self, name=None):
        from ax206_dashboard.canvas_library import canvas_document
        return canvas_document({'format': 'ax206-canvas', 'version': 1, 'name': self.canvas_name if name is None else name,
                                'size': [480, 320], 'widgets': self.widgets, 'selected': self.selected,
                                'zoom': self.zoom, 'grid': self.grid.get(), 'snap': self.snap.get(), 'guides': self.guides.get()})

    def _canvas_signature(self, document=None):
        document = self.canvas_document() if document is None else json.loads(json.dumps(document))
        document.pop('name')
        document.pop('selected')
        from ax206_dashboard.compound import layout_copy
        document['widgets'] = layout_copy(document['widgets'], signature=True)
        return json.dumps(document, sort_keys=True)

    def _update_canvas_title(self):
        dirty = self._saved_canvas_signature is None or self._canvas_signature() != self._saved_canvas_signature
        self.canvas_title.configure(text=self.canvas_name + (' *' if dirty else ''))

    def _mark_canvas_saved(self):
        self._saved_canvas_signature = self._canvas_signature()
        self._update_canvas_title()

    def session_canvas_ref(self):
        entry = self.canvas_entry
        filename = entry.path.name if entry is not None and entry.path.resolve().parent == self.canvas_library().saved else None
        return {'name': self.canvas_name, 'file': filename, 'grid': self.grid.get(), 'snap': self.snap.get(), 'guides': self.guides.get()}

    def restore_canvas_ref(self, reference):
        from pathlib import Path
        from ax206_dashboard.canvas_library import CanvasEntry
        if not isinstance(reference, dict):
            return
        name = reference.get('name')
        if not isinstance(name, str) or not name.strip() or len(name) > 120:
            return
        self.canvas_name = name
        self.canvas_entry = None
        self._saved_canvas_signature = None
        for key in ('grid', 'snap', 'guides'):
            if isinstance(reference.get(key), bool):
                getattr(self, key).set(reference[key])
        filename = reference.get('file')
        if isinstance(filename, str) and Path(filename).name == filename and filename.endswith('.canvas.json'):
            library = self.canvas_library()
            entry = CanvasEntry(library.saved / filename, name)
            try:
                saved = library.read(entry)
                self._saved_canvas_signature = self._canvas_signature(saved)
                self.canvas_entry = entry
            except (OSError, ValueError):
                pass
        self._update_canvas_title()

    def save_canvas(self, save_as=False):
        from tkinter import simpledialog, messagebox
        library = self.canvas_library()
        entry = self.canvas_entry
        if entry is not None and (entry.template or entry.path.resolve().parent != library.saved):
            entry = None
        name = self.canvas_name
        if save_as or entry is None:
            name = simpledialog.askstring('Save canvas', 'Canvas name', initialvalue=name,
                                          parent=self.canvas.winfo_toplevel())
            if name is None:
                return False
            entry = None
        try:
            saved = library.save(self.canvas_document(name), entry)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Could not save canvas', str(exc), parent=self.canvas.winfo_toplevel())
            return False
        self.canvas_entry = saved
        self.canvas_name = saved.name
        self._mark_canvas_saved()
        return True

    def open_canvases(self, templates=False):
        from ax206_dashboard.canvas_browser import CanvasBrowser
        return CanvasBrowser(self, templates)

    def save_template(self):
        from tkinter import simpledialog, messagebox
        name = simpledialog.askstring('Save as template (development)',
            'Template name. If it already exists, you can choose to replace it.',
            initialvalue=self.canvas_name, parent=self.canvas.winfo_toplevel())
        if name is None:
            return False
        try:
            library = self.canvas_library()
            document = self.canvas_document(name)
            existing = library.template_named(document['name'])
            if existing is not None and not messagebox.askyesno('Replace template?',
                    f'A template named "{existing.name}" already exists.\n\nReplace it with the current design?',
                    parent=self.canvas.winfo_toplevel(), default='no'):
                return False
            entry = library.save_template(document, existing)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Could not save template', str(exc), parent=self.canvas.winfo_toplevel())
            return False
        messagebox.showinfo('Template replaced' if existing is not None else 'Template created',
                            f'{entry.name} is now available in Choose Template.\n\n{entry.path}',
                            parent=self.canvas.winfo_toplevel())
        return True

    def load_canvas(self, entry, document):
        from tkinter import messagebox
        from ax206_dashboard.canvas_library import canvas_document
        document = canvas_document(document)
        if document['size'] != [480, 320]:
            messagebox.showinfo('Open in Browser Studio', 'Open this custom-size canvas in Browser Studio.',
                                parent=self.canvas.winfo_toplevel())
            return False
        if self._saved_canvas_signature is None or self._canvas_signature() != self._saved_canvas_signature:
            answer = messagebox.askyesnocancel('Unsaved canvas', 'Save the current canvas before replacing it?',
                                              parent=self.canvas.winfo_toplevel())
            if answer is None or (answer and not self.save_canvas()):
                return False
        self.widgets = document['widgets']
        if entry.template:
            from ax206_dashboard.compound import fresh_editor_ids
            fresh_editor_ids(self.widgets)
        self.history.reset()
        self.selected = document['selected']
        self._choose({self.selected} if self.selected else set(), self.selected)
        self.zoom = document['zoom'] if document['zoom'] in ZOOMS else ZOOMS[0]
        self.grid.set(document['grid'])
        self.guides.set(document['guides'])
        self.snap.set(document['snap'])
        self.canvas_entry = None if entry.template else entry
        self.canvas_name = entry.name
        if hasattr(self.shell, 'set_workspace_mode'):
            self.shell.set_workspace_mode('edit')
        self._redraw()
        self._mark_canvas_saved()
        sources = getattr(self.shell, 'sources_page', None)
        if sources is not None:
            sources._push_designer()
        return True

    def _step_zoom(self, direction: int) -> None:
        index = ZOOMS.index(self.zoom) + direction
        self.zoom = ZOOMS[max(0, min(len(ZOOMS) - 1, index))]
        self._redraw()
        if getattr(self.shell, 'workspace_mode', 'edit') == 'preview':
            self.shell.preview_page._paint()

    def _selected_widget(self) -> dict | None:
        return next((item for item in self.widgets if item["id"] == self.selected), None)

    def _press(self, event) -> None:
        if not self._can_edit():
            return
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        self.canvas.focus_set()
        self._drag = None

        self._remember_edit()
        if self._close is not None:
            left, top, size = self._close
            if left <= x <= left + size and top <= y <= top + size:
                self._remove()
                return
        current = next((box for box in self._boxes if box["id"] == self.selected), None)
        widget = self._selected_widget()
        if len(self._selected_ids()) == 1 and not event.state & 1 and current is not None and widget is not None and self._on_handle(x, y, current):
            self._drag = ("resize", x, y, dict(widget))
            return
        for box in reversed(self._boxes):
            if box["x"] <= x <= box["x"] + box["w"] and box["y"] <= y <= box["y"] + box["h"]:
                if event.state & 1:
                    self._select(box['id'], toggle=True)
                    return
                if box['id'] not in self.selection:
                    self._choose({box['id']}, box['id'])
                else:
                    self.selected = box['id']
                self._drag = ('move', x, y, {item['id']: dict(item) for item in self.widgets if item['id'] in self.selection})
                self._redraw()
                return
        previous = self._selected_ids() if event.state & 1 else set()
        self._choose(previous)
        self._drag = ('marquee', x, y, previous)
        self._redraw()

    def _release(self, event):
        if self._drag and self._drag[0] == 'marquee':
            _, x0, y0, previous = self._drag
            x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
            left, right = sorted((x0, x))
            top, bottom = sorted((y0, y))
            ids = {box['id'] for box in self._boxes if left <= box['x'] and top <= box['y']
                   and box['x'] + box['w'] <= right and box['y'] + box['h'] <= bottom}
            self._choose(previous | ids)
            self.canvas.delete('selection-box')
            self._redraw()
        self._drag = None
        self._remember_edit()

    def _on_handle(self, x: float, y: float, box: dict) -> bool:
        width, height = self._view
        handle = max(6, 8 * min(width / DESIGN_W, height / DESIGN_H))
        return box["x"] + box["w"] - handle <= x <= box["x"] + box["w"] and box["y"] + box["h"] - handle <= y <= box["y"] + box["h"]

    def _motion(self, event) -> None:
        if not self._drag or not self._can_edit():
            return
        kind, x0, y0, start = self._drag
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        if kind == 'marquee':
            self.canvas.delete('selection-box')
            self.canvas.create_rectangle(x0, y0, x, y, outline=self.p.cyan, dash=(4, 2), tags='selection-box')
            return
        width, height = self._view
        dx = (x - x0) * DESIGN_W / width
        dy = (y - y0) * DESIGN_H / height
        widget = self._selected_widget()
        if widget is None:
            return
        if kind == "move":
            primary = start[widget['id']]
            dx = self._units(primary['x'] + dx) - primary['x']
            dy = self._units(primary['y'] + dy) - primary['y']
            for item in self.widgets:
                if item['id'] in start:
                    item['x'] = start[item['id']]['x'] + dx
                    item['y'] = start[item['id']]['y'] + dy
        else:
            widget["w"] = self._units(start["w"] + dx, 48)
            widget["h"] = self._units(start["h"] + dy, 32)
        self._redraw()

    def _units(self, value: float, minimum: int | None = None) -> int:
        number = round(value / 8) * 8 if self.snap.get() else round(value)
        if minimum is not None:
            number = max(minimum, number)
        return int(number)

    def _commit(self, entry: tk.Entry, key: str, integer: bool) -> None:
        if self._loading:
            return
        widget = self._selected_widget()
        if widget is None:
            return
        text = entry.get()
        if integer:
            try:
                value = int(text)
                if key in ("w", "h") and value <= 0:
                    raise ValueError("Widget size must be positive")
                ids = self._selected_ids()
                if key in ('x', 'y'):
                    delta = value - widget[key]
                    for item in self.widgets:
                        if item['id'] in ids:
                            item[key] += delta
                elif len(ids) == 1:
                    widget[key] = value
            except ValueError:
                self._put(entry, widget[key])
                return
        else:
            widget[key] = text
        self._redraw()

    def _on_source(self, *_args) -> None:
        if self._loading:
            return
        widget = self._selected_widget()
        if widget is None or widget['kind'] == 'COMPOUND':
            return
        widget["source"] = self.source.get()
        if widget.get('secondary_source'):
            widget.update(value='—', history=[])
            if widget['source'] == 'NET DOWN':
                widget['secondary_source'] = 'NET UP'
            elif widget['source'].startswith('/NET/INTERFACE/') and widget['source'].endswith('/IN'):
                widget['secondary_source'] = widget['source'].removesuffix('/IN') + '/OUT'
            else:
                widget.pop('secondary_source', None)
            for key in ('secondary_value', 'secondary_history'):
                widget.pop(key, None)
        self._redraw()

    def _set_accent(self, colour: str) -> None:
        widget = self._selected_widget()
        if widget is None:
            return
        widget["accent"] = colour
        self._redraw()


def _matches(field, query: str) -> bool:
    if not query:
        return True
    return query in field.label.upper() or query in field.kind.upper()


def _pretty(item: dict) -> str:
    site = item.get("site") or ""
    if site:
        return f"{item['name']}  ·  {site}"
    return str(item["name"])


def _glyph(canvas: tk.Canvas, kind: str, colour: str) -> None:
    if kind == "GAUGE":
        canvas.create_oval(2, 2, 14, 14, outline=colour)
    elif kind == "SPARKLINE":
        canvas.create_line(2, 12, 6, 6, 10, 10, 14, 3, fill=colour)
    elif kind == "CLOCK":
        canvas.create_oval(2, 2, 14, 14, outline=colour)
        canvas.create_line(8, 8, 8, 4, fill=colour)
    else:
        canvas.create_rectangle(2, 4, 14, 12, outline=colour)


def _card(parent: tk.Misc, palette) -> tk.Frame:
    return tk.Frame(
        parent,
        bg=palette.surface,
        highlightthickness=1,
        highlightbackground=palette.line,
        highlightcolor=palette.line,
    )


def _chip(parent: tk.Misc, palette, text: str, colour: str) -> tk.Label:
    return tk.Label(
        parent,
        text=text,
        bg=palette.void,
        fg=colour,
        font=DATA,
        padx=6,
        pady=2,
        highlightthickness=1,
        highlightbackground=colour,
    )
