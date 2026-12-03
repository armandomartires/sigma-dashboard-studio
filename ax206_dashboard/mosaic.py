"""Saved AX206 mosaic arrangements and their logical pixel geometry."""

from dataclasses import dataclass

from ax206_dashboard.present import PHYSICAL_HEIGHT, PHYSICAL_WIDTH, _transform

LAYOUTS = {
    "2x1": (2, 1, "SIDE BY SIDE"),
    "1x2": (1, 2, "STACKED"),
    "2x2": (2, 2, "QUAD"),
    "3x1": (3, 1, "STRIP"),
}
LAYOUT_GRIDS = {
    **{key: (columns, rows) for key, (columns, rows, _) in LAYOUTS.items()},
    "1x3": (1, 3),
    "1x4": (1, 4),
    "4x1": (4, 1),
}
DEFAULT_BEZEL = 24
MAX_BEZEL = 160
LANDSCAPE_ORIENTATIONS = (0, 180, 360)


@dataclass(frozen=True)
class MosaicArrangement:
    layout: str
    slots: tuple[str, ...]
    compensate: bool = True
    bezel_gap: int = DEFAULT_BEZEL

    def __post_init__(self):
        if self.layout not in LAYOUT_GRIDS:
            raise ValueError("Unknown mosaic layout.")
        columns, rows = self.grid
        if len(self.slots) != columns * rows or any(not isinstance(name, str) for name in self.slots):
            raise ValueError("Tile assignments must match the mosaic layout.")
        if len(set(self.displays)) != len(self.displays):
            raise ValueError("A display can only occupy one tile.")
        if type(self.compensate) is not bool or type(self.bezel_gap) is not int or not 0 <= self.bezel_gap <= MAX_BEZEL:
            raise ValueError("Invalid bezel settings.")

    @property
    def grid(self):
        return LAYOUT_GRIDS[self.layout]

    @property
    def displays(self):
        return tuple(name for name in self.slots if name)

    @property
    def gap(self):
        return self.bezel_gap if self.compensate else 0

    @property
    def size(self):
        columns, rows = self.grid
        return (columns * PHYSICAL_WIDTH + (columns - 1) * self.gap,
                rows * PHYSICAL_HEIGHT + (rows - 1) * self.gap)

    def tile_box(self, index):
        """Return row-major, half-open crop bounds in logical canvas pixels."""
        columns, _ = self.grid
        row, column = divmod(index, columns)
        x = column * (PHYSICAL_WIDTH + self.gap)
        y = row * (PHYSICAL_HEIGHT + self.gap)
        return x, y, x + PHYSICAL_WIDTH, y + PHYSICAL_HEIGHT

    def record(self, name):
        columns, rows = self.grid
        width, height = self.size
        return {
            "name": name, "layout": f"{columns} × {rows}", "canvas": f"{width} × {height} PX",
            "displays": list(self.displays), "layout_id": self.layout, "slots": list(self.slots),
            "compensate": self.compensate, "bezel_gap": self.bezel_gap,
        }

    @classmethod
    def from_record(cls, record):
        if "layout_id" in record:
            layout = record["layout_id"]
            slots = record.get("slots")
            if not isinstance(layout, str) or not isinstance(slots, list):
                raise ValueError("Invalid saved mosaic arrangement.")
            return cls(layout, tuple(slots), record.get("compensate"), record.get("bezel_gap"))

        # Legacy summaries stored display list order, with no empty slots or bezel fields.
        title = record.get("layout")
        displays = record.get("displays")
        for layout, (columns, rows) in LAYOUT_GRIDS.items():
            count = columns * rows
            if title == f"{columns} × {rows}" and isinstance(displays, list) and 2 <= len(displays) <= count:
                return cls(layout, tuple(displays) + ("",) * (count - len(displays)), compensate=False)
        raise ValueError("Unsupported saved mosaic layout.")


def mosaic_tile_frame(arrangement, index, frame, panel):
    """Crop an RGB565 canvas and apply the tile's presentation settings."""
    left, top, right, bottom = arrangement.tile_box(index)
    stride = arrangement.size[0] * 2
    pixels = b"".join(frame[y * stride + left * 2:y * stride + right * 2] for y in range(top, bottom))
    return _transform(pixels, PHYSICAL_WIDTH, PHYSICAL_HEIGHT, panel["backlight"], panel["orientation"])


def push_mosaic(arrangement, widgets, panels, show, *, inflight=(), cancelled=None, skip=None, output=None):
    """Render one device-depth snapshot and send its assigned landscape slices.

    Panels are keyed by saved name. Each result is None on success or a
    message for that panel; a missing or failed panel does not affect its peers.
    """
    from ax206_dashboard.render import render_dashboard

    width, height = arrangement.size
    results = {}
    targets = []
    for index, name in enumerate(arrangement.slots):
        if not name:
            continue
        panel = panels.get(name)
        if panel is None:
            results[name] = "Display is no longer saved."
        elif panel["orientation"] not in LANDSCAPE_ORIENTATIONS:
            results[name] = "Use a landscape orientation for Mosaic."
        else:
            targets.append((index, name, panel))
    if not targets or (cancelled is not None and cancelled.is_set()):
        return results

    frame = memoryview(render_dashboard(widgets, width, height))
    for worker in inflight:
        worker.join()
    for index, name, panel in targets:
        try:
            if cancelled is not None and cancelled.is_set():
                break
            if skip is not None and skip(name):
                continue
            if output is not None:
                output(panel, lambda effective: mosaic_tile_frame(arrangement, index, frame, effective))
            else:
                pixels = mosaic_tile_frame(arrangement, index, frame, panel)
                if cancelled is not None and cancelled.is_set():
                    break
                show(panel["key"], pixels)
        except Exception as exc:
            results[name] = str(exc) or type(exc).__name__
        else:
            results[name] = None
    return results
