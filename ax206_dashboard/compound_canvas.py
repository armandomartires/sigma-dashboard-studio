"""Screen-only tools for the compound's local design area."""

from copy import deepcopy
import tkinter as tk

from PIL import ImageTk

from ax206_dashboard.arrange import align, bounds, distribute
from ax206_dashboard.compound_view import CompoundViewport
from ax206_dashboard.editor_history import EditorHistory
from ax206_dashboard.icons import icon_image
from ax206_dashboard.render import render_dashboard, frame_image

DATA = ('Share Tech Mono', 9)


class CompoundCanvas(CompoundViewport):
    def __init__(self, editor, parent):
        self.editor, self.p = editor, editor.p
        self.drag = None
        self.revision = 0
        self.closed = False
        self.photo = None
        self.image_item = None
        self.view = (12, 12, 456, 296)
        tools = tk.Frame(parent, bg=self.p.bg)
        tools.pack(fill='x')
        self.reference = tk.StringVar(value='area')
        tk.Label(tools, text='ALIGN TO', bg=self.p.bg, fg=self.p.text3, font=DATA).pack(side='left')
        menu = tk.OptionMenu(tools, self.reference, 'area', 'selection')
        menu.configure(bg=self.p.void, fg=self.p.text1, highlightthickness=0, font=DATA)
        menu.pack(side='left', padx=4)
        self.icons, self.buttons = {}, {}
        for edge in ('left', 'center', 'right', 'top', 'middle', 'bottom'):
            self.icons[edge] = icon_image('align-' + edge, self.p.text2)
            button = editor.shell._button(tools, '', lambda edge=edge: self.align(edge), small=True)
            button.configure(image=self.icons[edge], padx=3, pady=2)
            button.pack(side='left', padx=1)
            button.bind('<Enter>', lambda event, edge=edge: editor.status.configure(text='Align elements: ' + edge))
            button.bind('<Leave>', lambda event: editor.status.configure(text=''))
            self.buttons[edge] = button
        actions = tk.Frame(parent, bg=self.p.bg)
        actions.pack(fill='x', pady=4)
        self.undo_button = editor.shell._button(actions, 'UNDO', editor.undo, small=True)
        self.undo_button.pack(side='left')
        self.redo_button = editor.shell._button(actions, 'REDO', editor.redo, small=True)
        self.redo_button.pack(side='left', padx=3)
        self.snap = tk.BooleanVar(value=False)
        self.snap_button = editor.shell._button(actions, 'SNAP 8 PX · OFF', self.toggle_snap, small=True)
        self.snap_button.pack(side='left', padx=4)
        for axis in ('horizontal', 'vertical'):
            self.icons[axis] = icon_image('distribute-' + axis, self.p.text2)
            button = editor.shell._button(actions, '', lambda axis=axis: self.distribute(axis), small=True)
            button.configure(image=self.icons[axis], padx=3, pady=2)
            button.pack(side='left', padx=2)
            button.bind('<Enter>', lambda event, axis=axis: editor.status.configure(text='Distribute equal gaps: ' + axis))
            button.bind('<Leave>', lambda event: editor.status.configure(text=''))
            self.buttons[axis] = button
        self.canvas = editor.canvas = self.make_viewport(parent)
        self.canvas.bind('<Configure>', self.configure)
        self.canvas.bind('<Button-1>', self.press)
        self.canvas.bind('<B1-Motion>', self.motion)
        self.canvas.bind('<ButtonRelease-1>', self.release)
        self.canvas.bind('<Double-Button-1>', self.open_contents)
        self.canvas.bind('<Motion>', self.hover)
        self.canvas.bind('<Escape>', self.cancel)
        self.canvas.bind('<Control-a>', self.select_all)
        self.canvas.bind('<Delete>', self.delete)
        self.canvas.bind('<BackSpace>', self.delete)
        for key, dx, dy in (('Left', -1, 0), ('Right', 1, 0), ('Up', 0, -1), ('Down', 0, 1)):
            self.canvas.bind('<' + key + '>', lambda event, dx=dx, dy=dy: self.nudge(event, dx, dy))

    def toggle_snap(self):
        self.snap.set(not self.snap.get())
        self.snap_button.configure(text=f'SNAP {self.grid_size.get()} PX · ' + ('ON' if self.snap.get() else 'OFF'))
        self.remember_view_preferences()

    def configure(self, _event=None):
        if not self.closed:
            self.cancel()
            self.render()

    def to_screen(self, x, y):
        ox, oy, w, h = self.view
        bw, bh = self.editor.draft['compound']['size']
        return ox + x * w / bw, oy + y * h / bh

    def to_design(self, x, y):
        ox, oy, w, h = self.view
        bw, bh = self.editor.draft['compound']['size']
        return (x - ox) * bw / w, (y - oy) * bh / h

    def box(self, child):
        return (*self.to_screen(child['x'], child['y']),
                *self.to_screen(child['x'] + child['w'], child['y'] + child['h']))

    def handles(self):
        child = self.editor._selected_widget()
        if len(self.editor.selection) != 1 or child is None:
            return {}
        x, y, right, bottom = self.box(child)
        return {'nw': (x, y), 'n': ((x + right) / 2, y), 'ne': (right, y),
                'e': (right, (y + bottom) / 2), 'se': (right, bottom),
                's': ((x + right) / 2, bottom), 'sw': (x, bottom), 'w': (x, (y + bottom) / 2)}

    def handle_at(self, x, y):
        return next((name for name, (hx, hy) in self.handles().items() if abs(x - hx) <= 5 and abs(y - hy) <= 5), None)

    def hover(self, event):
        handle = self.handle_at(event.x, event.y)
        cursor = {'n': 'sb_v_double_arrow', 's': 'sb_v_double_arrow', 'w': 'sb_h_double_arrow',
                  'e': 'sb_h_double_arrow', 'nw': 'size_nw_se', 'se': 'size_nw_se',
                  'ne': 'size_ne_sw', 'sw': 'size_ne_sw'}.get(handle, '')
        self.canvas.configure(cursor=cursor)

    def overlays(self):
        self.canvas.delete('editor-overlay')
        ox, oy, w, h = self.view
        self.draw_grid()
        self.canvas.create_rectangle(ox, oy, ox + w, oy + h, outline=self.p.text3, tags='editor-overlay')
        for child in self.editor.widgets:
            selected = child['id'] in self.editor.selection
            self.canvas.create_rectangle(*self.box(child), outline=self.p.cyan if selected else self.p.text3,
                dash=() if selected else (3, 3), tags=('editor-overlay', 'element-selection' if selected else 'element-box'))
        for x, y in self.handles().values():
            self.canvas.create_rectangle(x - 4, y - 4, x + 4, y + 4, outline=self.p.cyan, fill=self.p.void,
                                         tags=('editor-overlay', 'resize-handle'))
        if self.drag and self.drag['kind'] == 'marquee':
            self.canvas.create_rectangle(*self.drag['screen'], outline=self.p.cyan, dash=(4, 2), tags='editor-overlay')
        self.canvas.tag_raise('editor-overlay')
        count = len(self.editor.selection)
        for action, button in self.buttons.items():
            button.configure(state='normal' if count >= (3 if action in ('horizontal', 'vertical') else 1) else 'disabled')
        self.undo_button.configure(state='normal' if self.editor.history.undo and not self.drag else 'disabled')
        self.redo_button.configure(state='normal' if self.editor.history.redo and not self.drag else 'disabled')

    def render(self):
        if self.closed:
            return
        self.fit_view()
        width, height = self.viewport_size
        x, y, w, h = self.view
        self.overlays()
        # A neutral frame exposes local design space independently of parent
        # title/padding and physical dimensions. Artwork still uses the device renderer.
        preview = deepcopy(self.editor.draft)
        preview.update(x=x * 480 / width, y=y * 320 / height, w=w * 480 / width, h=h * 320 / height, style={'version': 1,
            'padding': dict.fromkeys(('top', 'right', 'bottom', 'left'), 0), 'elements': {'label': {'visible': False}}})
        # Sample-only ticks can accept an older complete frame of the same
        # layout. Reject outdated geometry without starving a slow renderer.
        spec = (self.view, self.viewport_size, EditorHistory.snapshot(self.editor.widgets, set(), None)[0])
        if spec != getattr(self, '_render_spec', None):
            self.revision += 1
            self._render_spec = spec
        revision = self.revision
        callback = lambda image: self.show_image(image, revision)
        renderer = getattr(self.editor.shell, 'frame_renderer', None)
        if renderer is not None:
            renderer.request(f'compound-{id(self.editor)}', [preview], width=width, height=height, backlight=100, callback=callback)
        else:
            callback(frame_image(render_dashboard([preview], width, height), width, height))

    def show_image(self, image, revision):
        if self.closed or revision != self.revision or not self.canvas.winfo_exists():
            return
        self.photo = ImageTk.PhotoImage(image, master=self.canvas)
        if self.image_item is None:
            self.image_item = self.canvas.create_image(0, 0, image=self.photo, anchor='nw', tags='compound-art')
        else:
            self.canvas.coords(self.image_item, 0, 0)
            self.canvas.itemconfigure(self.image_item, image=self.photo)
        self.canvas.tag_lower(self.image_item)

    def open_contents(self, event):
        self.cancel()
        x, y = self.to_design(event.x, event.y)
        hit = next((item for item in reversed(self.editor.widgets) if
            item['x'] <= x <= item['x'] + item['w'] and item['y'] <= y <= item['y'] + item['h']), None)
        if hit is not None and hit['kind'] == 'COMPOUND':
            self.editor._choose({hit['id']}, hit['id'])
            self.editor._redraw()
            self.editor.edit_contents()
        return 'break'

    def press(self, event):
        self.editor._commit_pending()
        self.canvas.focus_set()
        self.cancel()
        x, y = self.to_design(event.x, event.y)
        self.editor.history.remember(self.editor.widgets, self.editor.selection, self.editor.selected)
        handle = None if event.state & 1 else self.handle_at(event.x, event.y)
        hit = next((item for item in reversed(self.editor.widgets) if
            item['x'] <= x <= item['x'] + item['w'] and item['y'] <= y <= item['y'] + item['h']), None)
        if handle:
            kind = 'resize'
        elif hit:
            if event.state & 1:
                ids = self.editor.selection ^ {hit['id']}
                self.editor._choose(ids, hit['id'])
                self.editor._redraw()
                return 'break'
            if hit['id'] not in self.editor.selection:
                self.editor._choose({hit['id']}, hit['id'])
            else:
                self.editor.selected = hit['id']
            kind = 'move'
        else:
            kind = 'marquee'
        previous = set(self.editor.selection) if event.state & 1 else set()
        if kind == 'marquee':
            self.editor._choose(previous)
        self.editor.history.remember(self.editor.widgets, self.editor.selection, self.editor.selected)
        self.drag = dict(kind=kind, x=x, y=y, handle=handle, primary=self.editor.selected,
            start={item['id']: {key: item[key] for key in ('x', 'y', 'w', 'h')}
                   for item in self.editor.widgets if item['id'] in self.editor.selection},
            previous=previous, screen=(event.x, event.y, event.x, event.y))
        self.editor._redraw()
        return 'break'

    def quantize(self, number):
        step = self.grid_size.get()
        return int(round(number / step) * step if self.snap.get() else round(number))

    def motion(self, event):
        if not self.drag:
            return
        x, y = self.to_design(event.x, event.y)
        dx, dy = x - self.drag['x'], y - self.drag['y']
        if self.drag['kind'] == 'marquee':
            sx, sy, _x, _y = self.drag['screen']
            self.drag['screen'] = sx, sy, event.x, event.y
            self.overlays()
            return
        start = self.drag['start']
        bw, bh = self.editor.draft['compound']['size']
        if self.drag['kind'] == 'move':
            primary = start[self.drag['primary']]
            dx, dy = self.quantize(primary['x'] + dx) - primary['x'], self.quantize(primary['y'] + dy) - primary['y']
            left, top, w, h = bounds(list(start.values()))
            dx, dy = max(-left, min(bw - left - w, dx)), max(-top, min(bh - top - h, dy))
            for child in self.editor.widgets:
                if child['id'] in start:
                    child.update(x=start[child['id']]['x'] + dx, y=start[child['id']]['y'] + dy)
        else:
            child = self.editor._selected_widget()
            initial = start[child['id']]
            left, top = initial['x'], initial['y']
            right, bottom = left + initial['w'], top + initial['h']
            handle = self.drag['handle']
            if 'w' in handle: left = max(0, min(right - 1, self.quantize(left + dx)))
            if 'e' in handle: right = min(bw, max(left + 1, self.quantize(right + dx)))
            if 'n' in handle: top = max(0, min(bottom - 1, self.quantize(top + dy)))
            if 's' in handle: bottom = min(bh, max(top + 1, self.quantize(bottom + dy)))
            child.update(x=left, y=top, w=right - left, h=bottom - top)
        self.editor._redraw()

    def release(self, event):
        if not self.drag:
            return
        self.motion(event)
        if self.drag['kind'] == 'marquee':
            x, y = self.to_design(event.x, event.y)
            left, right = sorted((self.drag['x'], x))
            top, bottom = sorted((self.drag['y'], y))
            ids = {item['id'] for item in self.editor.widgets if left <= item['x'] and top <= item['y']
                   and item['x'] + item['w'] <= right and item['y'] + item['h'] <= bottom}
            self.editor._choose(self.drag['previous'] | ids)
        self.drag = None
        self.editor._redraw()

    def cancel(self, _event=None):
        if self.pan:
            self.pan_end()
        if self.drag:
            for child in self.editor.widgets:
                if child['id'] in self.drag['start']:
                    child.update(self.drag['start'][child['id']])
            if self.drag['kind'] == 'marquee':
                self.editor._choose(self.drag['previous'])
            self.drag = None
            self.editor._redraw()
        return 'break'

    def align(self, edge):
        self.editor._commit_pending()
        if self.drag:
            return
        self.editor.history.remember(self.editor.widgets, self.editor.selection, self.editor.selected)
        align(self.editor.widgets, self.editor.selection, edge,
              'canvas' if self.reference.get() == 'area' else 'selection', self.editor.draft['compound']['size'])
        self.canvas.focus_set()
        self.editor._redraw()

    def distribute(self, axis):
        self.editor._commit_pending()
        if not self.drag:
            self.editor.history.remember(self.editor.widgets, self.editor.selection, self.editor.selected)
            positions = {item['id']: (item['x'], item['y']) for item in self.editor.widgets}
            distribute(self.editor.widgets, self.editor.selection, axis)
            bw, bh = self.editor.draft['compound']['size']
            invalid = any(not (0 <= item['x'] <= bw - item['w'] and 0 <= item['y'] <= bh - item['h'])
                          for item in self.editor.widgets)
            if invalid:
                for item in self.editor.widgets:
                    item['x'], item['y'] = positions[item['id']]
            self.canvas.focus_set()
            self.editor._redraw()
            self.editor.status.configure(text='Not enough room to distribute these elements within the design area.' if invalid else '')

    def nudge(self, event, dx, dy):
        if not self.drag and self.editor.selection:
            self.editor.history.remember(self.editor.widgets, self.editor.selection, self.editor.selected)
            items = [item for item in self.editor.widgets if item['id'] in self.editor.selection]
            left, top, w, h = bounds(items)
            bw, bh = self.editor.draft['compound']['size']
            step = 10 if event.state & 1 else 1
            dx, dy = max(-left, min(bw - left - w, dx * step)), max(-top, min(bh - top - h, dy * step))
            for item in items:
                item['x'] += dx
                item['y'] += dy
            self.editor._redraw()
        return 'break'

    def select_all(self, _event=None):
        if self.drag:
            return 'break'
        self.editor._choose({item['id'] for item in self.editor.widgets})
        self.editor._redraw()
        return 'break'

    def delete(self, _event=None):
        if not self.drag:
            self.editor.history.remember(self.editor.widgets, self.editor.selection, self.editor.selected)
            self.editor.remove()
        return 'break'
