"""Physical preview of the Designer frame at device colour depth."""

from __future__ import annotations

import tkinter as tk
from ax206_dashboard.scrollbar import StudioScrollbar

from PIL import Image, ImageTk

from ax206_dashboard.dashboard_art import default_widgets
from ax206_dashboard.present import dashboard_frame
from ax206_dashboard.render import frame_image
from ax206_dashboard.theme import register_brand_fonts

DATA = ("Share Tech Mono", 9)
NAV = ("Rajdhani", 11, "bold")

SCALES = (
    ("true", "TRUE SIZE", 336, 224, "1 PANEL PIXEL = 0.70 SCREEN PX"),
    ("125", "125%", 600, 400, "1 PANEL PIXEL = 1.25 SCREEN PX"),
    ("200", "200%", 960, 640, "1 PANEL PIXEL = 2.00 SCREEN PX"),
)
ORIENTS = (
    ("0°", "0° · LANDSCAPE"),
    ("90°", "90° · PORTRAIT"),
    ("180°", "180° · LANDSCAPE"),
    ("270°", "270° · PORTRAIT"),
)
PLAN = (
    ("CPU · GPU LOAD", "1000 MS"),
    ("CPU TEMP", "2000 MS"),
    ("LOCAL TIME", "1000 MS"),
    ("NET DOWN", "500 MS"),
    ("RAM · DISK", "5000 MS"),
)


class PreviewPage:
    def __init__(self, parent: tk.Frame, shell) -> None:
        register_brand_fonts()
        self.shell = shell
        self.p = shell.p
        self.scale = tk.StringVar(value="125")
        self.orientation = tk.StringVar(value="0°")
        self.pixel_grid = tk.BooleanVar(value=False)
        self.banding = tk.BooleanVar(value=True)
        self.live = tk.BooleanVar(value=True)
        self._displays: dict[str, dict] = {}
        self._filling = False

        self.unified = hasattr(shell, 'workspace_mode')
        self.shell.preview_name = shell.target_name if self.unified else tk.StringVar()
        page = parent
        body = tk.Frame(page, bg=self.p.bg)
        body.pack(fill="both", expand=True, padx=24, pady=16)

        left = tk.Frame(body, bg=self.p.bg, width=250)
        left.pack(side="left", fill="y", padx=(0, 12))
        left.pack_propagate(False)
        self._build_simulation(left)
        self._build_hardware(left)

        centre = _card(body, self.p)
        centre.pack(side="left", fill="both", expand=True, padx=(0, 12))
        head = tk.Frame(centre, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 0))
        tk.Label(head, text="PHYSICAL PREVIEW", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        self.badge = tk.Label(head, text="125%", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.badge.pack(side="right")
        chips = tk.Frame(centre, bg=self.p.surface)
        chips.pack(fill="x", padx=12, pady=8)
        _chip(chips, self.p, "DESIGNER DATA", self.p.amber).pack(side="left")
        _chip(chips, self.p, "SNAPSHOT", self.p.cyan).pack(side="left", padx=8)
        tk.Label(
            chips,
            text="3.5 IN · 73 × 49 MM ACTIVE AREA · 165 PPI",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
        ).pack(side="right")
        stage = tk.Frame(centre, bg=self.p.surface)
        stage.pack(fill="both", expand=True, padx=12)
        self.shell.preview_lcd = tk.Frame(stage, bg=self.p.void)
        self.shell.preview_lcd.pack()
        self.canvas = tk.Canvas(self.shell.preview_lcd, width=600, height=400, bg="#07080a", highlightthickness=0)
        self.canvas.pack()
        self.scroll = StudioScrollbar(centre, self.p, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=self.scroll.set)
        self.scroll.pack(fill="x", padx=12, pady=(4, 0))
        foot = tk.Frame(centre, bg=self.p.surface)
        foot.pack(fill="x", padx=12, pady=(4, 12))
        tk.Label(foot, text='AX206 · 3.5"', bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="left")
        self.ratio = tk.Label(foot, text="", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.ratio.pack(side="right")

        right = tk.Frame(body, bg=self.p.bg, width=250)
        right.pack(side="left", fill="y")
        right.pack_propagate(False)
        self._build_telemetry(right)
        self._build_plan(right)

        self.shell.preview_name.trace_add("write", self._on_name)
        self._paint()

    def fill(self, data: dict) -> None:
        displays = list(data.get("displays") or [])
        self._displays = {item["name"]: item for item in displays}
        self._filling = True
        self._display_menu.delete(0, "end")
        for item in displays:
            self._display_menu.add_command(label=_pretty(item), command=lambda name=item["name"]: self._pick(name))
        current = self.shell.preview_name.get()
        if current not in self._displays:
            self.shell.preview_name.set(displays[0]["name"] if displays else "")
        item = self._displays.get(self.shell.preview_name.get())
        if item:
            self.backlight.set(int(item.get("backlight", 80)))
            self._apply_orientation(f"{int(item.get('orientation', 0))}°", save=False)
            self.display_face.configure(text=_pretty(item))
            self.sim_name.configure(text=item["name"])
        else:
            self.display_face.configure(text="—")
            self.sim_name.configure(text="—")
        self._filling = False
        self._paint()

    def _build_simulation(self, parent: tk.Frame) -> None:
        card = _card(parent, self.p)
        card.pack(fill="x", pady=(0, 12))
        head = tk.Frame(card, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(head, text="SIMULATION", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        self.sim_name = tk.Label(head, text="—", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.sim_name.pack(side="right")
        tk.Label(card, text="DISPLAY", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", padx=12)
        self.display_face = tk.Menubutton(
            card,
            text="—",
            bg=self.p.void,
            fg=self.p.text1,
            activebackground=self.p.raised,
            activeforeground=self.p.text1,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.p.line,
            font=DATA,
            anchor="w",
        )
        self._display_menu = tk.Menu(self.display_face, tearoff=0, bg=self.p.raised, fg=self.p.text1, font=DATA)
        self.display_face.configure(menu=self._display_menu)
        self.display_face.pack(fill="x", padx=12, pady=(2, 8), ipady=4)
        self.shell.preview_menu = self.display_face
        scales = tk.Frame(card, bg=self.p.surface)
        if not self.unified:
            scales.pack(fill='x')
        tk.Label(scales, text="SCALE", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", padx=12)
        for key, label, _w, _h, _ratio in SCALES:
            row = tk.Frame(scales, bg=self.p.surface)
            row.pack(fill="x", padx=12)
            tk.Radiobutton(
                row,
                text=label,
                variable=self.scale,
                value=key,
                command=self._paint,
                bg=self.p.surface,
                fg=self.p.text1,
                selectcolor=self.p.void,
                activebackground=self.p.surface,
                highlightthickness=0,
                font=DATA,
            ).pack(side="left")
        light = tk.Frame(card, bg=self.p.surface)
        light.pack(fill="x", padx=12, pady=(8, 0))
        tk.Label(light, text="BACKLIGHT", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="left")
        self.light_read = tk.Label(light, text="80%", bg=self.p.surface, fg=self.p.text1, font=DATA)
        self.light_read.pack(side="right")
        self.backlight = tk.Scale(
            card,
            from_=0,
            to=100,
            orient="horizontal",
            showvalue=0,
            bg=self.p.surface,
            fg=self.p.text2,
            troughcolor=self.p.void,
            highlightthickness=0,
            command=self._on_light,
        )
        self.backlight.set(80)
        self.backlight.pack(fill="x", padx=12)
        self.backlight.bind("<ButtonRelease-1>", self._commit_light)
        tk.Label(card, text="ORIENTATION", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", padx=12, pady=(8, 0))
        self.orient_face = tk.Menubutton(
            card,
            text=ORIENTS[0][1],
            bg=self.p.void,
            fg=self.p.text1,
            activebackground=self.p.raised,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.p.line,
            font=DATA,
            anchor="w",
        )
        orient_menu = tk.Menu(self.orient_face, tearoff=0, bg=self.p.raised, fg=self.p.text1, font=DATA)
        for value, label in ORIENTS:
            orient_menu.add_command(label=label, command=lambda chosen=value: self._apply_orientation(chosen, save=True))
        self.orient_face.configure(menu=orient_menu)
        self.orient_face.pack(fill="x", padx=12, pady=4, ipady=4)
        self._toggle(card, "PIXEL GRID", self.pixel_grid, False)
        self._toggle(card, "RGB565 BANDING", self.banding, True)
        self.live_check = self._toggle(card, "LIVE DATA", self.live, True)
        tk.Frame(card, bg=self.p.surface, height=8).pack()

    def _build_hardware(self, parent: tk.Frame) -> None:
        card = _card(parent, self.p)
        card.pack(fill="x")
        head = tk.Frame(card, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 8))
        tk.Label(head, text="HARDWARE", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        tk.Label(head, text="USB", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="right")
        self.shell._button(card, "TEST PATTERN", self._pattern).pack(fill="x", padx=12, pady=2)
        self.push = self.shell._button(card, "↑  PUSH TO DISPLAY", self._push)
        if not self.unified:
            self.push.pack(fill="x", padx=12, pady=2)
            self.shell._button(card, "STOP UPDATES", lambda: self.shell._stop_live()).pack(fill="x", padx=12, pady=2)
        tk.Label(
            card,
            text="Push starts updates every second using the current design and fresh readings. Push again to apply layout edits. STOP UPDATES stops all panels. Grid and banding are simulation overlays.",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
            wraplength=210,
            justify="left",
        ).pack(anchor="w", padx=12, pady=8)

    def _build_telemetry(self, parent: tk.Frame) -> None:
        card = _card(parent, self.p)
        card.pack(fill="x", pady=(0, 12))
        head = tk.Frame(card, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(head, text="LINK TELEMETRY", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        _chip(head, self.p, "EXAMPLE", self.p.amber).pack(side="right")
        figures = tk.Frame(card, bg=self.p.surface)
        figures.pack(fill="x", padx=12, pady=4)
        for caption, value in (("FRAMERATE", "10.2 FPS"), ("FRAME SIZE", "300 KB"), ("THROUGHPUT", "3.05 MB/S")):
            cell = tk.Frame(figures, bg=self.p.surface)
            cell.pack(side="left", expand=True, anchor="w")
            tk.Label(cell, text=caption, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
            tk.Label(cell, text=value, bg=self.p.surface, fg=self.p.text1, font=("Orbitron", 14)).pack(anchor="w")
        tk.Label(card, text="FRAME TIME", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", padx=12)
        spark = tk.Canvas(card, width=210, height=36, bg=self.p.surface, highlightthickness=0)
        spark.pack(padx=12)
        points = (4, 24, 24, 22, 44, 26, 64, 18, 84, 20, 104, 14, 124, 16, 144, 12, 164, 15, 184, 10, 206, 12)
        spark.create_line(*points, fill=self.p.cyan, width=2, smooth=True)
        tk.Label(card, text="98 MS", bg=self.p.surface, fg=self.p.text2, font=DATA).pack(anchor="e", padx=12)
        band = tk.Frame(card, bg=self.p.surface)
        band.pack(fill="x", padx=12, pady=(4, 12))
        tk.Label(band, text="USB 2.0 BANDWIDTH", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="left")
        tk.Label(band, text="9%", bg=self.p.surface, fg=self.p.text2, font=DATA).pack(side="right")

    def _build_plan(self, parent: tk.Frame) -> None:
        card = _card(parent, self.p)
        card.pack(fill="both", expand=True)
        head = tk.Frame(card, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(head, text="REFRESH PLAN", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        for label, rate in PLAN:
            row = tk.Frame(card, bg=self.p.surface)
            row.pack(fill="x", padx=12, pady=3)
            tk.Label(row, text=label, bg=self.p.surface, fg=self.p.text2, font=DATA).pack(side="left")
            tk.Label(row, text=rate, bg=self.p.surface, fg=self.p.text1, font=DATA).pack(side="right")
        self.edit = self.shell._button(card, "EDIT IN DESIGNER", lambda: self.shell.show("designer"))
        if not self.unified:
            self.edit.pack(anchor="w", padx=12, pady=12)

    def _toggle(self, parent: tk.Frame, text: str, variable: tk.BooleanVar, on: bool) -> tk.Checkbutton:
        variable.set(on)
        row = tk.Frame(parent, bg=self.p.surface)
        row.pack(fill="x", padx=12, pady=2)
        box = tk.Checkbutton(
            row,
            variable=variable,
            command=self._paint,
            bg=self.p.surface,
            activebackground=self.p.surface,
            selectcolor=self.p.void,
            highlightthickness=0,
        )
        box.pack(side="left")
        tk.Label(row, text=text, bg=self.p.surface, fg=self.p.text2, font=DATA).pack(side="left")
        mark = tk.Label(row, text="ON" if on else "OFF", bg=self.p.surface, fg=self.p.text3, font=DATA)
        mark.pack(side="right")

        def refresh(*_args, label=mark, source=variable) -> None:
            label.configure(text="ON" if source.get() else "OFF")

        variable.trace_add("write", refresh)
        return box

    def _pick(self, name: str) -> None:
        self.shell.preview_name.set(name)

    def _on_name(self, *_args) -> None:
        if self._filling:
            return
        item = self._displays.get(self.shell.preview_name.get())
        self.display_face.configure(text=_pretty(item) if item else (self.shell.preview_name.get() or "—"))
        self.sim_name.configure(text=self.shell.preview_name.get() or "—")
        if item:
            self._filling = True
            self.backlight.set(int(item.get("backlight", 100)))
            self._apply_orientation(f"{int(item.get('orientation', 0))}°", save=False)
            self._filling = False
        self._paint()

    def _on_light(self, value: str) -> None:
        self.light_read.configure(text=f"{int(float(value))}%")
        if not self._filling:
            self._paint()

    def _commit_light(self, _event) -> None:
        name = self.shell.preview_name.get()
        if name and hasattr(self.shell, "_save_backlight"):
            self.shell._save_backlight(name, self.backlight)

    def _apply_orientation(self, value: str, save: bool) -> None:
        self.orientation.set(value)
        label = dict(ORIENTS).get(value, value)
        self.orient_face.configure(text=label)
        name = self.shell.preview_name.get()
        if save and name and not self._filling and hasattr(self.shell, "_save_orientation"):
            self.shell._save_orientation(name, value)
        if not self._filling:
            self._paint()

    def _pattern(self) -> None:
        name = self.shell.preview_name.get()
        if name and hasattr(self.shell, "_identify"):
            self.shell._identify(name)

    def _push(self) -> None:
        if hasattr(self.shell, "_push_preview"):
            self.shell._push_preview()

    def _size(self) -> tuple[int, int, str, str]:
        if self.unified:
            zoom = self.shell.designer_page.zoom
            return round(480 * zoom / 100), round(320 * zoom / 100), f'{zoom}%', f'1 PANEL PIXEL = {zoom / 100:.2f} SCREEN PX'
        for key, label, width, height, ratio in SCALES:
            if key == self.scale.get():
                return width, height, label, ratio
        return SCALES[1][2], SCALES[1][3], SCALES[1][1], SCALES[1][4]

    def _paint(self) -> None:
        width, height, label, ratio = self._size()
        self.canvas.configure(width=width, height=height, scrollregion=(0, 0, width, height))
        self.badge.configure(text=label)
        level = int(float(self.backlight.get()))
        orientation = int(self.orientation.get().rstrip('°'))
        self._render_spec = (width, height, level, orientation, self.live.get(), self.pixel_grid.get(), self.banding.get())
        spec = self._render_spec
        if self.live.get():
            designer = getattr(self.shell, "designer_page", None)
            widgets = default_widgets() if designer is None else designer.widgets
            renderer = getattr(self.shell, 'frame_renderer', None)
            if renderer is not None:
                renderer.request('preview', widgets, width=480, height=320, backlight=level,
                                 orientation=orientation, mode='physical', callback=lambda image: self._apply_raster(image, spec))
            else:
                self._apply_raster(frame_image(dashboard_frame(widgets, backlight=level, orientation=orientation)), spec)
        else:
            self.canvas.delete("art")
            self._raster_item = None
            self.canvas.create_rectangle(0, 0, width, height, fill=self._flat(level), outline="", tags="art")
        self.ratio.configure(text=f"{ratio}  ·  SIMULATED · COLOURS LIMITED TO 65 536")

    def _apply_raster(self, image, spec):
        if not self.canvas.winfo_exists() or spec != self._render_spec:
            return
        width, height = spec[:2]
        photo = ImageTk.PhotoImage(image.resize((width, height), Image.Resampling.NEAREST), master=self.canvas)
        item = getattr(self, '_raster_item', None)
        if item is None:
            self._raster_item = self.canvas.create_image(0, 0, image=photo, anchor='nw', tags='art')
        else:
            self.canvas.itemconfigure(item, image=photo)
        self._photo = photo
        self.canvas.tag_lower(self._raster_item)
        self.canvas.delete('simulation-overlay')
        if spec[5]:
            for x in range(0, width, max(1, round(width / 60))):
                self.canvas.create_line(x, 0, x, height, fill='#1c2026', tags=('art', 'simulation-overlay'))
            for y in range(0, height, max(1, round(height / 40))):
                self.canvas.create_line(0, y, width, y, fill='#1c2026', tags=('art', 'simulation-overlay'))
        if spec[6]:
            for y in range(0, height, max(2, height // 40)):
                self.canvas.create_line(0, y, width, y, fill='#000000', stipple='gray50', tags=('art', 'simulation-overlay'))

    def _flat(self, level: int) -> str:
        item = self._displays.get(self.shell.preview_name.get())
        color = None if item is None else item.get("color")
        if not color:
            return self.p.raised
        factor = max(0, min(100, level)) / 100
        channels = [int(int(color[index : index + 2], 16) * factor) for index in (0, 2, 4)]
        return "#" + "".join(f"{channel:02x}" for channel in channels)


def _pretty(item: dict | None) -> str:
    if not item:
        return "—"
    site = item.get("site") or item.get("alias") or ""
    if site:
        return f"{item['name']}  ·  {site}".upper()
    return str(item["name"]).upper()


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
