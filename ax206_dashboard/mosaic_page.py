"""Mosaic page. One merged canvas, sliced onto the saved panels.

The picture is example layout. Saving still uses the selected displays.
"""

from __future__ import annotations

import tkinter as tk

from ax206_dashboard.dashboard_art import paint_mosaic
from ax206_dashboard.mosaic import DEFAULT_BEZEL, LAYOUTS, MAX_BEZEL, MosaicArrangement
from ax206_dashboard.present import PHYSICAL_HEIGHT, PHYSICAL_WIDTH
from ax206_dashboard.theme import register_brand_fonts

DATA = ("Share Tech Mono", 9)
NAV = ("Rajdhani", 11, "bold")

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
        self._auto_assign = True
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
            text="EACH TILE MAPS TO A 480 × 320 SLICE",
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
        self.saved_menu.delete(0, "end")
        for record in data.get("mosaics", []):
            name = record.get("name")
            if not isinstance(name, str) or not name:
                continue
            try:
                arrangement = MosaicArrangement.from_record(record)
            except ValueError:
                continue
            self.saved_menu.add_command(label=name, command=lambda n=name, a=arrangement: self._open(n, a))
        self.open_saved.configure(state="disabled" if self.saved_menu.index("end") is None else "normal")
        self._ensure_slots()
        if self._auto_assign:
            self._assign_defaults()
        self._relayout()

    def _assign_defaults(self) -> None:
        self._filling = True
        names = [item["name"] for item in self._displays]
        slots = self.slots[:self._count()]
        taken = set()
        for var in slots:
            name = var.get()
            if name in names and name not in taken:
                taken.add(name)
            else:
                var.set("")
        free = iter(name for name in names if name not in taken)
        for var in slots:
            if not var.get():
                var.set(next(free, ""))
        self._filling = False

    def _open(self, name: str, arrangement: MosaicArrangement) -> None:
        self._auto_assign = False
        self.layout.set(arrangement.layout)
        self.custom = False
        self.compensate.set(arrangement.compensate)
        self._ensure_slots()
        self._filling = True
        for index, var in enumerate(self.slots):
            var.set(arrangement.slots[index] if index < len(arrangement.slots) else "")
        self._filling = False
        self.gap_scale.set(arrangement.bezel_gap)
        self._set_name(name)
        self._relayout()

    def _build_arrangement(self, parent: tk.Frame) -> None:
        card = _card(parent, self.p)
        card.pack(fill="x", pady=(0, 12))
        head = tk.Frame(card, bg=self.p.surface)
        head.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(head, text="ARRANGEMENT", bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
        tk.Label(head, text="GRID", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="right")
        self.radios = {}
        for key, (cols, rows, detail) in LAYOUTS.items():
            row = tk.Frame(card, bg=self.p.surface)
            row.pack(fill="x", padx=12, pady=2)
            button = tk.Radiobutton(
                row,
                text=f"{cols} × {rows}   {detail}",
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
            tk.Label(row, text=f"{cols * PHYSICAL_WIDTH} × {rows * PHYSICAL_HEIGHT}", bg=self.p.surface, fg=self.p.text3, font=DATA).pack(side="right")
            self.radios[key] = button
        tools = tk.Frame(card, bg=self.p.surface)
        tools.pack(fill="x", padx=12, pady=8)
        self.open_saved = tk.Menubutton(tools, text="OPEN SAVED MOSAIC", bg=self.p.raised, fg=self.p.text1, font=DATA, state="disabled")
        self.saved_menu = tk.Menu(self.open_saved, tearoff=False)
        self.open_saved.configure(menu=self.saved_menu)
        self.open_saved.pack(fill="x", pady=2)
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
            to=MAX_BEZEL,
            orient="horizontal",
            showvalue=0,
            bg=self.p.surface,
            fg=self.p.text2,
            troughcolor=self.p.void,
            highlightthickness=0,
            command=self._on_gap,
        )
        self.gap_scale.set(DEFAULT_BEZEL)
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
        self._ensure_slots()
        if self._auto_assign:
            self._assign_defaults()
        self._relayout()

    def _on_gap(self, value: str) -> None:
        self.gap_read.configure(text=f"{int(float(value))}PX")
        self.bezel_state.configure(text="ON" if self.compensate.get() else "OFF")
        if not hasattr(self, "canvas"):
            return
        self._paint()
        self._update_labels()

    def _templates(self) -> None:
        self.layout.set("2x1")
        self.compensate.set(True)
        self.gap_scale.set(DEFAULT_BEZEL)
        self._on_layout()

    def _mark_custom(self) -> None:
        self.custom = True
        self._update_labels()

    def _cancel(self) -> None:
        self._auto_assign = True
        self._filling = True
        for var in self.slots:
            var.set("")
        self._filling = False
        self._set_name("DESK-WALL")
        self._templates()

    def _set_name(self, name: str) -> None:
        entry = self.shell.mosaic_name
        entry.delete(0, "end")
        entry.insert(0, name)
        self.canvas_name.configure(text=name)

    def _save(self) -> None:
        name = self.shell.mosaic_name.get()
        error = self.shell.studio.save_mosaic(name, arrangement=self._arrangement())
        self.shell._act(error, "Mosaic saved.")

    def _push(self) -> None:
        names = self._arrangement().displays
        self._pushed = dict.fromkeys(self.shell._push_mosaic(names), 100)
        self._draw_slices()

    def _relayout(self) -> None:
        self._ensure_slots()
        self._draw_assign()
        self._draw_slices()
        self._paint()
        self._update_labels()

    def _update_labels(self) -> None:
        arrangement = self._arrangement()
        width, height = arrangement.size
        cols, rows = arrangement.grid
        self.merged.configure(text=f"{width} × {height} PX · {cols} × {rows} TILES · BEZEL {arrangement.gap} PX")
        self.push.configure(text=f"↑  PUSH TEST COLOR TO {len(arrangement.displays)} DISPLAYS")
        self.assign_count.configure(text=f"{self._count():02d}")
        self.gap_read.configure(text=f"{arrangement.bezel_gap}PX")
        self.bezel_state.configure(text="ON" if arrangement.compensate else "OFF")
        if self.custom:
            self.custom_mark.pack(side="left", padx=8)
        else:
            self.custom_mark.pack_forget()
        if arrangement.gap and cols > 1:
            self.seam.pack(side="left", padx=8)
        else:
            self.seam.pack_forget()

    def _paint(self) -> None:
        arrangement = self._arrangement()
        cols, rows = arrangement.grid
        width, height = arrangement.size
        scale = min(620 / width, 280 / height)
        board_w = round(width * scale) + 16
        board_h = round(height * scale) + 16
        self.canvas.configure(width=max(board_w, 200), height=max(board_h, 120))
        paint_mosaic(
            self.canvas,
            8,
            8,
            PHYSICAL_WIDTH * scale,
            PHYSICAL_HEIGHT * scale,
            arrangement.gap * scale,
            columns=cols,
            rows=rows,
            backlight=80,
        )
        self.scale_label.configure(text=f"SCALE {round(100 * scale)}%")

    def _draw_assign(self) -> None:
        self._filling = True
        for child in self.assign_body.winfo_children():
            child.destroy()
        cols, _ = LAYOUTS[self.layout.get()][:2]
        names = [""] + [item["name"] for item in self._displays]
        for index in range(self._count()):
            row_n = index // cols + 1
            col_n = index % cols + 1
            caption = f"SLOT {row_n}-{col_n}"
            if index == 0:
                caption += "  ·  ORIGIN"
            tk.Label(self.assign_body, text=caption, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor="w", pady=(6, 0))
            chosen = self.slots[index].get()
            choices = names if chosen in names else [*names, chosen]
            menu = tk.OptionMenu(self.assign_body, self.slots[index], *choices)
            menu.configure(bg=self.p.raised, fg=self.p.text1, highlightthickness=0, font=DATA)
            menu.pack(fill="x", pady=(2, 0))
            self._refill(menu, self.slots[index], choices)
        self._filling = False

    def _draw_slices(self) -> None:
        host = self.shell.tiles
        for child in host.winfo_children():
            child.destroy()
        arrangement = self._arrangement()
        for index, name in enumerate(arrangement.slots):
            if not name:
                continue
            item = self._find(name)
            present = bool(item and item.get("present"))
            block = tk.Frame(host, bg=self.p.surface)
            block.pack(fill="x", pady=6)
            top = tk.Frame(block, bg=self.p.surface)
            top.pack(fill="x")
            tk.Label(top, text=name, bg=self.p.surface, fg=self.p.text1, font=NAV).pack(side="left")
            state = "READY" if present else "OFFLINE"
            tk.Label(top, text=state, bg=self.p.surface, fg=self.p.cyan if present else self.p.amber, font=DATA).pack(side="right")
            x0, y0, x1, y1 = arrangement.tile_box(index)
            tk.Label(
                block,
                text=f"X {x0}-{x1 - 1} · Y {y0}-{y1 - 1}",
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
            var.trace_add("write", lambda *_args, slot=var: self._on_slot(slot))
            self.slots.append(var)

    def _on_slot(self, slot: tk.StringVar) -> None:
        if self._filling:
            return
        self._auto_assign = False
        name = slot.get()
        self._filling = True
        if name:
            for other in self.slots:
                if other is not slot and other.get() == name:
                    other.set("")
        self._filling = False
        self._draw_slices()
        self._update_labels()

    def _count(self) -> int:
        cols, rows, _ = LAYOUTS[self.layout.get()]
        return cols * rows

    def _arrangement(self) -> MosaicArrangement:
        return MosaicArrangement(
            self.layout.get(), tuple(var.get() for var in self.slots[:self._count()]),
            self.compensate.get(), int(self.gap_scale.get()),
        )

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
