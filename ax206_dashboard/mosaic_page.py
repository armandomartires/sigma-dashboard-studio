"""Arrange, preview and send one shared dashboard across saved AX206 panels."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

from PIL import Image, ImageDraw, ImageTk

from ax206_dashboard.compound import layout_copy
from ax206_dashboard.mosaic import DEFAULT_BEZEL, LAYOUTS, LAYOUT_GRIDS, MAX_BEZEL, MosaicArrangement
from ax206_dashboard.present import PHYSICAL_HEIGHT, PHYSICAL_WIDTH
from ax206_dashboard.settings_ui import CountSlider
from ax206_dashboard.theme import register_brand_fonts

DATA = ("Share Tech Mono", 9)
NAV = ("Rajdhani", 11, "bold")
DEFAULT_NAME = "DESK-WALL"

class MosaicPage:
    def __init__(self, parent: tk.Frame, shell) -> None:
        register_brand_fonts()
        self.shell = shell
        self.p = shell.p
        self.layout = tk.StringVar(value="2x1")
        self.compensate = tk.BooleanVar(value=True)
        self.slots: list[tk.StringVar] = []
        self._displays: list[dict] = []
        self._saved_arrangements = {}
        self._saved = None
        self._revision = 0
        self._live_arrangement = None
        self._live_name = None
        self._pushed_layout = None
        self._live_update = None
        self._visible = False
        self._preview_size = None
        self._preview_epoch = 0
        self._preview = None
        self._photo = None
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
        self.shell.mosaic_name.insert(0, DEFAULT_NAME)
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
        self.stop = shell._button(actions, "STOP UPDATES", shell._stop_live)
        self.stop.pack(side="left", padx=4)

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
        self.canvas_name = tk.Label(chead, text=DEFAULT_NAME, bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.canvas_name.pack(side="right")
        chips = tk.Frame(centre, bg=self.p.surface)
        chips.pack(fill="x", padx=12, pady=8)
        tk.Label(chips, text="CURRENT DESIGNER CANVAS", bg=self.p.surface, fg=self.p.text2, font=DATA).pack(side="left")
        self.scale_label = tk.Label(chips, bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.scale_label.pack(side="right")
        self.push_status = tk.Label(centre, bg=self.p.surface, font=DATA, anchor="w")
        self.push_status.pack(fill="x", padx=12)
        self.canvas = tk.Canvas(centre, bg=self.p.void, highlightthickness=0, width=400, height=250)
        self.canvas.pack(fill="both", expand=True, padx=12, pady=4)
        self.canvas.bind("<Configure>", lambda _event: self._draw_preview())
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
        self.slices_title = tk.Label(rhead, text="SLICES", bg=self.p.surface, fg=self.p.text1, font=NAV)
        self.slices_title.pack(side="left")
        self.live_status = tk.Label(rhead, text="STOPPED", bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.live_status.pack(side="right", padx=(12, 0))
        self.shell.tiles = tk.Frame(right, bg=self.p.surface)
        self.shell.tiles.pack(fill="both", expand=True, padx=12, pady=8)

        self.shell.mosaic_name.bind("<KeyRelease>", lambda _event: self.canvas_name.configure(text=self.shell.mosaic_name.get() or "—"))
        self._relayout()

    def fill(self, data: dict) -> None:
        self._displays = list(data.get("displays") or [])
        self._saved_arrangements.clear()
        self.saved_menu.delete(0, "end")
        for record in data.get("mosaics", []):
            name = record.get("name")
            if not isinstance(name, str) or not name or name in self._saved_arrangements:
                continue
            try:
                arrangement = MosaicArrangement.from_record(record)
            except ValueError:
                continue
            self._saved_arrangements[name] = arrangement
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
        self._saved = name, arrangement
        self._show_arrangement(name, arrangement)

    def _show_arrangement(self, name: str, arrangement: MosaicArrangement, *, auto_assign=False) -> None:
        self._auto_assign = auto_assign
        self.layout.set(arrangement.layout)
        self.compensate.set(arrangement.compensate)
        self._ensure_slots()
        self._filling = True
        for index, var in enumerate(self.slots):
            var.set(arrangement.slots[index] if index < len(arrangement.slots) else "")
        self._filling = False
        if auto_assign:
            self._assign_defaults()
        self.gap_scale.set(arrangement.bezel_gap)
        self._set_name(name)
        self._relayout()

    def _build_arrangement(self, parent: tk.Frame) -> None:
        from ax206_dashboard.shell import HorizontalToggle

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
        self.templates_menu = self._layout_menu(
            tools, "ALL TEMPLATES", {key: details[2] for key, details in LAYOUTS.items()},
        )
        self.custom_menu = self._layout_menu(tools, "CUSTOM LAYOUT", dict.fromkeys(LAYOUT_GRIDS))
        bezel = tk.Frame(card, bg=self.p.surface)
        bezel.pack(fill="x", padx=12, pady=(4, 0))
        self.bezel_toggle = HorizontalToggle(bezel, self._toggle_bezel, self.p)
        self.bezel_toggle.pack(side="left", padx=(0, 8))
        self.bezel_state = tk.Label(bezel, bg=self.p.surface, font=DATA)
        self.bezel_state.pack(side="right")
        self.bezel_label = tk.Label(bezel, text="BEZEL COMPENSATION", bg=self.p.surface,
                                    font=("Share Tech Mono", 10, "bold"))
        self.bezel_label.pack(side="left")
        for widget in (bezel, self.bezel_label, self.bezel_state):
            widget.bind("<Button-1>", self.bezel_toggle._click)
        self.gap_scale = CountSlider(
            card, self.p, tk.IntVar(value=DEFAULT_BEZEL), 0, MAX_BEZEL,
            suffix="PX", label="BEZEL GAP", on_change=self._on_gap,
        )
        self.gap_scale.pack(fill="x", padx=12, pady=(10, 0))
        tk.Label(
            card,
            text="With compensation on, content under the frames between panels is hidden, so lines stay straight across the seam.",
            bg=self.p.surface,
            fg=self.p.text3,
            font=DATA,
            wraplength=210,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(4, 12))

    def _layout_menu(self, parent, title, choices):
        button = tk.Menubutton(
            parent, text=title, bg=self.p.raised, fg=self.p.text1, font=DATA,
            anchor="w", indicatoron=True, takefocus=True,
        )
        menu = tk.Menu(button, tearoff=False)
        button.configure(menu=menu)
        button.pack(fill="x", pady=2)
        for key, name in choices.items():
            columns, rows = LAYOUT_GRIDS[key]
            label = f"{columns} × {rows} · {name}" if name else f"{columns} × {rows} GRID"
            menu.add_radiobutton(label=label, value=key, variable=self.layout, command=self._on_layout)
        return menu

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
        self._ensure_slots()
        if self._auto_assign:
            self._assign_defaults()
        self._relayout()

    def _toggle_bezel(self) -> None:
        self.compensate.set(not self.compensate.get())
        self._on_gap()

    def _on_gap(self, _value: int | None = None) -> None:
        self.refresh_preview()
        self._draw_slices()
        self._update_labels()

    def _cancel(self) -> None:
        if self._saved is not None:
            self._show_arrangement(*self._saved)
        else:
            self._show_arrangement(DEFAULT_NAME, MosaicArrangement("2x1", ("", "")), auto_assign=True)

    def _set_name(self, name: str) -> None:
        entry = self.shell.mosaic_name
        entry.delete(0, "end")
        entry.insert(0, name)
        self.canvas_name.configure(text=name)

    def _save(self) -> None:
        name = self.shell.mosaic_name.get().strip()
        existing = self.shell.studio.saved_mosaic_name(name)
        if existing is not None and not messagebox.askyesno(
            "Replace saved Mosaic?",
            f'Replace “{existing}” with this arrangement and bezel calibration?',
            parent=self.shell.root,
            default=messagebox.NO,
        ):
            return
        arrangement = self._arrangement()
        error = self.shell.studio.save_mosaic(name, arrangement=arrangement, replace=existing is not None)
        if error is None:
            saved_name = existing if existing is not None else name
            self._saved = saved_name, arrangement
            self._auto_assign = False
            self._set_name(saved_name)
        self.shell._act(error, "Mosaic saved.")

    def _push(self) -> None:
        self._start_mosaic(self._arrangement())

    def _start_mosaic(self, arrangement, *, widgets=None, excluded=()) -> None:
        if not arrangement.displays:
            return
        revision = self._revision + 1
        error = self.shell._push_mosaic(arrangement, revision, widgets=widgets, excluded=excluded)
        if error:
            return
        if widgets is None:
            widgets = self.shell.designer_page.widgets
        output = getattr(self.shell, 'live_dashboards', None)
        self._show_pushed(arrangement, widgets, getattr(output, 'mosaic_revision', revision))

    def _show_pushed(self, arrangement, widgets, revision):
        self._revision = revision
        self._live_arrangement = arrangement
        self._live_name = self.shell.mosaic_name.get()
        self._pushed_layout = layout_copy(widgets, signature=True)
        self._live_update = None
        self.live_status.configure(text="STARTING")
        self._draw_slices()
        self._update_push_status()

    def _retry(self, name) -> None:
        revision = self._revision + 1
        update = self.shell._retry_mosaic(name, revision)
        if update is not None:
            self._revision = update['revision']
            self.apply_live_update(update)

    def session_state(self, active):
        if active is not None and self._live_arrangement is not None:
            return {'arrangement': self._live_arrangement.record(self._live_name), 'active': active}
        return {'arrangement': self._arrangement().record(self.shell.mosaic_name.get()), 'active': None}

    def restore_session(self, mosaic, *, revision=None):
        record = mosaic['arrangement']
        arrangement = MosaicArrangement.from_record(record)
        name = record['name']
        saved = self._saved_arrangements.get(name)
        self._saved = (name, saved) if saved is not None else None
        self._show_arrangement(name, arrangement)
        if mosaic['active'] is not None:
            if revision is None:
                self._start_mosaic(arrangement, **mosaic['active'])
            else:
                self._show_pushed(arrangement, mosaic['active']['widgets'], revision)

    def apply_live_update(self, update):
        if (self._live_arrangement is None or update['revision'] != self._revision
                or update == self._live_update):
            return
        self._live_update = update
        count = len(update['active'])
        self.live_status.configure(text=f"LIVE · {count}" if count else
                                   ("RETRYING" if update.get('pending') else "STOPPED"))
        self._draw_slices()

    def stop_updates(self):
        self._live_arrangement = self._live_update = None
        self._live_name = None
        self._pushed_layout = None
        self.live_status.configure(text="STOPPED")
        self._draw_slices()
        self._update_push_status()

    def _relayout(self) -> None:
        self._ensure_slots()
        self._draw_assign()
        self._draw_slices()
        self.refresh_preview()
        self._update_labels()

    def _update_labels(self) -> None:
        arrangement = self._arrangement()
        width, height = arrangement.size
        cols, rows = arrangement.grid
        self.merged.configure(text=f"{width} × {height} PX · {cols} × {rows} TILES · BEZEL {arrangement.gap} PX")
        count = len(arrangement.displays)
        self.push.configure(text=f"↑  PUSH TO {count} DISPLAYS",
                            state="normal" if count else "disabled")
        self.assign_count.configure(text=f"{self._count():02d}")
        self._paint_bezel_toggle()
        self._update_push_status()

    def _update_push_status(self) -> None:
        draft = self._arrangement()
        pushed = self._live_arrangement
        if pushed is None:
            label = "PUSH TO START LIVE OUTPUT" if draft.displays else "ASSIGN A DISPLAY TO PUSH"
            ink = self.p.text3
        elif (
            (draft.layout, draft.slots, draft.gap) != (pushed.layout, pushed.slots, pushed.gap)
            or layout_copy(self.shell.designer_page.widgets, signature=True) != self._pushed_layout
        ):
            label, ink = "UNAPPLIED CHANGES · PUSH TO APPLY", self.p.amber
        else:
            label, ink = "PREVIEW MATCHES LAST PUSH", self.p.text3
        self.push_status.configure(text=label, fg=ink)

    def _paint_bezel_toggle(self) -> None:
        on = self.compensate.get()
        self.bezel_toggle.palette = self.p
        self.bezel_toggle.draw(on)
        self.bezel_label.configure(fg=self.p.text1)
        self.bezel_state.configure(text="ON" if on else "OFF", fg=self.p.text3)

    def set_visible(self, visible: bool) -> None:
        if self._visible == visible:
            return
        self._visible = visible
        self._preview_epoch += 1
        self.refresh_preview()

    def refresh_preview(self) -> None:
        if not self._visible:
            return
        self._update_push_status()
        size = self._arrangement().size
        if size != self._preview_size:
            self._preview_size = size
            self._preview_epoch += 1
        epoch = self._preview_epoch
        widgets = self.shell.designer_page.widgets

        def rendered(image):
            if self._visible and epoch == self._preview_epoch:
                self._preview = image
                self._draw_preview()

        width, height = size
        renderer = getattr(self.shell, 'frame_renderer', None)
        if renderer is not None:
            renderer.request('mosaic', widgets, width=width, height=height, backlight=100, callback=rendered)
        else:
            from ax206_dashboard.render import render_dashboard, frame_image
            rendered(frame_image(render_dashboard(widgets, width, height), width, height))

    def _draw_preview(self) -> None:
        if not self._visible or self._preview is None:
            return
        arrangement = self._arrangement()
        width, height = arrangement.size
        view_w, view_h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if view_w < 16 or view_h < 16 or self._preview.size != (width, height):
            return
        cols, rows = arrangement.grid
        tile_w, tile_h = PHYSICAL_WIDTH, PHYSICAL_HEIGHT
        scale = min((view_w - 8) / (cols * tile_w), (view_h - 8) / (rows * tile_h))
        x = [round(col * tile_w * scale) for col in range(cols + 1)]
        y = [round(row * tile_h * scale) for row in range(rows + 1)]
        image = Image.new("RGB", (x[-1], y[-1]), self.p.void)
        bezel = Image.new("L", image.size) if arrangement.gap else None
        draw = ImageDraw.Draw(bezel) if bezel is not None else None
        band = max(1, round(arrangement.gap * scale))
        for index, name in enumerate(arrangement.slots):
            if not name:
                continue
            row, col = divmod(index, cols)
            left, right, top, bottom = x[col], x[col + 1], y[row], y[row + 1]
            tile = self._preview.crop(arrangement.tile_box(index)).resize(
                (right - left, bottom - top), Image.Resampling.NEAREST,
            )
            image.paste(tile, (left, top))
            if draw is not None:
                if col + 1 < cols and arrangement.slots[index + 1]:
                    start = right - band // 2
                    draw.rectangle((start, top, start + band - 1, bottom - 1), fill=128)
                if row + 1 < rows and arrangement.slots[index + cols]:
                    start = bottom - band // 2
                    draw.rectangle((left, start, right - 1, start + band - 1), fill=128)
        if bezel is not None:
            image.paste(self.p.line_strong, (0, 0, *image.size), bezel)
        photo = ImageTk.PhotoImage(image, master=self.canvas)
        self.canvas.delete("art")
        self.canvas.create_image(view_w // 2, view_h // 2, image=photo, tags="art")
        self._photo = photo
        self.scale_label.configure(text=f"SCALE {round(100 * scale)}%")

    def _draw_assign(self) -> None:
        self._filling = True
        for child in self.assign_body.winfo_children():
            child.destroy()
        cols, _ = LAYOUT_GRIDS[self.layout.get()]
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
        pushed = self._live_arrangement
        arrangement = pushed or self._arrangement()
        self.slices_title.configure(text="PUSHED SLICES" if pushed is not None else "SLICES")
        update = self._live_update
        results = update['results'] if update else {}
        active = update['active'] if update else ()
        pending = update.get('pending', ()) if update else ()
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
            error = results.get(name)
            if name in pending:
                state = "RETRYING"
            elif error:
                state = "FAILED"
            elif name in active:
                state = "LIVE"
            elif pushed is not None:
                state = "STARTING" if update is None else "INACTIVE"
            else:
                state = "READY" if present else "OFFLINE"
            tk.Label(top, text=state, bg=self.p.surface,
                     fg=self.p.cyan if state in ("READY", "LIVE") else self.p.amber, font=DATA).pack(side="right")
            x0, y0, x1, y1 = arrangement.tile_box(index)
            tk.Label(
                block,
                text=f"X {x0}-{x1 - 1} · Y {y0}-{y1 - 1}",
                bg=self.p.surface,
                fg=self.p.text3,
                font=DATA,
            ).pack(anchor="w")
            if error:
                tk.Label(block, text=error, bg=self.p.surface, fg=self.p.amber, wraplength=180,
                         justify="left", font=DATA).pack(anchor="w")
                self.shell._button(block, "RETRY", lambda n=name: self._retry(n), small=True).pack(
                    anchor="w", pady=(4, 0),
                )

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
        self._draw_preview()
        self._draw_slices()
        self._update_labels()

    def _count(self) -> int:
        cols, rows = LAYOUT_GRIDS[self.layout.get()]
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
