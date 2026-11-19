"""Desktop shell for the studio. The mockup supplies the layout and the names."""

from __future__ import annotations

import logging
import threading
import tkinter as tk
from dataclasses import asdict

log = logging.getLogger("ax206_dashboard.shell")

from ax206_dashboard.icons import icon_image, mark_image
from ax206_dashboard.settings_ui import SettingsPage
from ax206_dashboard.studio import Studio
from ax206_dashboard.theme import Palette, palette_for, register_brand_fonts
from ax206_dashboard.scrollbar import StudioScrollbar

FONT = ("JetBrains Mono", 10)
DATA = ("Share Tech Mono", 9)
HEAD = ("Rajdhani", 16, "bold")
NAV = ("Rajdhani", 11, "bold")
DISPLAY = ("Orbitron", 18)

# Keep the Displays-page Mosaic shortcuts hidden while the editor is available.
MOSAIC_DISPLAY_CONTROLS_VISIBLE = False

PAGES = (
    ("displays", "DISPLAYS"),
    ("designer", "DESIGNER"),
    ("mosaic", "MOSAIC"),
    ("sources", "DATA SOURCES"),
    ("settings", "SETTINGS"),
)
NAV_ICONS = {
    "displays": "monitor",
    "designer": "edit-pencil",
    "mosaic": "view-grid",
    "sources": "database",
    "settings": "settings",
}


def _plugin_library(settings, folder=None):
    from pathlib import Path

    from ax206_dashboard.plugins import PluginLibrary

    state = None if settings.path is None else Path(settings.path).with_name("plugins.json")
    library = Path(settings.library_folder).expanduser() if folder is None else Path(folder)
    return PluginLibrary(state, library / "plugins")


class StudioWindow:
    def __init__(self, root: tk.Tk, studio: Studio, engine=None, frame_renderer=None) -> None:
        self.root = root
        self.studio = studio
        self.frame_renderer = frame_renderer
        self.desktop = None
        from ax206_dashboard.live import LiveDashboards

        self.live_dashboards = engine if engine is not None else LiveDashboards(
            studio.push_dashboard, show_mosaic=lambda key, pixels: studio.show(key, pixels),
        )
        self.color = "ff8800"
        self._nav: dict[str, tk.Button] = {}
        self._pages: dict[str, tk.Frame] = {}
        self._names: dict[str, tk.Entry] = {}
        self._aliases: dict[str, tk.Entry] = {}
        self._sites: dict[str, tk.Entry] = {}
        register_brand_fonts()
        self.p = palette_for(studio.settings.theme)
        self.plugins = _plugin_library(studio.settings)
        self._page = "displays"
        self.workspace_mode = 'edit'
        root.title("AX206 Dashboard Studio")
        root.configure(bg=self.p.bg)
        root.minsize(1100, 720)

        nav = tk.Frame(root, bg=self.p.void, width=56)
        self._nav_panel = nav
        self._sidebar_expanded = False
        nav.pack(side="left", fill="y")
        nav.pack_propagate(False)
        self._menu_icon = tk.Button(nav, bg=self.p.void, command=self._toggle_sidebar,
                                    relief='flat', borderwidth=0, highlightthickness=1,
                                    highlightbackground=self.p.void, highlightcolor=self.p.cyan,
                                    activebackground=self.p.raised, cursor='hand2', takefocus=True)
        self._menu_icon.pack(pady=(12, 8))
        for page, _label in PAGES:
            if page == "sources":
                tk.Frame(nav, bg=self.p.void).pack(fill="y", expand=True)
            row = tk.Frame(nav, bg=self.p.void, height=44)
            row.pack(fill="x")
            row.pack_propagate(False)
            edge = tk.Frame(row, bg=self.p.void, width=2)
            edge.pack(side="left", fill="y")
            button = tk.Button(
                row,
                command=lambda name=page: self.show(name),
                bg=self.p.void,
                activebackground=self.p.raised,
                relief="flat",
                borderwidth=0,
                highlightthickness=0,
            )
            button.pack(fill="both", expand=True)
            self._nav[page] = (row, edge, button)

        main = tk.Frame(root, bg=self.p.bg)
        main.pack(side="left", fill="both", expand=True)
        header = tk.Frame(main, bg=self.p.void, height=48)
        header.pack(fill="x")
        header.pack_propagate(False)
        self._mark = tk.Label(header, bg=self.p.void)
        self._mark.pack(side="left", padx=(16, 8))
        tk.Label(header, text="SIGMArecon", bg=self.p.void, fg=self.p.text1, font=("Rajdhani", 14, "bold")).pack(side="left")
        tk.Label(header, text="|", bg=self.p.void, fg=self.p.line_strong, font=DATA).pack(side="left", padx=10)
        self._title = tk.Label(header, text="DISPLAYS", bg=self.p.void, fg=self.p.text2, font=("Rajdhani", 13, "bold"))
        self._title.pack(side="left")
        if engine is not None:
            self._button(header, "RESTART ENGINE", self._restart_engine, small=True).pack(side="right", padx=12)
            if getattr(engine, 'restart_agent', None) is not None:
                self._button(header, "RESTART AGENT", self._restart_agent, small=True).pack(side="right", padx=4)
        self._paint_chrome()
        self.status = tk.Label(main, text="", bg=self.p.bg, fg=self.p.amber, font=DATA, anchor="w")
        self.status.pack(fill="x", padx=24, pady=(12, 0))
        host = tk.Frame(main, bg=self.p.bg)
        host.pack(fill="both", expand=True)
        for page, _label in PAGES:
            frame = tk.Frame(host, bg=self.p.bg)
            frame.place(relwidth=1, relheight=1)
            self._pages[page] = frame
        self._build_displays()
        self._build_designer()
        self._build_mosaic()
        self._build_preview()
        self.target_name.trace_add("write", lambda *_args: self._paint_lcds())
        self._build_sources()
        self._build_settings()
        self.show("displays")
        self.reload()
        self.root.after_idle(self._fit_opening)
        self.root.after(100, self._tick_live)
        self.root.bind("<Destroy>", lambda event: self._close_engine() if event.widget is self.root else None, add="+")

    def _close_engine(self) -> None:
        close = getattr(self.live_dashboards, "close", None)
        if close:
            close()
        else:
            self.live_dashboards.stop()

    def _restart_engine(self) -> None:
        try:
            self.live_dashboards.restart()
            self.status.configure(text="Engine restarted; active designs restored.")
        except Exception as exc:
            self.status.configure(text=f"Engine restart failed: {exc}")

    def _restart_agent(self) -> None:
        try:
            self.live_dashboards.restart_agent()
            self.status.configure(text="Local agent restarted; engine assignments restored.")
        except (OSError, RuntimeError, ValueError) as exc:
            self.status.configure(text=f"Local agent restart failed: {exc}")

    def show(self, page: str) -> None:
        log.debug("show page %s", page)
        if page == 'preview':
            self.set_workspace_mode('preview')
            page = 'designer'
        self._page = page
        self._pages[page].tkraise()
        self.mosaic_page.set_visible(page == 'mosaic')
        if page == 'designer' and self.workspace_mode == 'edit':
            self.designer_page._redraw()
        self._title.configure(text=dict(PAGES)[page])
        self._apply_nav()

    def set_workspace_mode(self, mode: str) -> None:
        if mode not in ('edit', 'preview'):
            raise ValueError('Unknown workspace mode')
        self.workspace_mode = mode
        self._workspace_views[mode].tkraise()
        tools = self.designer_page.edit_tools
        history_tools = self.designer_page.history_tools
        if mode == 'edit':
            tools.pack(side='left')
            history_tools.pack(side='left')
            self.designer_page._redraw()
        else:
            tools.pack_forget()
            history_tools.pack_forget()
            self.designer_page._cancel_catalog_drag()
            self.designer_page.canvas.focus_set()
            self.preview_page.canvas.focus_set()
            self.preview_page._paint()
        for name, button in self.designer_page.mode_buttons.items():
            button.configure(relief='sunken' if name == mode else 'flat',
                             bg=self.p.raised if name == mode else self.p.void)

    def reload(self, note: str | None = None) -> None:
        data = self.studio.snapshot()
        self._data = data
        self.status.configure(text=note if note is not None else (data.get("error") or ""))
        self._fill_displays(data)
        self._fill_choices(data)
        self._fill_mosaic(data)
        self._fill_settings(data)

    def _paint_chrome(self) -> None:
        self._mark_photo = mark_image(self.p.name != "light", 24)
        self._mark.configure(image=self._mark_photo, bg=self.p.void)
        self._menu_photo = icon_image("menu", self.p.text2)
        self._menu_icon.configure(image=self._menu_photo, bg=self.p.void)
        self._icon_rest = {page: icon_image(name, self.p.text2) for page, name in NAV_ICONS.items()}
        self._icon_active = {page: icon_image(name, self.p.text1) for page, name in NAV_ICONS.items()}
        self._apply_nav()

    def _apply_nav(self) -> None:
        for page, (row, edge, button) in self._nav.items():
            active = page == self._page
            ground = self.p.raised if active else self.p.void
            row.configure(bg=ground)
            edge.configure(bg=self.p.text1 if active else ground)
            button.configure(
                image=self._icon_active[page] if active else self._icon_rest[page],
                bg=ground,
                activebackground=self.p.raised,
                text=dict(PAGES)[page] if self._sidebar_expanded else '',
                compound='left', anchor='w' if self._sidebar_expanded else 'center',
                padx=12 if self._sidebar_expanded else 0, font=NAV,
                fg=self.p.text1 if active else self.p.text2,
                activeforeground=self.p.text1,
            )

    def _toggle_sidebar(self) -> None:
        self._sidebar_expanded = not self._sidebar_expanded
        self._nav_panel.configure(width=188 if self._sidebar_expanded else 56)
        self._apply_nav()

    def _act(self, error: str | None, ok: str = "") -> None:
        note = error or ok
        self.root.after_idle(lambda: self.reload(note))

    def _build_displays(self) -> None:
        page = self._pages["displays"]
        head = tk.Frame(page, bg=self.p.bg)
        head.pack(fill="x", padx=24, pady=16)
        titles = tk.Frame(head, bg=self.p.bg)
        titles.pack(side="left", fill="x", expand=True)
        tk.Label(titles, text="USB BUS · AX206 · VID 1908 PID 0102", bg=self.p.bg, fg=self.p.text3, font=DATA).pack(anchor="w")
        tk.Label(titles, text="CONNECTED DISPLAYS", bg=self.p.bg, fg=self.p.text1, font=HEAD).pack(anchor="w")
        self.online = tk.Label(head, text="0 / 0", bg=self.p.bg, fg=self.p.text1, font=DISPLAY)
        self.online.pack(side="left", padx=16)
        self.selected = tk.Label(head, text="0", bg=self.p.bg, fg=self.p.text1, font=DISPLAY)
        self.selected.pack(side="left", padx=16)
        self._button(head, "RESCAN", self._rescan).pack(side="left", padx=4)
        self.merge = self._button(head, "SELECT 2+ TO MERGE", lambda: self.show("mosaic"))
        if MOSAIC_DISPLAY_CONTROLS_VISIBLE:
            self.merge.pack(side="left", padx=4)
        body = tk.Frame(page, bg=self.p.bg)
        body.pack(fill="both", expand=True, padx=24)
        self.board = tk.Frame(body, bg=self.p.bg)
        self.board.pack(fill="both", expand=True)
        self.board.bind("<Configure>", lambda _event: self._fit_screens())
        self._board_columns = 0
        self._display_panels: list[tk.Frame] = []
        self.mosaic_panel = BracketPanel(self.board, self.p)
        tk.Label(self.mosaic_panel.body, text="SAVED MOSAICS", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(anchor="w")
        self.mosaic_list = tk.Label(
            self.mosaic_panel.body, text="", bg=self.p.surface, fg=self.p.text1, font=DATA, justify="left", anchor="nw"
        )
        self.mosaic_list.pack(fill="both", expand=True, pady=8)
        self.log_panel = BracketPanel(self.board, self.p)
        tk.Label(self.log_panel.body, text="BUS LOG", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(anchor="w")
        self.bus_log = tk.Label(
            self.log_panel.body, text="", bg=self.p.surface, fg=self.p.text3, font=DATA, justify="left", anchor="nw"
        )
        self.bus_log.pack(fill="both", expand=True, pady=8)

    def _fill_displays(self, data: dict) -> None:
        self.online.configure(text=f"{data['online']} / {data['known']}")
        self.selected.configure(text=str(data["selected"]))
        self.merge.configure(
            text="SELECT 2+ TO MERGE" if data["selected"] < 2 else f"MERGE {data['selected']} INTO MOSAIC",
            state="normal" if data["selected"] >= 2 else "disabled",
        )
        for panel in self._display_panels:
            panel.destroy()
        self._names = {}
        self._aliases = {}
        self._sites = {}
        self._screens = []
        panels = [self._card(item) for item in data["displays"]]
        panels.extend(self._new_card(item) for item in data["discovered"])
        self._display_panels = panels
        self._place_board(panels)
        if not MOSAIC_DISPLAY_CONTROLS_VISIBLE:
            self.mosaic_panel.grid_remove()
            self.log_panel.grid_configure(column=0, columnspan=self._board_columns, padx=0)
        self.root.after_idle(self._fit_screens)
        lines = [
            f"{item['name']}   {item['layout']}   {item['canvas']}   {' · '.join(item['displays'])}"
            for item in data["mosaics"]
        ]
        self.mosaic_list.configure(text="\n".join(lines) or "No mosaic saved.")
        log_lines = [f"{row['time']}  {row['message']}" for row in data["log"]]
        self.bus_log.configure(text="\n".join(log_lines) or "No log lines yet.")

    def _place_board(self, panels: list[tk.Frame]) -> None:
        """One grid. Lower panels share the display columns, so outer edges meet."""

        gap = 12
        count = max(len(panels), 2)
        for index in range(max(count, self._board_columns)):
            self.board.columnconfigure(
                index,
                weight=1 if index < count else 0,
                uniform="board" if index < count else "",
            )
        self._board_columns = count
        self.board.rowconfigure(0, weight=0)
        self.board.rowconfigure(1, weight=1)
        if len(panels) <= 1:
            if panels:
                panels[0].grid(row=0, column=0, columnspan=2, sticky="nsew", padx=0, pady=(0, gap))
            self.mosaic_panel.grid(row=1, column=0, columnspan=1, sticky="nsew", padx=(0, gap), pady=0)
            self.log_panel.grid(row=1, column=1, sticky="nsew", padx=0, pady=0)
            return
        last = len(panels) - 1
        for column, panel in enumerate(panels):
            panel.grid(
                row=0,
                column=column,
                sticky="nsew",
                padx=(0, 0 if column == last else gap),
                pady=(0, gap),
            )
        self.mosaic_panel.grid(
            row=1, column=0, columnspan=last, sticky="nsew", padx=(0, gap), pady=0
        )
        self.log_panel.grid(row=1, column=last, sticky="nsew", padx=0, pady=0)

    def _fit_opening(self) -> None:
        """Open wide and tall enough for every display card and the row beneath."""

        columns = max(len(self._display_panels), 1)
        width, height = opening_size(
            columns,
            self.root.winfo_screenwidth(),
            self.root.winfo_screenheight(),
        )
        self.root.geometry(f"{width}x{height}+8+8")
        self.root.after_idle(self._fit_screens)

    def _fit_screens(self) -> None:
        """Every display preview uses one height, from the panel aspect and the grid."""

        boxes = [preview for preview in getattr(self, "_screens", ()) if preview.winfo_exists()]
        if not boxes:
            return
        height = _preview_height(self.board.winfo_width(), max(len(self._display_panels), 2))
        for preview in boxes:
            preview.use_height(height)

    def _card(self, item: dict) -> tk.Frame:
        panel = BracketPanel(self.board, self.p, hero=bool(item["selected"]))
        card = panel.body
        head = tk.Frame(card, bg=self.p.surface)
        head.pack(fill="x")
        tk.Label(head, text=item["name"], bg=self.p.surface, fg=self.p.text1, font=HEAD).pack(side="left")
        tk.Label(head, text=item.get("site") or "", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="right")
        tk.Frame(card, height=1, bg=self.p.line).pack(fill="x", pady=(8, 0))
        status = tk.Frame(card, bg=self.p.surface)
        status.pack(fill="x", pady=(8, 0))
        connected = bool(item["present"])
        tk.Label(
            status,
            text="● CONNECTED" if connected else "○ OFFLINE",
            bg=self.p.surface,
            fg=self.p.cyan if connected else self.p.text3,
            font=DATA,
        ).pack(side="left")
        tk.Label(
            status,
            text=item["alias"] or "UNASSIGNED",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
        ).pack(side="right")
        preview = PreviewBox(card, self.p)
        preview.pack(fill="x", pady=(10, 0))
        preview.show(item)
        self._screens.append(preview)
        specs = tk.Frame(card, bg=self.p.surface)
        specs.pack(fill="x", pady=(10, 0))
        pairs = (
            ("SERIAL", item["serial"] or "NONE"),
            ("USB PORT", item["place"]),
            ("RESOLUTION", "320 × 480" if item["orientation"] in (90, 270) else "480 × 320"),
            ("PANEL", "3.5 IN · RGB565"),
            ("FIRMWARE", "—"),
            ("FRAME RATE", "—"),
        )
        specs.columnconfigure(0, weight=1)
        specs.columnconfigure(1, weight=1)
        for index, (label, value) in enumerate(pairs):
            cell = tk.Frame(specs, bg=self.p.surface)
            cell.grid(row=index // 2, column=index % 2, sticky="ew", padx=(0, 16), pady=2)
            tk.Label(cell, text=label, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
            tk.Label(cell, text=value, bg=self.p.surface, fg=self.p.text1, font=DATA).pack(anchor="w")
        light = tk.Frame(card, bg=self.p.surface)
        light.pack(fill="x", pady=(10, 0))
        tk.Label(light, text="BACKLIGHT", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="left")
        percent = tk.Label(light, text=f"{item['backlight']}%", bg=self.p.surface, fg=self.p.text1, font=DATA)
        percent.pack(side="right")
        scale = tk.Scale(
            card,
            from_=0,
            to=100,
            orient="horizontal",
            showvalue=False,
            bg=self.p.surface,
            fg=self.p.text1,
            troughcolor=self.p.void,
            activebackground=self.p.text1,
            highlightthickness=0,
            borderwidth=0,
        )
        scale.set(item["backlight"])
        scale.pack(fill="x")
        scale.configure(
            command=lambda value, name=item["name"], label=percent: self._slide_backlight(name, value, label)
        )
        scale.bind("<ButtonRelease-1>", lambda _event, name=item["name"], widget=scale: self._save_backlight(name, widget))
        tk.Label(card, text="ORIENTATION", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", pady=(8, 0))
        facing = tk.StringVar(value=f"{item['orientation']}°")
        menu = tk.OptionMenu(
            card,
            facing,
            "0°",
            "90°",
            "180°",
            "270°",
            "360°",
            command=lambda value, name=item["name"]: self._save_orientation(name, value),
        )
        menu.configure(
            bg=self.p.void,
            fg=self.p.text1,
            activebackground=self.p.raised,
            activeforeground=self.p.text1,
            highlightthickness=1,
            highlightbackground=self.p.line,
            relief="flat",
            font=DATA,
            anchor="w",
        )
        menu.pack(fill="x", pady=(4, 0))
        tk.Label(card, text="LOCATION", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", pady=(10, 0))
        site = tk.Entry(card, bg=self.p.void, fg=self.p.text1, insertbackground=self.p.text1, font=FONT, relief="solid", borderwidth=1)
        site.insert(0, item.get("site") or "")
        site.pack(fill="x", pady=(4, 0))
        self._sites[item["name"]] = site
        tk.Label(card, text="ALIAS", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", pady=(10, 0))
        alias = tk.Entry(card, bg=self.p.void, fg=self.p.text1, insertbackground=self.p.text1, font=FONT, relief="solid", borderwidth=1)
        alias.insert(0, item.get("alias") or "")
        alias.pack(fill="x", pady=(4, 0))
        self._aliases[item["name"]] = alias
        self._button(card, "SET", lambda name=item["name"]: self._set_labels(name), small=True).pack(anchor="w", pady=(4, 0))
        checked = tk.IntVar(value=1 if item["selected"] else 0)
        tk.Checkbutton(
            card,
            text="INCLUDE IN MOSAIC",
            variable=checked,
            command=lambda name=item["name"], var=checked: self._select(name, bool(var.get())),
            bg=self.p.surface,
            fg=self.p.text1,
            selectcolor=self.p.void,
            activebackground=self.p.surface,
            activeforeground=self.p.text1,
            font=DATA,
            state="normal" if item["present"] else "disabled",
        ).pack(anchor="w", pady=(8, 0))
        actions = tk.Frame(card, bg=self.p.surface)
        actions.pack(fill="x", pady=(10, 0))
        if item["present"]:
            self._button(actions, "DESIGN", lambda name=item["name"]: self._design(name), small=True).pack(side="left", padx=(0, 6))
            self._button(actions, "IDENTIFY", lambda name=item["name"]: self._identify(name), small=True).pack(side="left", padx=(0, 6))
            self._button(actions, "⚙", lambda name=item["name"]: self._focus_alias(name), small=True).pack(side="left")
        else:
            self._button(actions, "RECONNECT", self._rescan, small=True).pack(side="left", padx=(0, 6))
        self._button(actions, "FORGET", lambda name=item["name"]: self._forget(name), small=True, danger=not item["present"]).pack(side="left")
        return panel

    def _new_card(self, item: dict) -> tk.Frame:
        panel = BracketPanel(self.board, self.p)
        card = panel.body
        head = tk.Frame(card, bg=self.p.surface)
        head.pack(fill="x")
        tk.Label(head, text="UNSAVED", bg=self.p.surface, fg=self.p.text1, font=HEAD).pack(side="left")
        tk.Label(head, text=item["place"], bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="right")
        tk.Label(card, text="● CONNECTED", bg=self.p.surface, fg=self.p.cyan, font=DATA).pack(anchor="w", pady=(10, 0))
        entry = tk.Entry(card, bg=self.p.void, fg=self.p.text1, insertbackground=self.p.text1, font=FONT, relief="solid", borderwidth=1)
        entry.insert(0, item["suggested"])
        entry.pack(fill="x", pady=(10, 0))
        self._names[item["key"]] = entry
        self._button(card, "ADD", lambda key=item["key"]: self._add(key), small=True).pack(anchor="w", pady=(8, 0))
        return panel

    def _build_designer(self) -> None:
        from ax206_dashboard.designer_page import DesignerPage

        page = self._pages['designer']
        toolbar = tk.Frame(page, bg=self.p.bg)
        toolbar.pack(fill='x')
        content = tk.Frame(page, bg=self.p.bg)
        content.pack(fill='both', expand=True)
        self._workspace_views = {mode: tk.Frame(content, bg=self.p.bg) for mode in ('edit', 'preview')}
        for frame in self._workspace_views.values():
            frame.place(relwidth=1, relheight=1)
        self.designer_page = DesignerPage(self._workspace_views['edit'], self, toolbar_parent=toolbar)

    def _build_mosaic(self) -> None:
        from ax206_dashboard.mosaic_page import MosaicPage

        self.mosaic_page = MosaicPage(self._pages["mosaic"], self)

    def _build_preview(self) -> None:
        from ax206_dashboard.preview_page import PreviewPage

        self.preview_page = PreviewPage(self._workspace_views['preview'], self)
        self.set_workspace_mode('edit')

    def _build_sources(self) -> None:
        from ax206_dashboard.sources_page import SourcesPage

        self.sources_page = SourcesPage(self._pages["sources"], self, sampler=getattr(self.live_dashboards, "sampler", None))

    def switch_library(self, folder) -> None:
        from pathlib import Path
        candidate = _plugin_library(self.studio.settings, folder)
        if candidate.load_error:
            raise OSError(candidate.load_error)
        for view in self.plugins.views():
            if view.plugin.id == 'system-monitor':
                candidate.discover(item.field for item in view.fields)
                for item in view.fields:
                    reading = self.plugins.reading('system-monitor', item.field.id, raw=True)
                    if reading is not None:
                        candidate.remember('system-monitor', item.field.id, reading)
        candidate.folder = Path(folder) / 'plugins'
        self.plugins = candidate
        self.sources_page.library = candidate
        self.designer_page.refresh_catalog()
        self.sources_page._draw_tabs()
        self.sources_page._draw_list()
        if self.sources_page.selected[0] not in {view.plugin.id for view in candidate.views()}:
            self.sources_page.selected = ('system-monitor', 'cpu-load')
            self.sources_page.tab = 'monitor'
        self.sources_page._draw_center()
        self.sources_page.weather_changed()
        self.sources_page._paint()
        self.sources_page._push_designer()

    def _build_settings(self) -> None:
        self.settings_page = SettingsPage(self._pages["settings"], self)
        self.theme_choice = self.settings_page.theme_choice
        self.level = self.settings_page.level
        self._level_buttons = self.settings_page.level_buttons
        self.developer_toggle = self.settings_page.developer_toggle
        self.developer_state = self.settings_page.developer_state
        self.log_file = self.settings_page.log_file

    def _fill_choices(self, data: dict) -> None:
        self.designer_page.fill(data)
        self.preview_page.fill(data)
        self._paint_lcds()

    def _fill_mosaic(self, data: dict) -> None:
        self.mosaic_page.fill(data)

    def _fill_settings(self, data: dict) -> None:
        self.settings_page.fill(data)

    def _paint_lcds(self) -> None:
        if not hasattr(self, "_data"):
            return
        self.designer_page.sync(self._named(self.target_name.get()))

    def _paint_one(self, frame: tk.Frame, item: dict | None) -> None:
        frame.configure(bg=self._thumb(item or {"present": False, "color": None}))

    def _named(self, name: str) -> dict | None:
        for item in self._data["displays"]:
            if item["name"] == name:
                return item
        return None

    def _select(self, name: str, on: bool) -> None:
        log.debug("select %s %s", name, on)
        self._act(self.studio.select(name, on))

    def _identify(self, name: str) -> None:
        log.debug("identify %s", name)
        self._run_panel(lambda: self.studio.identify(name))

    def _forget(self, name: str) -> None:
        log.debug("forget %s", name)
        self._act(self.studio.forget(name))

    def _rescan(self) -> None:
        log.debug("rescan")
        self._act(self.studio.scan())

    def _slide_backlight(self, name: str, value: str, label: tk.Label) -> None:
        label.configure(text=f"{int(float(value))}%")

    def _save_backlight(self, name: str, widget: tk.Scale) -> None:
        level = int(widget.get())
        log.debug("backlight %s %s", name, level)
        self._act(self.studio.set_backlight(name, level))

    def _save_orientation(self, name: str, value: str) -> None:
        orientation = int(value.rstrip("°"))
        log.debug("orientation %s %s", name, orientation)
        self._act(self.studio.set_orientation(name, orientation))

    def _run_panel(self, action) -> None:
        """Send a frame without freezing the window. USB can stall for several seconds."""

        self.status.configure(text="Sending to the panel…")

        def work() -> None:
            try:
                error = action()
            except Exception as exc:
                error = str(exc)
            self.root.after(0, lambda: self._act(error))

        threading.Thread(target=work, daemon=True).start()

    def _focus_alias(self, name: str) -> None:
        log.debug("display settings %s", name)
        entry = self._aliases.get(name)
        if entry is not None:
            entry.focus_set()

    def _set_labels(self, name: str) -> None:
        site = self._sites.get(name)
        alias = self._aliases.get(name)
        location = site.get() if site is not None else ""
        label = alias.get() if alias is not None else ""
        log.debug("set labels %s location %r alias %r", name, location, label)
        error = self.studio.set_location_label(name, location)
        if error:
            self._act(error)
            return
        error = self.studio.set_alias(name, label)
        if error:
            self._act(error)
            return
        self._run_panel(lambda: self.studio.apply_to_panel(name))

    def _add(self, key: str) -> None:
        entry = self._names.get(key)
        name = entry.get() if entry is not None else ""
        log.debug("add display %s key %s", name, key)
        self._act(self.studio.add(key, name))

    def _design(self, name: str) -> None:
        log.debug("design %s", name)
        self.target_name.set(name)
        self.show("designer")
        self._paint_lcds()

    def _paint_target(self, color: str) -> None:
        self.color = color
        name = self.target_name.get()
        log.debug("paint %s %s", name, color)
        if name:
            self._act(self.studio.paint_display(name, color))

    def _push_target(self) -> None:
        self._push_design(self.target_name.get())

    def _push_design(self, name: str) -> None:
        if not name:
            self._act("Select a target display first.")
            return
        try:
            self.live_dashboards.start(name, self.designer_page.widgets)
        except (OSError, RuntimeError, ValueError, StopIteration) as exc:
            self.status.configure(text=f"Could not push {name}: {exc or 'Display is no longer saved.'}")
            return
        self.status.configure(text=f"Live updates: {name} · every second")

    def _stop_live(self) -> None:
        try:
            self.live_dashboards.stop()
        except (OSError, RuntimeError, ValueError) as exc:
            self.status.configure(text=f"Could not stop updates: {exc}")
            return
        self.mosaic_page.stop_updates()
        self.status.configure(text="Live updates stopped.")

    def _tick_live(self) -> None:
        try:
            self._poll_live()
        except Exception as exc:
            self.status.configure(text=f"Engine unavailable: {exc}")
        finally:
            self.root.after(100, self._tick_live)

    def _poll_live(self) -> None:
        monitor = self.plugins.view("system-monitor")
        fields = monitor.fields if monitor.enabled else ()
        weather = self.plugins.view('weather')
        if weather.enabled:
            fields += weather.fields
        configure_weather = getattr(self.live_dashboards, 'configure_weather', None)
        if configure_weather:
            configure_weather(self.sources_page.weather_config())
        updates = self.live_dashboards.tick(fields)
        mosaic_update = getattr(self.live_dashboards, 'mosaic_update', None)
        if mosaic_update is not None:
            self.mosaic_page.apply_live_update(mosaic_update)
        telemetry = getattr(self.live_dashboards, 'telemetry', None)
        refreshed = telemetry is not None and telemetry is not getattr(self, '_last_telemetry', None)
        if refreshed:
            self._last_telemetry = telemetry
            self.sources_page.apply_sweep(telemetry)
            if self._page == 'designer' and self.workspace_mode == 'preview':
                self.preview_page._paint()
        for name, error, readings, values in updates:
            if error:
                self.status.configure(text=f"Updates stopped for {name}: {error}. Push to retry.")
                continue
            for field_id, reading in readings.items():
                if field_id != 'outdoor':
                    self.plugins.remember("system-monitor", field_id, reading)
            if name == self.target_name.get():
                # A completed frame can carry the previous address preference.
                # Apply current field options to its raw samples before showing it.
                from ax206_dashboard.sensors import source_value
                values = dict(values)
                for item in fields:
                    if item.field.id in readings:
                        values[item.field.source] = source_value(readings[item.field.id], item)
                histories = {item.field.source: readings[item.field.id].history for item in fields if item.field.id in readings}
                numbers = {item.field.source: readings[item.field.id].number for item in fields if item.field.id in readings}
                from ax206_dashboard.network_display import interface_contexts
                self.designer_page.apply_sensor_values(values, histories, numbers, network=interface_contexts(fields, values), weather=self.sources_page._weather_state)
            if self._page == 'designer' and self.workspace_mode == 'preview' and name == self.preview_name.get():
                self.preview_page._paint()
        if self._page == 'mosaic' and (refreshed or updates):
            self.mosaic_page.refresh_preview()
        active = list(self.live_dashboards.targets)
        if mosaic_update and mosaic_update['active']:
            active.append('Mosaic')
        self.designer_page.live_status.configure(text='LIVE · ' + ', '.join(active) if active else 'UPDATES STOPPED')

    def _push_preview(self) -> None:
        self._push_design(self.preview_name.get())

    def _push_mosaic(self, arrangement, revision, *, widgets=None, excluded=()) -> str | None:
        names = arrangement.displays
        panels = {panel.name: asdict(panel) for panel in self.studio.desk.store.displays if panel.name in names}
        if widgets is None:
            widgets = self.designer_page.widgets
        try:
            options = {'name': self.mosaic_name.get()} if getattr(self.live_dashboards, 'owns_assignments', False) else {}
            self.live_dashboards.start_mosaic(arrangement, widgets, panels, revision, excluded=excluded, **options)
        except Exception as exc:
            self.status.configure(text=f"Mosaic could not start: {exc}")
            return str(exc) or type(exc).__name__
        self.status.configure(text="Mosaic live updates started.")
        return None

    def _retry_mosaic(self, name, revision):
        panel = next((item for item in self.studio.desk.store.displays if item.name == name), None)
        if panel is None:
            self.status.configure(text=f"{name} is no longer a saved display.")
            return None
        try:
            return self.live_dashboards.retry_mosaic(name, asdict(panel), revision)
        except (OSError, RuntimeError, ValueError) as exc:
            self.status.configure(text=f"Could not retry {name}: {exc}")
            return None

    def _save_mosaic(self) -> None:
        log.debug("save mosaic %s", self.mosaic_name.get())
        self._act(self.studio.save_mosaic(self.mosaic_name.get()))

    def _save_level(self) -> None:
        log.debug("logging level %s", self.level.get())
        self._act(self.studio.set_logging_level(self.level.get()))

    def _save_theme(self) -> None:
        choice = self.theme_choice.get()
        log.debug("theme %s", choice)
        error = self.studio.set_theme(choice)
        if error is None:
            self._apply_palette(palette_for(self.studio.settings.theme))
        self._act(error)

    def _save_appearance(self, **fields) -> None:
        log.debug("appearance %s", fields)
        error = self.studio.set_appearance(**fields)
        self._act(error)

    def _reset_appearance(self) -> None:
        log.debug("reset appearance")
        error = self.studio.reset_appearance()
        if error is None:
            self._apply_palette(palette_for(self.studio.settings.theme))
        self._act(error, "Appearance reset")

    def _save_general(self, **fields) -> None:
        log.debug("general %s", fields)
        self._act(self.studio.set_general(**fields))

    def _reset_general(self) -> None:
        log.debug("reset general")
        self._act(self.studio.reset_general(), "General reset")

    def _save_logging(self, **fields) -> None:
        log.debug("logging %s", fields)
        self._act(self.studio.set_logging(**fields))

    def _reset_logging(self) -> None:
        log.debug("reset logging")
        self._act(self.studio.reset_logging(), "Logging reset")

    def _pick_log_folder(self) -> None:
        from pathlib import Path
        from tkinter import filedialog

        current = self.studio.settings.log_folder
        initial = current if Path(current).is_dir() else str(Path("logs"))
        picked = filedialog.askdirectory(parent=self.root, title="Log folder", initialdir=initial)
        if not picked:
            return
        self._act(self.studio.set_logging(log_folder=picked))

    def _copy_log_tail(self) -> None:
        text = self.settings_page.tail.get("1.0", "end").strip()
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._act(None, "Log tail copied")

    def _open_log_folder(self) -> None:
        import os

        folder = self.studio.log_path.parent
        log.debug("open log folder %s", folder)
        if not folder.exists():
            self._act(None, f"The log folder is not there yet. {folder}")
            return
        os.startfile(folder)
        self._act(None, f"Opened {folder}")

    def _save_displays(self, **fields) -> None:
        log.debug("displays %s", fields)
        self._act(self.studio.set_displays(**fields))

    def _reset_displays(self) -> None:
        log.debug("reset displays")
        self._act(self.studio.reset_displays(), "Displays reset")

    def _save_privacy(self, **fields) -> None:
        log.debug("privacy %s", fields)
        self._act(self.studio.set_privacy(**fields))

    def _save_port(self, text: str) -> None:
        try:
            port = int(str(text).strip())
        except ValueError:
            self._act("Host agent port must be from 1024 to 65535")
            return
        self._act(self.studio.set_privacy(host_agent_port=port))

    def _reset_privacy(self) -> None:
        log.debug("reset privacy")
        self._act(self.studio.reset_privacy(), "Privacy reset")

    def _clear_cache(self) -> None:
        from ax206_dashboard.settings import default_cache_folder

        folder = default_cache_folder()
        log.debug("clear cache %s", folder)
        removed = self.studio.clear_cache(folder)
        if removed <= 0:
            self._act(None, "There is no cache.")
            return
        self._act(None, "Cache cleared")

    def _remove_secrets(self) -> None:
        from tkinter import messagebox

        log.debug("remove secrets")
        if not self.studio.settings.access_token:
            self._act(None, "No secrets are stored.")
            return
        agreed = messagebox.askyesno(
            "Remove secrets",
            "Remove the stored access token? Windows credentials are left as they are.",
            parent=self.root,
        )
        if not agreed:
            return
        self._act(self.studio.clear_stored_secrets(), "Access token removed.")

    def _check_for_updates(self) -> None:
        log.debug("check for updates")
        self._act(None, "Update checks are not available yet.")

    def _show_licences(self) -> None:
        import tkinter as tk

        from ax206_dashboard.about import licence_lines

        log.debug("show licences")
        top = tk.Toplevel(self.root)
        top.title("Licences")
        top.configure(bg=self.p.bg)
        top.transient(self.root)
        for line in licence_lines():
            tk.Label(top, text=line, bg=self.p.bg, fg=self.p.text1, font=DATA, anchor="w", justify="left").pack(
                anchor="w", padx=16, pady=4
            )
        self._button(top, "CLOSE", top.destroy).pack(anchor="e", padx=16, pady=12)

    def _report_problem(self) -> None:
        path = self.studio.log_path
        log.debug("report a problem %s", path)
        self._act(None, f"The log is {path}")

    def _refresh_about(self) -> None:
        from ax206_dashboard.about import clear_about_cache

        log.debug("refresh about")
        clear_about_cache()
        self._act(None, "About refreshed")

    def _pick_library_folder(self) -> None:
        from pathlib import Path
        from tkinter import filedialog

        current = self.studio.settings.library_folder
        initial = current if Path(current).is_dir() else str(Path.home() / "Documents")
        picked = filedialog.askdirectory(parent=self.root, title="Library folder", initialdir=initial)
        if not picked:
            return
        self._act(self.studio.set_general(library_folder=picked))

    def _import_settings(self) -> None:
        from pathlib import Path
        from tkinter import filedialog

        picked = filedialog.askopenfilename(
            parent=self.root,
            title="Import settings",
            filetypes=[("JSON", "*.json"), ("All files", "*.*")],
        )
        if not picked:
            return
        error = self.studio.import_settings(Path(picked))
        if error is None:
            self._apply_palette(palette_for(self.studio.settings.theme))
        self._act(error, "Settings imported")

    def _export_settings(self) -> None:
        from pathlib import Path
        from tkinter import filedialog

        picked = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export settings",
            defaultextension=".json",
            initialfile="settings.json",
            filetypes=[("JSON", "*.json")],
        )
        if not picked:
            return
        self._act(self.studio.export_settings(Path(picked)), "Settings exported")

    def _apply_palette(self, new: Palette) -> None:
        mapping = {old: new.pairs()[name] for name, old in self.p.pairs().items()}
        self._recolor(self.root, mapping)
        self.p = new
        self.designer_page.p = new
        self.preview_page.p = new
        self.mosaic_page.p = new
        self._retint(self.root)
        self.designer_page._paint_view_toggles()
        self.mosaic_page._paint_bezel_toggle()
        self.mosaic_page._update_push_status()
        self.mosaic_page.gap_scale.apply_palette(new)
        self._paint_chrome()
        self.settings_page.apply_palette(new)
        self.sources_page.apply_palette(new)
        self.show(self._page)

    def _recolor(self, widget, mapping: dict[str, str]) -> None:
        for option in ("bg", "fg", "activebackground", "activeforeground", "selectcolor", "highlightbackground", "insertbackground"):
            try:
                value = str(widget.cget(option))
            except tk.TclError:
                continue
            if value in mapping:
                widget.configure(**{option: mapping[value]})
        for child in widget.winfo_children():
            self._recolor(child, mapping)

    def _retint(self, widget) -> None:
        if isinstance(widget, (BracketPanel, StudioScrollbar)):
            widget.set_palette(self.p)
        for child in widget.winfo_children():
            self._retint(child)

    def _toggle_developer(self) -> None:
        on = not self.studio.settings.developer_mode
        error = self.studio.set_developer_mode(on)
        log.log(logging.DEBUG if on else logging.WARNING, "developer mode %s", "on" if on else "off")
        self._act(error)

    def _save_developer(self, **fields) -> None:
        log.debug("developer %s", {key: value for key, value in fields.items() if key != "access_token"})
        self._act(self.studio.set_developer(**fields))

    def _reset_developer(self) -> None:
        log.debug("reset developer")
        self._act(self.studio.reset_developer(), "Developer reset")

    def _export_diagnostic(self) -> None:
        from pathlib import Path
        from tkinter import filedialog

        picked = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export diagnostic bundle",
            defaultextension=".zip",
            initialfile="ax206-diagnostic.zip",
            filetypes=[("Zip", "*.zip")],
        )
        if not picked:
            return
        self._act(self.studio.export_diagnostic(Path(picked)), "Diagnostic bundle exported")

    def _open_usb_console(self) -> None:
        log.debug("usb console")
        self._act(None, "USB console is not available.")

    def _restart_host_agent(self) -> None:
        log.debug("restart host agent")
        self._act(None, "Host agent is not running.")

    def _reflash_firmware(self) -> None:
        log.debug("reflash firmware")
        self._act(None, "Re-flash is not available.")

    def _button(self, parent, text: str, command, small: bool = False, danger: bool = False) -> tk.Button:
        ink = self.p.red if danger else self.p.text1
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=self.p.surface,
            fg=ink,
            activebackground=self.p.raised,
            activeforeground=ink,
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
            padx=10,
            pady=4 if small else 6,
            font=DATA,
        )

    def _refill_menu(self, menu: tk.OptionMenu, variable: tk.StringVar, names: list[str]) -> None:
        current = variable.get()
        widget_menu = menu["menu"]
        widget_menu.delete(0, "end")
        for name in names:
            widget_menu.add_command(label=name or "(none)", command=lambda value=name: variable.set(value))
        if current not in names:
            variable.set(names[0])


    def _scaled(self, hex_color: str, level: int) -> str:
        factor = max(0, min(100, int(level))) / 100
        red = int(int(hex_color[0:2], 16) * factor)
        green = int(int(hex_color[2:4], 16) * factor)
        blue = int(int(hex_color[4:6], 16) * factor)
        return f"#{red:02x}{green:02x}{blue:02x}"

    def _thumb(self, item: dict) -> str:
        if item.get("plate"):
            return "#000000"
        if item.get("present") and item.get("color"):
            return self._scaled(item["color"], item.get("backlight", 100))
        return self.p.raised

    def _preview(self, thumb: tk.Frame, item: dict) -> None:
        bg = self._thumb(item)
        ink = self._scaled("ffffff", item.get("backlight", 100)) if item.get("plate") else self.p.text3
        if not item["present"]:
            tk.Label(thumb, text="NO SIGNAL", bg=bg, fg=ink, font=DATA).pack(expand=True)
            return
        if item.get("plate"):
            block = tk.Frame(thumb, bg=bg)
            block.pack(expand=True)
            if item.get("alias"):
                tk.Label(block, text=item["alias"], bg=bg, fg=ink, font=HEAD).pack()
                tk.Label(block, text=item["name"], bg=bg, fg=ink, font=NAV).pack()
            else:
                tk.Label(block, text=item["name"], bg=bg, fg=ink, font=HEAD).pack()
            return
        if not item["color"]:
            tk.Label(thumb, text="NO COLOR YET", bg=bg, fg=self.p.text3, font=DATA).pack(expand=True)


class PreviewBox(tk.Canvas):
    """A fixed landscape bezel. Rotation changes the screen drawn inside it."""

    def __init__(self, parent, palette: Palette) -> None:
        super().__init__(
            parent,
            bg=palette.void,
            height=120,
            highlightthickness=1,
            highlightbackground=palette.line,
            highlightcolor=palette.line,
        )
        self.palette = palette
        self.item: dict | None = None
        self._photo = None
        self._drawn = (0, 0, None)
        self._frame_height = 0
        self.bind("<Configure>", lambda _event: self.redraw())

    def show(self, item: dict) -> None:
        self.item = item
        self._drawn = (0, 0, None)
        self.redraw()

    def use_height(self, height: int) -> None:
        """Apply the shared preview height. Every display panel receives the same value."""

        if height < 40:
            return
        if self._frame_height != height:
            self._frame_height = height
            self.configure(height=height)
            self._drawn = (0, 0, None)
        self.redraw()

    def paint_for_test(self, width: int, height: int) -> None:
        self._frame_height = height
        self.configure(width=width, height=height)
        self._drawn = (0, 0, None)
        self._paint(width, height)

    def redraw(self) -> None:
        width = self.winfo_width()
        height = self._frame_height or self.winfo_height()
        if width < 40 or height < 40 or self.item is None:
            return
        self._paint(width, height)

    def _paint(self, width: int, height: int) -> None:
        angle = int(self.item.get("orientation") or 0)
        if self._drawn == (width, height, angle):
            return
        self.delete("all")
        pad = 10
        if angle in (90, 270):
            inner_h = height - pad * 2
            inner_w = max(36, int(inner_h * 320 / 480))
            x = (width - inner_w) // 2
            y = pad
        else:
            x, y = pad, pad
            inner_w = max(1, width - pad * 2)
            inner_h = max(1, height - pad * 2)
        self.create_rectangle(
            x,
            y,
            x + inner_w,
            y + inner_h,
            outline=self.palette.text1,
            width=1,
            fill="#000000",
            tags="screen",
        )
        if not self.item.get("present"):
            self.create_text(
                x + inner_w / 2,
                y + inner_h / 2,
                text="NO SIGNAL",
                fill=self.palette.text3,
                font=DATA,
                tags="text",
            )
            self._drawn = (width, height, angle)
            return
        pixels, src_w, src_h = _rotated_text(self.item, angle)
        _draw_ink(
            self,
            pixels,
            src_w,
            src_h,
            x + 8,
            y + 8,
            max(1, inner_w - 16),
            max(1, inner_h - 16),
        )
        self._drawn = (width, height, angle)


def opening_size(columns: int, screen_w: int, screen_h: int) -> tuple[int, int]:
    """Match the device-manager frame: two full cards are 1330×1365.

    Extra displays add one card's width. The window is never maximized.
    """

    columns = max(1, columns)
    card = (1330 - 56 - 48 - 12) / 2
    width = round(56 + 48 + columns * card + 12 * (columns - 1))
    height = 1365
    return min(width, max(800, screen_w - 16)), min(height, max(640, screen_h - 48))


def _preview_height(board_width: int, columns: int, gap: int = 12) -> int:
    """One landscape preview height for every display panel.

    The panel is 480×320, so the frame height is two thirds of one grid column
    after the gutters and the card padding.
    """

    columns = max(1, columns)
    if board_width < 80:
        return 120
    column = (board_width - gap * (columns - 1)) / columns
    inner = max(40, column - 32)
    return max(96, round(inner * 320 / 480))


def _rotated_text(item: dict, angle: int) -> tuple[bytes, int, int]:
    """Upright name plate, then turned so the preview matches the panel."""

    from ax206_dashboard.plate import render_plate
    from ax206_dashboard.present import rotate_clockwise, scale_brightness

    width, height = 240, 160
    pixels = render_plate(width, height, item["name"], item.get("alias") or "")
    # The preview stays readable. The panel itself still uses the real backlight.
    pixels = scale_brightness(pixels, max(70, int(item.get("backlight", 100))))
    turns = {0: 0, 90: 1, 180: 2, 270: 3, 360: 2}[angle]
    for _ in range(turns):
        pixels = rotate_clockwise(pixels, width, height)
        width, height = height, width
    return pixels, width, height


def _draw_ink(canvas: tk.Canvas, pixels: bytes, src_w: int, src_h: int, x: int, y: int, box_w: int, box_h: int) -> None:
    """Draw the lit pixels of a rotated name, centered in the screen rectangle."""

    min_x = min_y = 10**9
    max_x = max_y = -1
    lit: list[tuple[int, int]] = []
    for sy in range(src_h):
        row = sy * src_w * 2
        for sx in range(src_w):
            index = row + sx * 2
            if pixels[index] <= 16 and pixels[index + 1] <= 16:
                continue
            lit.append((sx, sy))
            min_x = min(min_x, sx)
            min_y = min(min_y, sy)
            max_x = max(max_x, sx)
            max_y = max(max_y, sy)
    if not lit:
        return
    span_x = max_x - min_x + 1
    span_y = max_y - min_y + 1
    scale = min(box_w / span_x, box_h / span_y)
    origin_x = x + (box_w - span_x * scale) / 2
    origin_y = y + (box_h - span_y * scale) / 2
    cell = max(1, int(scale))
    for sx, sy in lit:
        px = origin_x + (sx - min_x) * scale
        py = origin_y + (sy - min_y) * scale
        canvas.create_rectangle(px, py, px + cell, py + cell, outline="", fill="#ffffff", tags="text")


class BracketPanel(tk.Frame):
    """A SIGMAorbital panel: 1 px `--line` border and `--text-1` corner brackets."""

    def __init__(self, parent, palette: Palette, hero: bool = False) -> None:
        super().__init__(
            parent,
            bg=palette.surface,
            highlightthickness=1,
            highlightbackground=palette.line,
            highlightcolor=palette.line,
        )
        self.palette = palette
        self.hero = hero
        self.body = tk.Frame(self, bg=palette.surface)
        self.body.pack(fill="both", expand=True, padx=16, pady=14)
        self._corners: list[tk.Canvas] = []
        for _ in range(4):
            self._corners.append(tk.Canvas(self, highlightthickness=0, bd=0))
        self.bind("<Configure>", lambda _event: self._place())
        self.after_idle(self._place)

    def set_palette(self, palette: Palette) -> None:
        self.palette = palette
        self.configure(bg=palette.surface, highlightbackground=palette.line, highlightcolor=palette.line)
        self.body.configure(bg=palette.surface)
        self._place()

    def _place(self) -> None:
        arm = 16 if self.hero else 10
        width = max(self.winfo_width(), arm * 2)
        height = max(self.winfo_height(), arm * 2)
        spots = ((0, 0, "tl"), (width - arm, 0, "tr"), (0, height - arm, "bl"), (width - arm, height - arm, "br"))
        for canvas, (x, y, kind) in zip(self._corners, spots):
            canvas.configure(width=arm, height=arm, bg=self.palette.surface)
            canvas.place(x=x, y=y)
            self._draw(canvas, kind, arm)

    def _draw(self, canvas: tk.Canvas, kind: str, arm: int) -> None:
        canvas.delete("all")
        ink = self.palette.text1
        last = arm - 1
        if kind == "tl":
            canvas.create_line(0, 1, arm, 1, fill=ink, width=2)
            canvas.create_line(1, 0, 1, arm, fill=ink, width=2)
        elif kind == "tr":
            canvas.create_line(0, 1, last, 1, fill=ink, width=2)
            canvas.create_line(last - 1, 0, last - 1, arm, fill=ink, width=2)
        elif kind == "bl":
            canvas.create_line(0, last - 1, arm, last - 1, fill=ink, width=2)
            canvas.create_line(1, 0, 1, last, fill=ink, width=2)
        else:
            canvas.create_line(0, last - 1, last, last - 1, fill=ink, width=2)
            canvas.create_line(last - 1, 0, last - 1, last, fill=ink, width=2)


class HorizontalToggle(tk.Canvas):
    """SIGMAorbital `.so-toggle`: a 28×14 track and an 8 px square knob."""

    def __init__(self, parent, command, palette: Palette) -> None:
        super().__init__(parent, width=28, height=14, bg=palette.surface, highlightthickness=1,
                         highlightbackground=palette.surface, highlightcolor=palette.cyan, takefocus=True)
        self.palette = palette
        self._command = command
        self.bind("<Button-1>", self._click)
        self.bind("<space>", lambda _event: self.invoke())
        self.bind("<Return>", lambda _event: self.invoke())
        self.draw(False)

    def _click(self, _event) -> None:
        self.focus_set()
        self.invoke()

    def invoke(self) -> None:
        self._command()

    def draw(self, on: bool) -> None:
        self.delete("all")
        self.configure(bg=self.palette.surface, highlightbackground=self.palette.surface, highlightcolor=self.palette.cyan)
        edge = self.palette.text1 if on else self.palette.line_strong
        self.create_rectangle(1, 1, 28, 14, outline=edge, width=1)
        self.create_rectangle(2, 2, 27, 13, fill=self.palette.void, outline="")
        knob = 16 if on else 2
        ink = self.palette.text1 if on else self.palette.line_strong
        self.create_rectangle(knob, 2, knob + 8, 10, fill=ink, outline="", tags="knob")
