"""Main window for the saved panels, and the Displays window that names them."""

from __future__ import annotations

import logging
from pathlib import Path

from ax206_dashboard.catalog import DisplayDesk, DisplayStore
from ax206_dashboard.log import LEVELS
from ax206_dashboard.panels import PanelSighting, suggested_name
from ax206_dashboard.settings import AppSettings

log = logging.getLogger("ax206_dashboard.ui")

# Shown under each panel. Orange matches the color used to prove a fill.
PALETTE: tuple[tuple[str, tuple[int, int, int]], ...] = (
    ("Black", (0, 0, 0)),
    ("White", (255, 255, 255)),
    ("Red", (255, 0, 0)),
    ("Green", (0, 255, 0)),
    ("Blue", (0, 0, 255)),
    ("Yellow", (255, 220, 0)),
    ("Orange", (255, 136, 0)),
    ("Cyan", (0, 200, 200)),
    ("Magenta", (220, 0, 180)),
    ("Gray", (128, 128, 128)),
)

PREVIEW_WIDTH = 240
PREVIEW_HEIGHT = 160


def rgb_hex(color: tuple[int, int, int]) -> str:
    return f"#{color[0]:02x}{color[1]:02x}{color[2]:02x}"


def _ink(color: tuple[int, int, int]) -> str:
    red, green, blue = color
    return "#000000" if (red * 299 + green * 587 + blue * 114) > 140000 else "#ffffff"


class Dashboard:
    """Saved panels, the color each one shows, and a palette under each one."""

    def __init__(self, root, desk: DisplayDesk, paint=None, settings: AppSettings | None = None) -> None:
        import tkinter as tk
        from tkinter import ttk

        self._tk = tk
        self._ttk = ttk
        self.root = root
        self.desk = desk
        self._paint = _paint_key if paint is None else paint
        self.settings = settings if settings is not None else AppSettings(None)
        self.displays_window = None
        self._previews: dict[str, object] = {}
        self._swatches: dict[str, list] = {}

        root.title("AX206 Dashboard")
        root.minsize(760, 480)
        self._build_menu()
        frame = ttk.Frame(root, padding=12)
        frame.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        header = ttk.Frame(frame)
        header.grid(row=0, column=0, sticky="ew")
        ttk.Label(header, text="AX206 Dashboard", font=("", 14, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        actions = ttk.Frame(header)
        actions.grid(row=0, column=1, sticky="e")
        ttk.Button(actions, text="Scan", command=self.refresh).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(actions, text="Displays…", command=self.open_displays).grid(row=0, column=1)
        header.columnconfigure(0, weight=1)

        self.status = ttk.Label(frame)
        self.status.grid(row=1, column=0, sticky="w", pady=(8, 8))
        self.body = ttk.Frame(frame)
        self.body.grid(row=2, column=0, sticky="nw")
        self.refresh()

    def refresh(self) -> None:
        log.debug("refresh")
        self.desk.rescan()
        self.rebuild()
        self._set_status(self.desk.status_text())

    def _build_menu(self) -> None:
        bar = self._tk.Menu(self.root)
        self.root.configure(menu=bar)
        settings_menu = self._tk.Menu(bar, tearoff=0)
        bar.add_cascade(label="Settings", menu=settings_menu)
        self._level_menu = self._tk.Menu(settings_menu, tearoff=0)
        settings_menu.add_cascade(label="Logging level", menu=self._level_menu)
        self._level_var = self._tk.StringVar(value=self.settings.logging_level)
        for level in LEVELS:
            self._level_menu.add_radiobutton(
                label=level,
                value=level,
                variable=self._level_var,
                command=self.choose_logging_level,
            )

    def rebuild(self) -> None:
        for child in self.body.winfo_children():
            child.destroy()
        self._previews = {}
        self._swatches = {}
        items = list(self.desk.store.displays)
        presence = {name: present for name, _key, present in self.desk.saved_rows()}
        if not items:
            self._ttk.Label(
                self.body, text="No saved displays. Open Displays… to add one."
            ).grid(row=0, column=0, sticky="w")
            return
        for index, item in enumerate(items):
            self._card(item.name, item.color, presence.get(item.name, False)).grid(
                row=0, column=index, sticky="n", padx=(0, 16)
            )

    def apply(self, name: str, color: tuple[int, int, int]) -> None:
        error = self.desk.apply_color(name, color, self._paint)
        self.rebuild()
        self._set_status(error or f"{name} set to {rgb_hex(color)}")

    def choose_logging_level(self) -> None:
        error = self.settings.set_logging_level(self._level_var.get())
        self._set_status(error or f"Logging level {self.settings.logging_level}")

    def open_displays(self) -> None:
        if self.displays_window is not None and self.displays_window.winfo_exists():
            self.displays_window.lift()
            return
        log.info("open Displays")
        top = self._tk.Toplevel(self.root)
        top.title("Displays")
        top.transient(self.root)
        self.displays_window = top
        DisplayWindow(top, self.desk, on_change=self._after_displays)
        top.protocol("WM_DELETE_WINDOW", top.destroy)

    def preview_fill(self, name: str) -> str:
        canvas = self._previews[name]
        return canvas.itemcget(canvas.find_all()[0], "fill")

    def palette_state(self, name: str) -> str:
        return str(self._swatches[name][0].cget("state"))

    def _after_displays(self) -> None:
        self.rebuild()
        self._set_status(self.desk.status_text())

    def _set_status(self, text: str) -> None:
        self.status.configure(text=text)

    def _card(self, name: str, color: tuple[int, int, int] | None, present: bool):
        tk = self._tk
        ttk = self._ttk
        card = ttk.Frame(self.body, padding=8)
        title = ttk.Frame(card)
        title.grid(row=0, column=0, sticky="ew")
        ttk.Label(title, text=name, font=("", 12, "bold")).grid(row=0, column=0, sticky="w")
        state = "present" if present else "not attached"
        ttk.Label(title, text=state).grid(row=0, column=1, sticky="e", padx=(12, 0))
        title.columnconfigure(0, weight=1)

        canvas = tk.Canvas(
            card,
            width=PREVIEW_WIDTH,
            height=PREVIEW_HEIGHT,
            highlightthickness=1,
            highlightbackground="#888888",
        )
        canvas.grid(row=1, column=0, pady=(8, 8))
        if color is None:
            canvas.configure(bg="#f4f4f4")
            canvas.create_text(
                PREVIEW_WIDTH // 2,
                PREVIEW_HEIGHT // 2,
                text="No color yet",
                fill="#666666",
            )
        else:
            canvas.configure(bg=rgb_hex(color))
            canvas.create_rectangle(
                0, 0, PREVIEW_WIDTH, PREVIEW_HEIGHT, fill=rgb_hex(color), outline=""
            )
        self._previews[name] = canvas

        palette = ttk.Frame(card)
        palette.grid(row=2, column=0, sticky="w")
        buttons = []
        for index, (label, rgb) in enumerate(PALETTE):
            chosen = color == rgb
            button = tk.Button(
                palette,
                text=label,
                width=8,
                bg=rgb_hex(rgb),
                fg=_ink(rgb),
                activebackground=rgb_hex(rgb),
                activeforeground=_ink(rgb),
                relief="sunken" if chosen else "raised",
                state="normal" if present else "disabled",
                command=lambda n=name, c=rgb: self.apply(n, c),
            )
            button.grid(row=index // 5, column=index % 5, padx=2, pady=2)
            buttons.append(button)
        self._swatches[name] = buttons
        return card


class DisplayWindow:
    def __init__(self, root, desk: DisplayDesk, on_change=None) -> None:
        import tkinter as tk
        from tkinter import ttk

        self.root = root
        self.desk = desk
        self._on_change = on_change
        self._attached_rows: list[PanelSighting] = []
        self._saved_names: list[str] = []

        root.title("Displays")
        root.minsize(560, 420)
        frame = ttk.Frame(root, padding=12)
        frame.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        header = ttk.Frame(frame)
        header.grid(row=0, column=0, sticky="ew")
        ttk.Label(header, text="Displays", font=("", 14, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Button(header, text="Scan", command=self.on_scan).grid(row=0, column=1, sticky="e")
        header.columnconfigure(0, weight=1)

        self.status = ttk.Label(frame)
        self.status.grid(row=1, column=0, sticky="w", pady=(8, 8))

        ttk.Label(frame, text="Attached now").grid(row=2, column=0, sticky="w")
        self.attached = tk.Listbox(frame, height=6, width=78, exportselection=False)
        self.attached.grid(row=3, column=0, sticky="ew")
        self.attached.bind("<<ListboxSelect>>", self.on_pick)

        add_row = ttk.Frame(frame)
        add_row.grid(row=4, column=0, sticky="ew", pady=8)
        ttk.Label(add_row, text="Name").grid(row=0, column=0, padx=(0, 8))
        self.name = ttk.Entry(add_row)
        self.name.grid(row=0, column=1, sticky="ew")
        ttk.Button(add_row, text="Add", command=self.on_add).grid(row=0, column=2, padx=(8, 0))
        add_row.columnconfigure(1, weight=1)
        self.name.bind("<Return>", lambda _event: self.on_add())

        ttk.Label(frame, text="Saved").grid(row=5, column=0, sticky="w")
        self.saved = tk.Listbox(frame, height=6, width=78, exportselection=False)
        self.saved.grid(row=6, column=0, sticky="ew")
        ttk.Button(frame, text="Remove", command=self.on_remove).grid(
            row=7, column=0, sticky="w", pady=(8, 0)
        )

        self.on_scan()

    def on_scan(self) -> None:
        self.desk.rescan()
        self._paint(self.desk.status_text())

    def on_pick(self, _event=None) -> None:
        row = self._selected_attached()
        if row is None:
            return
        self.name.delete(0, "end")
        self.name.insert(0, suggested_name(row, self._attached_rows))

    def on_add(self) -> None:
        row = self._selected_attached()
        if row is None:
            self._paint("Select an attached panel.")
            return
        error = self.desk.add(row.key, self.name.get())
        if error:
            self._paint(error)
            return
        self.name.delete(0, "end")
        self._paint(self.desk.status_text())

    def on_remove(self) -> None:
        name = self._selected_saved_name()
        if name is None:
            self._paint("Select a saved display.")
            return
        error = self.desk.remove(name)
        self._paint(error or self.desk.status_text())

    def _paint(self, status: str) -> None:
        self._attached_rows = list(self.desk.attached)
        self.attached.delete(0, "end")
        for row in self._attached_rows:
            self.attached.insert("end", row.line())

        self._saved_names = []
        self.saved.delete(0, "end")
        for name, key, present in self.desk.saved_rows():
            state = "present" if present else "not attached"
            self.saved.insert("end", f"{name} — {state} — {key}")
            self._saved_names.append(name)

        self.status.configure(text=status)
        if self._on_change is not None:
            self._on_change()

    def _selected_attached(self) -> PanelSighting | None:
        selection = self.attached.curselection()
        if not selection:
            return None
        return self._attached_rows[selection[0]]

    def _selected_saved_name(self) -> str | None:
        selection = self.saved.curselection()
        if not selection:
            return None
        return self._saved_names[selection[0]]


def _paint_key(key: str, red: int, green: int, blue: int) -> None:
    from ax206_dashboard.ax206 import AX206Display
    from ax206_dashboard.driver import fill_one

    fill_one(AX206Display(key=key), red, green, blue)


def run_ui(
    store: DisplayStore | None = None,
    scan=None,
    paint=None,
    settings: AppSettings | None = None,
) -> None:
    from ax206_dashboard.log import configure_logging

    if store is None:
        store = DisplayStore(Path("displays.json"))
    if settings is None:
        settings = AppSettings(Path("settings.json"))
        configure_logging(
            settings.effective_level(),
            Path(settings.log_folder),
            max_bytes=settings.max_file_mb * 1_000_000,
            keep_days=settings.keep_days,
        )
        if settings.load_error:
            log.error("%s", settings.load_error)
    log_dir = Path(settings.log_folder)
    from ax206_dashboard.windows_startup import SingleInstance
    instance = SingleInstance(Path.cwd())
    if not instance.acquire():
        return
    engine = None
    desktop = None
    frame_renderer = None
    try:
        if scan is None and paint is None:
            from ax206_dashboard.engine_client import EngineClient

            engine = EngineClient(lambda: store.displays, library_folder=settings.library_folder,
                                  restore=settings.restore_dashboards)
            scan = engine.scan
            paint = engine.paint
        if scan is None:
            from ax206_dashboard.ax206 import list_attached_panels

            scan = list_attached_panels
        import tkinter as tk

        from ax206_dashboard.shell import StudioWindow
        from ax206_dashboard.studio import Studio

        studio = Studio(
            DisplayDesk(store, scan),
            settings,
            paint,
            show=None if engine is None else engine.show,
            present=None if engine is None else engine.present,
            log_path=log_dir / "ax206-dashboard.log",
        )
        studio.scan()
        root = tk.Tk()
        from ax206_dashboard.preview_render import PreviewRenderer
        frame_renderer = PreviewRenderer(root)
        window = StudioWindow(root, studio, engine=engine, frame_renderer=frame_renderer)
        from ax206_dashboard.desktop import DesktopRuntime
        desktop = DesktopRuntime(window, activation=instance.marker)
        window.desktop = desktop
        studio.general_changed = desktop.apply
        desktop.start()
        if engine is not None:
            from ax206_dashboard.sensor_setup_ui import SensorStartup
            window.sensor_startup = SensorStartup(window.sources_page)
            root.after_idle(window.sensor_startup.start)
        root.mainloop()
    finally:
        if frame_renderer is not None:
            frame_renderer.close()
        if desktop is not None:
            desktop.close()
        if engine is not None:
            engine.close()
        instance.close()
