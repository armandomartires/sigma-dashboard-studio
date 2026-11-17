"""Zoom, navigation and grid overlays for a compound design viewport."""

import math
import logging
import tkinter as tk

from ax206_dashboard.arrange import bounds
from ax206_dashboard.compound_preferences import ZOOMS, GRID_SIZES, PAN_LIMIT, clean_view_preferences, clean_pan_positions, compound_pan_key, valid_editor_id
from ax206_dashboard.scrollbar import StudioScrollbar

DATA = ('Share Tech Mono', 9)
log = logging.getLogger(__name__)


class CompoundViewport:
    def make_viewport(self, parent):
        settings = getattr(getattr(self.editor.shell, 'studio', None), 'settings', None)
        stored = getattr(settings, 'compound_editor_view', getattr(self.editor.shell, '_compound_editor_view', {}))
        preferences = clean_view_preferences(stored)
        self.zoom = tk.StringVar(value=preferences['zoom'])
        self.grid = tk.BooleanVar(value=preferences['grid'])
        self.grid_size = tk.IntVar(value=preferences['grid_size'])
        self.snap.set(preferences['snap'])
        self.snap_button.configure(text=f"SNAP {preferences['grid_size']} PX · " + ('ON' if self.snap.get() else 'OFF'))
        self.center = None
        child = self.editor._selected_widget()
        if child is not None and self.zoom.get() != 'FIT':
            self.center = child['x'] + child['w'] / 2, child['y'] + child['h'] / 2
        owner = self.editor.owner
        scope = ()
        if not valid_editor_id(self.editor.draft.get('editor_id')):
            entry = getattr(owner, 'canvas_entry', None)
            scope = (str(owner.canvas_library().saved.parent.resolve()),
                     str(entry.path.resolve()) if entry is not None else getattr(owner, 'canvas_name', 'Untitled'))
        ancestor = getattr(self.editor, 'parent_editor', None)
        while ancestor is not None and scope:
            scope += (ancestor.draft['id'],)
            ancestor = ancestor.parent_editor
        self.pan_key = compound_pan_key(self.editor.draft, scope)
        pans = clean_pan_positions(getattr(settings, 'compound_editor_pans', getattr(self.editor.shell, '_compound_editor_pans', {})))
        if self.pan_key in pans:
            self.center = tuple(value * size for value, size in zip(pans[self.pan_key], self.editor.draft['compound']['size']))
        self._restore_center = self.center if self.pan_key in pans else None
        self.pan_timer = None
        self._pending_pan = None
        self._pan_error = ''
        self.pan = None
        self.viewport_size = (480, 320)
        controls = tk.Frame(parent, bg=self.p.bg)
        controls.pack(fill='x', pady=2)
        tk.Label(controls, text='ZOOM', bg=self.p.bg, fg=self.p.text3, font=DATA).pack(side='left')
        self.zoom_out_button = self.editor.shell._button(controls, '−', lambda: self.step_zoom(-1), small=True)
        self.zoom_out_button.pack(side='left', padx=(4, 0))
        menu = tk.OptionMenu(controls, self.zoom, 'FIT', *(f'{value}%' for value in ZOOMS), command=self.set_zoom)
        menu.configure(width=5, bg=self.p.void, fg=self.p.text1, highlightthickness=0, font=DATA)
        menu.pack(side='left')
        self.zoom_in_button = self.editor.shell._button(controls, '+', lambda: self.step_zoom(1), small=True)
        self.zoom_in_button.pack(side='left')
        self.grid_button = self.editor.shell._button(controls, 'GRID · ' + ('ON' if self.grid.get() else 'OFF'), self.toggle_grid, small=True)
        self.grid_button.pack(side='left', padx=(8, 4))
        menu = tk.OptionMenu(controls, self.grid_size, *GRID_SIZES, command=self.set_grid_size)
        menu.configure(width=2, bg=self.p.void, fg=self.p.text1, highlightthickness=0, font=DATA)
        menu.pack(side='left')
        tk.Label(controls, text='PX', bg=self.p.bg, fg=self.p.text3, font=DATA).pack(side='left')
        frame = tk.Frame(parent, bg=self.p.bg)
        frame.pack(fill='both', expand=True, pady=8)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        canvas = tk.Canvas(frame, width=480, height=320, bg=self.p.void, highlightthickness=0)
        canvas.grid(row=0, column=0, sticky='nsew')
        self.hscroll = StudioScrollbar(frame, self.p, orient='horizontal', command=lambda *args: self.scroll('x', *args))
        self.hscroll.grid(row=1, column=0, sticky='ew')
        self.vscroll = StudioScrollbar(frame, self.p, command=lambda *args: self.scroll('y', *args))
        self.vscroll.grid(row=0, column=1, sticky='ns')
        canvas.bind('<MouseWheel>', self.wheel)
        canvas.bind('<ButtonPress-2>', self.pan_start)
        canvas.bind('<B2-Motion>', self.pan_motion)
        canvas.bind('<ButtonRelease-2>', self.pan_end)
        for key in ('<plus>', '<equal>', '<KP_Add>'):
            canvas.bind(key, lambda event: self.step_zoom(1))
        for key in ('<minus>', '<KP_Subtract>'):
            canvas.bind(key, lambda event: self.step_zoom(-1))
        canvas.bind('<Control-Key-0>', lambda event: self.set_zoom('FIT'))
        return canvas

    def remember_view_preferences(self):
        preferences = dict(zoom=self.zoom.get(), grid=self.grid.get(), snap=self.snap.get(), grid_size=self.grid_size.get())
        self.editor.shell._compound_editor_view = dict(preferences)
        settings = getattr(getattr(self.editor.shell, 'studio', None), 'settings', None)
        save = getattr(settings, 'set_compound_editor_view', None)
        if save is not None:
            error = save(**preferences)
            self.editor.status.configure(text=error or '')

    def remember_pan(self, *, defer=True):
        if self.closed or self.zoom.get() == 'FIT' or self.center is None:
            return
        center = [max(0, min(1, value / size)) for value, size in zip(self.center, self.editor.draft['compound']['size'])]
        settings = getattr(getattr(self.editor.shell, 'studio', None), 'settings', None)
        pans = dict(getattr(settings, 'compound_editor_pans', getattr(self.editor.shell, '_compound_editor_pans', {})))
        pans.pop(self.pan_key, None)
        pans[self.pan_key] = list(center)
        self.editor.shell._compound_editor_pans = dict(list(pans.items())[-PAN_LIMIT:])
        save = getattr(settings, 'set_compound_editor_pan', None)
        if save is not None:
            save(self.pan_key, center, persist=False)
        self._pending_pan = center
        if self.pan_timer is not None:
            self.editor.window.after_cancel(self.pan_timer)
            self.pan_timer = None
        if defer:
            self.pan_timer = self.editor.window.after(350, self.flush_pan)
        else:
            self.flush_pan()

    def flush_pan(self):
        if self.pan_timer is not None:
            self.editor.window.after_cancel(self.pan_timer)
            self.pan_timer = None
        if self.closed or self._pending_pan is None:
            return
        settings = getattr(getattr(self.editor.shell, 'studio', None), 'settings', None)
        save = getattr(settings, 'set_compound_editor_pan', None)
        error = save(self.pan_key, self._pending_pan) if save is not None else None
        if error:
            self._pan_error = error
            self.editor.status.configure(text=error)
            log.warning('Could not remember compound pan: %s', error)
        else:
            self._pending_pan = None
            if self._pan_error and self.editor.status.cget('text') == self._pan_error:
                self.editor.status.configure(text='')
            self._pan_error = ''

    def fit_view(self):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        actual_viewport = width > 1 and height > 1
        width, height = (480 if width <= 1 else width), (320 if height <= 1 else height)
        self.viewport_size = width, height
        bw, bh = self.editor.draft['compound']['size']
        fit = self.zoom.get() == 'FIT'
        scale = min(max(1, width - 24) / bw, max(1, height - 24) / bh) if fit else int(self.zoom.get()[:-1]) / 100
        w, h = max(1, round(bw * scale)), max(1, round(bh * scale))
        desired = self._restore_center if self._restore_center is not None else self.center
        center = (bw / 2, bh / 2) if fit or desired is None else desired
        offsets = []
        for extent, world, basis, middle, scrollbar in zip((width, height), (w, h), (bw, bh), center, (self.hscroll, self.vscroll)):
            if world <= extent - 24:
                offset = (extent - world) / 2
                scrollbar.set(0, 1)
                scrollbar.state(['disabled'])
            else:
                offset = max(extent - 12 - world, min(12, extent / 2 - middle * world / basis))
                scrollbar.set((12 - offset) / (world + 24), (12 - offset + extent) / (world + 24))
                scrollbar.state(['!disabled'])
            offsets.append(offset)
        self.view = (*offsets, w, h)
        self.center = self.to_design(width / 2, height / 2)
        if actual_viewport:
            self._restore_center = None
        actual = w / bw * 100
        self.zoom_out_button.configure(state='normal' if actual > ZOOMS[0] else 'disabled')
        self.zoom_in_button.configure(state='normal' if actual < ZOOMS[-1] else 'disabled')

    def set_zoom(self, value, anchor=None):
        value = str(value).upper()
        if value not in ('FIT', *(f'{percent}%' for percent in ZOOMS)):
            return 'break'
        self._restore_center = None
        width, height = self.viewport_size
        if anchor is not None:
            point = self.to_design(*anchor)
        else:
            items = [item for item in self.editor.widgets if item['id'] in self.editor.selection]
            if items:
                x, y, w, h = bounds(items)
                point = x + w / 2, y + h / 2
            else:
                point = self.to_design(width / 2, height / 2)
        self.cancel()
        self.zoom.set(value)
        if anchor is not None and value != 'FIT':
            scale = int(value[:-1]) / 100
            self.center = point[0] + (width / 2 - anchor[0]) / scale, point[1] + (height / 2 - anchor[1]) / scale
        else:
            self.center = point
        self.render()
        self.remember_pan()
        self.remember_view_preferences()
        return 'break'

    def step_zoom(self, direction, anchor=None):
        percent = self.view[2] / self.editor.draft['compound']['size'][0] * 100
        choices = [value for value in ZOOMS if value > percent + .01] if direction > 0 else [value for value in reversed(ZOOMS) if value < percent - .01]
        if choices:
            self.set_zoom(f'{choices[0]}%', anchor)
        return 'break'

    def toggle_grid(self):
        self.grid.set(not self.grid.get())
        self.grid_button.configure(text='GRID · ' + ('ON' if self.grid.get() else 'OFF'))
        self.overlays()
        self.remember_view_preferences()

    def set_grid_size(self, size):
        size = int(size)
        if size not in GRID_SIZES:
            return
        self.cancel()
        self.grid_size.set(size)
        self.snap_button.configure(text=f'SNAP {size} PX · ' + ('ON' if self.snap.get() else 'OFF'))
        self.overlays()
        self.remember_view_preferences()

    def draw_grid(self):
        if not self.grid.get():
            return
        ox, oy, w, h = self.view
        width, height = self.viewport_size
        bw, bh = self.editor.draft['compound']['size']
        left, top, right, bottom = max(0, ox), max(0, oy), min(width, ox + w), min(height, oy + h)
        if left >= right or top >= bottom:
            return
        # Dense grids are thinned on screen; snap still uses the chosen spacing.
        for origin, world, basis, low, high, vertical in ((ox, w, bw, left, right, True), (oy, h, bh, top, bottom, False)):
            pixels = self.grid_size.get() * world / basis
            spacing = pixels * max(1, math.ceil(4 / pixels))
            start, stop = math.ceil((low - origin) / spacing), math.floor((high - origin) / spacing)
            for index in range(start, stop + 1):
                position = origin + index * spacing
                coords = (position, top, position, bottom) if vertical else (left, position, right, position)
                self.canvas.create_line(*coords, fill=self.p.line, tags=('editor-overlay', 'compound-grid'))

    def scroll(self, axis, command, value, units=None):
        index = 0 if axis == 'x' else 1
        extent = self.viewport_size[index]
        world = self.view[index + 2]
        basis = self.editor.draft['compound']['size'][index]
        if world <= extent - 24:
            return 'break'
        self._restore_center = None
        self.cancel()
        center = list(self.center)
        if command == 'moveto':
            center[index] = (float(value) * (world + 24) + extent / 2 - 12) * basis / world
        else:
            center[index] += float(value) * (extent * .9 if units == 'pages' else 20) * basis / world
        self.center = tuple(center)
        self.render()
        self.remember_pan()
        return 'break'

    def wheel(self, event):
        if not event.delta:
            return 'break'
        if event.state & 4:
            return self.step_zoom(1 if event.delta > 0 else -1, (event.x, event.y))
        return self.scroll('x' if event.state & 1 else 'y', 'scroll', -event.delta / 120, 'units')

    def pan_start(self, event):
        self._restore_center = None
        self.cancel()
        self.canvas.focus_set()
        self.pan = event.x, event.y, self.center
        self.canvas.configure(cursor='fleur')
        return 'break'

    def pan_motion(self, event):
        if self.pan:
            x, y, center = self.pan
            bw, bh = self.editor.draft['compound']['size']
            self.center = center[0] - (event.x - x) * bw / self.view[2], center[1] - (event.y - y) * bh / self.view[3]
            self.render()
            self.remember_pan()
        return 'break'

    def pan_end(self, _event=None):
        self.pan = None
        self.canvas.configure(cursor='')
        self.flush_pan()
        return 'break'
