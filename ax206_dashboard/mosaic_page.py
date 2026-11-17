"""Mosaic page. One merged canvas, sliced onto the saved panels.

The picture is example layout. Saving still uses the selected displays.
"""

from __future__ import annotations

import tkinter as tk

from ax206_dashboard.dashboard_art import paint_mosaic
from ax206_dashboard.theme import register_brand_fonts

DATA = ("Share Tech Mono", 9)
NAV = ("Rajdhani", 11, "bold")

# key, title, detail, columns, rows, pixel width, pixel height
LAYOUTS = (
    ("2x1", "2 × 1", "SIDE BY SIDE", 2, 1, 960, 320),
    ("1x2", "1 × 2", "STACKED", 1, 2, 480, 640),
    ("2x2", "2 × 2", "QUAD", 2, 2, 960, 640),
    ("3x1", "3 × 1", "STRIP", 3, 1, 1440, 320),
)


class MosaicPage:
    def __init__(self, parent: tk.Frame, shell) -> None:
        register_brand_fonts()
        self.shell = shell
        self.p = shell.p
        self.layout = tk.StringVar(value="2x1")
        self.compensate = tk.BooleanVar(value=True)
        self.sync_refresh = tk.BooleanVar(value=True)
        self.custom = False
        self.slots: list[tk.StringVar] = []
        self._displays: list[dict] = []
        self._pushed: dict[str, int] = {}
        self._filling = False
        self._ensure_slots()

        page = parent
        bar = _card(page, self.p)
        bar.pack(fill="x", padx=24, pady=(16, 8))
        inner = tk.Frame(bar, bg=self.p.surface)
        inner.pack(fill="x", padx=12, pady=12)
        name_box = tk.Frame(inner, bg=self.p.surface)
        name_box.pack(side="left")
        tk.Label(name_box, text="MOSAIC NAME", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
        self.shell.mosaic_name = tk.Entry(
            name_box,
            width=18,
            bg=self.p.void,
            fg=self.p.text1,
            insertbackground=self.p.text1,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.p.line,
            font=DATA,
        )
        self.shell.mosaic_name.insert(0, "DESK-WALL")
        self.shell.mosaic_name.pack(anchor="w", ipady=4, pady=(4, 0))
        meta = tk.Frame(inner, bg=self.p.surface)
        meta.pack(side="left", padx=24)
        tk.Label(meta, text="MERGED CANVAS", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w")
        self.merged = tk.Label(meta, text="", bg=self.p.surface, fg=self.p.text1, font=DATA)
        self.merged.pack(anchor="w", pady=(6, 0))
        actions = tk.Frame(inner, bg=self.p.surface)
        actions.pack(side="right")
        shell._button(actions, "←  CANCEL", self._cancel).pack(side="left", padx=4)
        shell._button(actions, "↓  SAVE MOSAIC", self._save).pack(side="left", padx=4)
        self.push = shell._button(actions, "↑  PUSH TO 0 DISPLAYS", self._push)
        self.push.pack(side="left", padx=4)

        body = tk.Frame(page, bg=self.p.bg)
        body.pack(fill="both", expand=True, padx=24, pady=(0, 16))
        left = tk.Frame(body, bg=self.p.bg, width=250)
        left.pack(side="left", fill="y", padx=(0, 12))
        left.pack_propagate(False)
        self._build_arrangement(left)
        self._build_assignment(left)

        centre = _card(body, self.p)
        centre.pack(side="left", fill="both", expand=True, padx=(0, 12))
        chead = tk.Frame(centre, bg=self.p.surface)
        chead.pack(fill="x", padx=12, pady=(12, 0))
        tk.Label(chead, text="MOSAIC CANVAS", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        self.canvas_name = tk.Label(chead, text="DESK-WALL", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.canvas_name.pack(side="right")
        chips = tk.Frame(centre, bg=self.p.surface)
        chips.pack(fill="x", padx=12, pady=8)
        _chip(chips, self.p, "EXAMPLE DATA", self.p.amber).pack(side="left")
        self.seam = _chip(chips, self.p, "1 WIDGET SPANS A SEAM", self.p.amber)
        self.seam.pack(side="left", padx=8)
        self.custom_mark = _chip(chips, self.p, "CUSTOM", self.p.text2)
        self.scale_label = tk.Label(chips, text="SCALE 65%", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.scale_label.pack(side="right")
        self.canvas = tk.Canvas(centre, bg=self.p.void, highlightthickness=0, width=640, height=300)
        self.canvas.pack(padx=12, pady=4)
        tk.Label(
            centre,
            text="EACH TILE RECEIVES ITS OWN 480 × 320 SLICE · FRAMES SENT IN SYNC · TARGET 10 FPS",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
        ).pack(anchor="w", padx=12, pady=(4, 12))

        right = _card(body, self.p)
        right.pack(side="left", fill="y")
        rhead = tk.Frame(right, bg=self.p.surface)
        rhead.pack(fill="x", padx=12, pady=(12, 0))
        tk.Label(rhead, text="SLICES", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        tk.Label(rhead, text="SYNC", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="right")
        self.shell.tiles = tk.Frame(right, bg=self.p.surface)
        self.shell.tiles.pack(fill="both", expand=True, padx=12, pady=8)
        sync_row = tk.Frame(right, bg=self.p.surface)
        sync_row.pack(fill="x", padx=12)
        tk.Checkbutton(
            sync_row,
            variable=self.sync_refresh,
            bg=self.p.surface,
            activebackground=self.p.surface,
            selectcolor=self.p.void,
            highlightthickness=0,
        ).pack(side="left")
        tk.Label(sync_row, text="SYNC REFRESH", bg=self.p.surface, fg=self.p.text2, font=DATA).pack(side="left")
        self.sync_state = tk.Label(sync_row, text="ON", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.sync_state.pack(side="right")
        self.sync_refresh.trace_add("write", lambda *_: self.sync_state.configure(text="ON" if self.sync_refresh.get() else "OFF"))
        shell._button(right, "PREVIEW ON HARDWARE", lambda: shell.show("preview")).pack(padx=12, pady=12)

        self.shell.mosaic_name.bind("<KeyRelease>", lambda _event: self.canvas_name.configure(text=self.shell.mosaic_name.get() or "—"))
        self._relayout()

    def fill(self, data: dict) -> None:
        self._displays = list(data.get("displays") or [])
        names = [item["name"] for item in self._displays]
        self._filling = True
        need = self._count()
        self._ensure_slots()
        for var in self.slots[:need]:
            if var.get() not in names:
                var.set("")
        taken = {var.get() for var in self.slots[:need] if var.get()}
        free = [name for name in names if name not in taken]
        for var in self.slots[:need]:
            if not var.get() and free:
                var.set(free.pop(0))
        self._filling = False
        self._relayout()

    def _build_arrangement(self, parent: tk.Frame) -> None:
        card = _card(parent, self.p)
        card.pack(fill="x", pady=(0, 12))
        head = tk.Frame(card, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(head, text="ARRANGEMENT", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        tk.Label(head, text="GRID", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="right")
        self.radios = {}
        for key, title, detail, _cols, _rows, width, height in LAYOUTS:
            row = tk.Frame(card, bg=self.p.surface)
            row.pack(fill="x", padx=12, pady=2)
            button = tk.Radiobutton(
                row,
                text=f"{title}   {detail}",
                variable=self.layout,
                value=key,
                command=self._on_layout,
                bg=self.p.surface,
                fg=self.p.text1,
                selectcolor=self.p.void,
                activebackground=self.p.surface,
                activeforeground=self.p.text1,
                highlightthickness=0,
                font=DATA,
                anchor="w",
            )
            button.pack(side="left")
            tk.Label(row, text=f"{width} × {height}", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="right")
            self.radios[key] = button
        tools = tk.Frame(card, bg=self.p.surface)
        tools.pack(fill="x", padx=12, pady=8)
        self.shell._button(tools, "ALL TEMPLATES", self._templates, small=True).pack(fill="x", pady=2)
        self.shell._button(tools, "CUSTOM LAYOUT", self._mark_custom, small=True).pack(fill="x", pady=2)
        bezel = tk.Frame(card, bg=self.p.surface)
        bezel.pack(fill="x", padx=12, pady=(4, 0))
        tk.Checkbutton(
            bezel,
            variable=self.compensate,
            command=self._relayout,
            bg=self.p.surface,
            activebackground=self.p.surface,
            selectcolor=self.p.void,
            highlightthickness=0,
        ).pack(side="left")
        tk.Label(bezel, text="BEZEL COMPENSATION", bg=self.p.surface, fg=self.p.text2, font=DATA).pack(side="left")
        self.bezel_state = tk.Label(bezel, text="ON", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.bezel_state.pack(side="right")
        gap_row = tk.Frame(card, bg=self.p.surface)
        gap_row.pack(fill="x", padx=12, pady=4)
        tk.Label(gap_row, text="BEZEL GAP", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="left")
        self.gap_read = tk.Label(gap_row, text="24PX", bg=self.p.surface, fg=self.p.text1, font=DATA)
        self.gap_read.pack(side="right")
        self.gap_scale = tk.Scale(
            card,
            from_=0,
            to=48,
            orient="horizontal",
            showvalue=0,
            bg=self.p.surface,
            fg=self.p.text2,
            troughcolor=self.p.void,
            highlightthickness=0,
            command=self._on_gap,
        )
        self.gap_scale.set(24)
        self.gap_scale.pack(fill="x", padx=12)
        tk.Label(
            card,
            text="With compensation on, content under the frames between panels is hidden, so lines stay straight across the seam.",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
            wraplength=210,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(4, 12))

    def _build_assignment(self, parent: tk.Frame) -> None:
        card = _card(parent, self.p)
        card.pack(fill="x")
        head = tk.Frame(card, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(head, text="TILE ASSIGNMENT", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        self.assign_count = tk.Label(head, text="02", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.assign_count.pack(side="right")
        self.assign_body = tk.Frame(card, bg=self.p.surface)
        self.assign_body.pack(fill="x", padx=12, pady=(0, 12))

    def _on_layout(self) -> None:
        self.custom = False
        self._relayout()

    def _on_gap(self, value: str) -> None:
        self.gap_read.configure(text=f"{int(float(value))}PX")
        self.bezel_state.configure(text="ON" if self.compensate.get() else "OFF")
        if not hasattr(self, "canvas"):
            return
        self._paint()
        self._update_labels()

    def _templates(self) -> None:
        self.custom = False
        self.layout.set("2x1")
        self.compensate.set(True)
        self.bezel_state.configure(text="ON")
        self.gap_scale.set(24)
        self._relayout()

    def _mark_custom(self) -> None:
        self.custom = True
        self._update_labels()

    def _cancel(self) -> None:
        entry = self.shell.mosaic_name
        entry.delete(0, "end")
        entry.insert(0, "DESK-WALL")
        self.canvas_name.configure(text="DESK-WALL")
        self._templates()

    def _save(self) -> None:
        name = self.shell.mosaic_name.get()
        spec = self._spec()
        layout = f"{spec[1]}"
        canvas = f"{spec[5]} × {spec[6]} PX"
        studio = getattr(self.shell, "studio", None)
        if studio is None:
            self.shell.saved = (name, layout, canvas)
            return
        chosen = set(self._assigned())
        for item in studio.snapshot()["displays"]:
            studio.select(item["name"], item["name"] in chosen)
        self.shell._act(studio.save_mosaic(name, layout=layout, canvas=canvas))

    def _push(self) -> None:
        if hasattr(self.shell, "_push_mosaic"):
            self.shell._push_mosaic()
        for name in self._assigned():
            item = self._find(name)
            if item and item.get("present"):
                self._pushed[name] = 100
        self._draw_slices()

    def _relayout(self) -> None:
        self._ensure_slots()
        self._draw_assign()
        self._draw_slices()
        self._paint()
        self._update_labels()

    def _update_labels(self) -> None:
        spec = self._spec()
        gap = int(self.gap_scale.get()) if self.compensate.get() else 0
        self.merged.configure(text=f"{spec[5]} × {spec[6]} PX · {spec[1]} TILES · BEZEL {gap} PX")
        self.push.configure(text=f"↑  PUSH TO {len(self._assigned())} DISPLAYS")
        self.assign_count.configure(text=f"{self._count():02d}")
        if self.custom:
            self.custom_mark.pack(side="left", padx=8)
        else:
            self.custom_mark.pack_forget()
        if self.compensate.get() and spec[3] > 1:
            self.seam.pack(side="left", padx=8)
        else:
            self.seam.pack_forget()

    def _paint(self) -> None:
        spec = self._spec()
        cols, rows = spec[3], spec[4]
        gap = int(float(self.gap_scale.get())) if self.compensate.get() else 0
        avail_w, avail_h = 620, 280
        tile_w = (avail_w - gap * max(cols - 1, 0)) / cols
        tile_h = tile_w * 320 / 480
        used_h = rows * tile_h + gap * max(rows - 1, 0)
        if used_h > avail_h:
            tile_h = (avail_h - gap * max(rows - 1, 0)) / rows
            tile_w = tile_h * 480 / 320
        tile_w, tile_h = int(tile_w), int(tile_h)
        board_w = cols * tile_w + gap * max(cols - 1, 0) + 16
        board_h = rows * tile_h + gap * max(rows - 1, 0) + 16
        self.canvas.configure(width=max(board_w, 200), height=max(board_h, 120))
        paint_mosaic(
            self.canvas,
            8,
            8,
            tile_w,
            tile_h,
            gap,
            columns=cols,
            rows=rows,
            backlight=80,
        )
        self.scale_label.configure(text=f"SCALE {round(100 * tile_w / 480)}%")

    def _draw_assign(self) -> None:
        self._filling = True
        for child in self.assign_body.winfo_children():
            child.destroy()
        spec = self._spec()
        cols = spec[3]
        names = [""] + [item["name"] for item in self._displays]
        for index in range(self._count()):
            row_n = index // cols + 1
            col_n = index % cols + 1
            caption = f"SLOT {row_n}-{col_n}"
            if index == 0:
                caption += "  ·  ORIGIN"
            tk.Label(self.assign_body, text=caption, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", pady=(6, 0))
            chosen = self.slots[index].get()
            menu = tk.OptionMenu(self.assign_body, self.slots[index], *names)
            menu.configure(bg=self.p.raised, fg=self.p.text1, highlightthickness=0, font=DATA)
            menu.pack(fill="x", pady=(2, 0))
            if chosen in names:
                self.slots[index].set(chosen)
            self._refill(menu, self.slots[index], names)
        self._filling = False

    def _draw_slices(self) -> None:
        host = self.shell.tiles
        for child in host.winfo_children():
            child.destroy()
        spec = self._spec()
        cols = spec[3]
        for index in range(self._count()):
            name = self.slots[index].get()
            if not name:
                continue
            item = self._find(name)
            present = bool(item and item.get("present"))
            row_n = index // cols
            col_n = index % cols
            block = tk.Frame(host, bg=self.p.surface)
            block.pack(fill="x", pady=6)
            top = tk.Frame(block, bg=self.p.surface)
            top.pack(fill="x")
            tk.Label(top, text=name, bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
            state = "READY" if present else "OFFLINE"
            tk.Label(top, text=state, bg=self.p.surface, fg=self.p.cyan if present else self.p.amber, font=DATA).pack(side="right")
            x0, x1 = col_n * 480, col_n * 480 + 479
            y0, y1 = row_n * 320, row_n * 320 + 319
            tk.Label(
                block,
                text=f"X {x0}-{x1} · Y {y0}-{y1}",
                bg=self.p.surface,
                fg=self.p.text3,
                font=DATA,
            ).pack(anchor="w")
            level = self._pushed.get(name, 0)
            tk.Label(block, text="LAST PUSH", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", pady=(4, 0))
            bar = tk.Canvas(block, width=180, height=8, bg=self.p.surface, highlightthickness=0)
            bar.pack(anchor="w", pady=2)
            bar.create_rectangle(0, 2, 180, 6, fill=self.p.void, outline="")
            bar.create_rectangle(0, 2, 180 * level / 100, 6, fill=self.p.text1, outline="")
            tk.Label(block, text=f"{level}%", bg=self.p.surface, fg=self.p.text2, font=DATA).pack(anchor="e")

    def _ensure_slots(self) -> None:
        while len(self.slots) < self._count():
            var = tk.StringVar()
            var.trace_add("write", self._on_slot)
            self.slots.append(var)

    def _on_slot(self, *_args) -> None:
        if self._filling:
            return
        self._draw_slices()
        self._update_labels()

    def _count(self) -> int:
        spec = self._spec()
        return spec[3] * spec[4]

    def _spec(self) -> tuple:
        key = self.layout.get()
        for item in LAYOUTS:
            if item[0] == key:
                return item
        return LAYOUTS[0]

    def _assigned(self) -> list[str]:
        names = []
        for var in self.slots[: self._count()]:
            name = var.get()
            if name and name not in names:
                names.append(name)
        return names

    def _find(self, name: str) -> dict | None:
        for item in self._displays:
            if item["name"] == name:
                return item
        return None

    def _refill(self, menu: tk.OptionMenu, variable: tk.StringVar, names: list[str]) -> None:
        current = variable.get()
        widget_menu = menu["menu"]
        widget_menu.delete(0, "end")
        for name in names:
            widget_menu.add_command(label=name or "(none)", command=lambda value=name, var=variable: var.set(value))
        if current not in names:
            variable.set(names[0] if names else "")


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
