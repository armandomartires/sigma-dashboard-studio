"""Focused compound editing; draft changes become one canvas edit on Apply."""

from copy import deepcopy
import tkinter as tk
import uuid
from tkinter import messagebox

from ax206_dashboard.compound import TRANSIENT, refresh_compounds, qualified_readings
from ax206_dashboard.compound_canvas import CompoundCanvas
from ax206_dashboard.editor_history import EditorHistory
from ax206_dashboard.plugins import LEAF_KINDS
from ax206_dashboard.scroll_list import scroll_list
from ax206_dashboard.scrollbar import StudioScrollbar
from ax206_dashboard.session import clean_widgets
from ax206_dashboard.widget_style_ui import WidgetStyleControls

DATA = ('Share Tech Mono', 9)


class CompoundEditor:
    def __init__(self, page, widget, *, new=False):
        self.owner, self.shell, self.p = page, page.shell, page.p
        self.draft = deepcopy(widget)
        self.is_new = new
        self.widgets = self.draft['compound']['children']
        self.selected = self.widgets[0]['id'] if self.widgets else None
        self.selection = {self.selected} if self.selected else set()
        self.history = EditorHistory()
        self._loading = False
        self._put = page._put
        self.window = tk.Toplevel(page.canvas.winfo_toplevel())
        self.window.title('Edit compound widget')
        self.window.configure(bg=self.p.bg)
        self.window.transient(page.canvas.winfo_toplevel())
        self.window.minsize(1040, 660)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.window.bind('<Control-z>', self._history_shortcut)
        self.window.bind('<Control-y>', lambda event: self._history_shortcut(event, True))
        self.window.bind('<Control-Shift-Z>', lambda event: self._history_shortcut(event, True))
        width, height = self.draft['compound']['size']
        tk.Label(self.window, text=f"{widget['label']} · DESIGN AREA {width} × {height} · APPLY RECORDS ONE UNDO STEP",
                 bg=self.p.bg, fg=self.p.text2, font=DATA).pack(anchor='w', padx=12, pady=12)
        body = tk.Frame(self.window, bg=self.p.bg)
        body.pack(fill='both', expand=True, padx=12)
        left = tk.Frame(body, bg=self.p.surface)
        left.pack(side='left', fill='y', padx=(0, 8))
        tk.Label(left, text='ELEMENTS', bg=self.p.surface, fg=self.p.text1, font=DATA).pack(anchor='w', padx=8, pady=8)
        list_frame = tk.Frame(left, bg=self.p.surface)
        list_frame.pack(fill='both', expand=True)
        self.listbox = tk.Listbox(list_frame, width=22, height=12, bg=self.p.void, fg=self.p.text1,
                                  selectbackground=self.p.raised, exportselection=False, selectmode='extended', font=DATA)
        self.listbox.pack(side='left', fill='both', expand=True)
        scrollbar = StudioScrollbar(list_frame, self.p, command=self.listbox.yview)
        scrollbar.pack(side='right', fill='y')
        self.listbox.configure(yscrollcommand=scrollbar.set)
        self.listbox.bind('<<ListboxSelect>>', self._select)
        self.bindings = {}
        for plugin in page._plugins():
            for field in plugin.fields:
                key = f'{len(self.bindings) + 1} · {plugin.name} · {field.label}'
                self.bindings[key] = (plugin.id, field)
        self.binding = tk.StringVar(value=next(iter(self.bindings), 'NO SOURCES'))
        self.binding_menu = tk.OptionMenu(left, self.binding, *(tuple(self.bindings) or ('NO SOURCES',)))
        self.binding_menu.configure(width=22, bg=self.p.void, fg=self.p.text1, font=DATA, highlightthickness=0)
        self.binding_menu.pack(fill='x', padx=8, pady=6)
        page.shell._button(left, 'ADD SOURCE ELEMENT', self.add_source, small=True).pack(fill='x', padx=8)
        page.shell._button(left, 'ADD STATIC TEXT', self.add_text, small=True).pack(fill='x', padx=8, pady=3)
        page.shell._button(left, 'BIND SELECTED TO SOURCE', self.bind_source, small=True).pack(fill='x', padx=8)
        page.shell._button(left, 'USE SELECTED AS STATIC TEXT', self.unbind_source, small=True).pack(fill='x', padx=8, pady=3)
        for title, command in (('MOVE UP', lambda: self.reorder(-1)), ('MOVE DOWN', lambda: self.reorder(1)),
                               ('REMOVE SELECTED', self.remove)):
            page.shell._button(left, title, command, small=True).pack(fill='x', padx=8, pady=3)
        center = tk.Frame(body, bg=self.p.bg)
        center.pack(side='left', fill='both', expand=True)
        self.visual = CompoundCanvas(self, center)
        self.reading = tk.Label(center, bg=self.p.bg, fg=self.p.cyan, font=DATA, wraplength=480, justify='left')
        self.reading.pack(anchor='w', padx=8, pady=8)
        tk.Label(center, text='Drag to move · handles to resize · Shift-click or drag empty space to select\nArrows 1 PX · Shift 10 PX · Esc cancels gesture · styles edit the primary element\nCtrl+wheel zoom · wheel scroll · middle-drag pan · Ctrl+0 Fit',
                 wraplength=460, justify='left', bg=self.p.bg, fg=self.p.text3, font=DATA).pack(anchor='w', padx=8)
        right = tk.Frame(body, bg=self.p.surface)
        right.pack(side='right', fill='y', padx=(8, 0))
        outer, controls = scroll_list(right, self.p, height=490)
        outer.pack(fill='both', expand=True)
        next(child for child in outer.winfo_children() if isinstance(child, tk.Canvas)).configure(width=250)
        self.kind = tk.StringVar(value='READOUT')
        tk.OptionMenu(controls, self.kind, *LEAF_KINDS, command=self.set_kind).pack(fill='x', padx=8, pady=8)
        self.entries = {}
        for key, title in (('label', 'LABEL'), ('value', 'STATIC TEXT'), ('unit', 'UNIT'),
                           ('x', 'X'), ('y', 'Y'), ('w', 'WIDTH'), ('h', 'HEIGHT')):
            tk.Label(controls, text=title, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor='w', padx=12)
            entry = tk.Entry(controls, bg=self.p.void, fg=self.p.text1, insertbackground=self.p.text1,
                             disabledbackground=self.p.surface, disabledforeground=self.p.text3, relief='flat', font=DATA)
            entry.pack(fill='x', padx=12, pady=(0, 6), ipady=3)
            entry._designer_commit = lambda key=key: self.commit(key)
            entry.bind('<Return>', lambda event, key=key: self.commit(key))
            entry.bind('<FocusOut>', lambda event, key=key: self.commit(key))
            self.entries[key] = entry
        accents = tk.Frame(controls, bg=self.p.surface)
        accents.pack(fill='x', padx=8)
        for title, color in (('WHITE', '#e8ecef'), ('CYAN', '#7fe7ff'), ('AMBER', '#ffc857')):
            page.shell._button(accents, title, lambda color=color: self.accent(color), small=True).pack(side='left')
        self.style_controls = WidgetStyleControls(self, controls)
        self.status = tk.Label(self.window, bg=self.p.bg, fg=self.p.amber, font=DATA, wraplength=1000)
        self.status.pack(fill='x', padx=12, pady=6)
        actions = tk.Frame(self.window, bg=self.p.bg)
        actions.pack(fill='x', padx=12, pady=(0, 12))
        page.shell._button(actions, 'CANCEL', self.close).pack(side='right')
        page.shell._button(actions, 'APPLY', self.apply).pack(side='right', padx=8)
        self._redraw()
        self.timer = self.window.after(1000, self._tick)
        self.window.grab_set()

    def _can_edit(self):
        return bool(self.window.winfo_exists())

    def _selected_widget(self):
        return next((item for item in self.widgets if item['id'] == self.selected), None)

    def _select(self, _event=None):
        if self._loading:
            return
        rows = self.listbox.curselection()
        ids = {self.widgets[row]['id'] for row in rows}
        if ids != self.selection:
            self._commit_pending()
            active = self.listbox.index('active')
            self._choose(ids, self.widgets[active]['id'] if active in rows else None)
            self._redraw()

    def _choose(self, ids, primary=None):
        self.selection = set(ids) & {item['id'] for item in self.widgets}
        self.selected = primary if primary in self.selection else next(
            (item['id'] for item in reversed(self.widgets) if item['id'] in self.selection), None)

    def _commit_pending(self):
        pending = getattr(self.window.focus_get(), '_designer_commit', None)
        if pending:
            pending()

    def _history_shortcut(self, event, redo=False):
        if isinstance(self.window.focus_get(), (tk.Entry, tk.Text, tk.Spinbox)):
            return None
        self.redo() if redo else self.undo()
        return 'break'

    def undo(self):
        self._step_history()

    def redo(self):
        self._step_history(True)

    def _step_history(self, redo=False):
        if self.visual.drag:
            return
        self._commit_pending()
        state = self.history.step(redo)
        if state:
            widgets, selection, selected = state
            self.widgets[:] = widgets
            self._choose(selection, selected)
            self.canvas.focus_set()
            self._redraw()

    def _redraw(self):
        self._loading = True
        signature = tuple((item['id'], item['label'], item['kind']) for item in self.widgets)
        if signature != getattr(self, '_list_signature', None):
            self.listbox.delete(0, 'end')
            for widget in self.widgets:
                self.listbox.insert('end', f"{widget['label']} · {widget['kind']}")
            self._list_signature = signature
        self.listbox.selection_clear(0, 'end')
        for index, widget in enumerate(self.widgets):
            if widget['id'] in self.selection:
                self.listbox.selection_set(index)
            if widget['id'] == self.selected:
                self.listbox.activate(index)
                self.listbox.see(index)
        child = self._selected_widget()
        for key, entry in self.entries.items():
            self._put(entry, child.get(key, '') if child else '')
            entry.configure(state='disabled' if child is None or key == 'value' and child.get('source') else 'normal')
        if child:
            self.kind.set(child['kind'])
            self.style_controls.frame.pack(fill='x')
            self.style_controls.load(child)
        else:
            self.style_controls.frame.pack_forget()
        self._loading = False
        if not self.visual.drag:
            self.history.remember(self.widgets, self.selection, self.selected)
        self._refresh_live()

    def _refresh_live(self):
        feed = self.owner._sensor_feed
        library = getattr(self.shell, 'plugins', None)
        if feed is not None:
            refresh_compounds([self.draft], *feed,
                qualified=qualified_readings(library) if library is not None else None,
                network=self.owner._network_contexts, weather=self.owner._weather_snapshot)
        child = self._selected_widget()
        self.reading.configure(text=f"{child.get('plugin') or 'STATIC'} · {child.get('source') or 'TEXT'}\n{child.get('value', '')} {child.get('unit', '')}" if child else 'Add an element to begin.')
        self.visual.render()

    def _tick(self):
        self._refresh_live()  # Never reload entries during a sensor tick.
        self.timer = self.window.after(1000, self._tick)

    def _append(self, widget):
        if len(self.widgets) >= 32:
            self.status.configure(text='A compound can contain at most 32 elements.')
            return
        try:
            self.owner.default_controls.store().apply(widget)
        except (OSError, ValueError):
            pass
        width, height = self.draft['compound']['size']
        widget['w'], widget['h'] = min(width, widget['w']), min(height, widget['h'])
        slot = next(((x, y) for y in range(0, height - widget['h'] + 1, 8)
                     for x in range(0, width - widget['w'] + 1, 8)
                     if not any(x < child['x'] + child['w'] and x + widget['w'] > child['x'] and
                                y < child['y'] + child['h'] and y + widget['h'] > child['y'] for child in self.widgets)), None)
        widget['x'], widget['y'] = slot or (0, 0)
        widget['id'] = 'e-' + uuid.uuid4().hex[:12]
        self.widgets.append(widget)
        self._choose({widget['id']}, widget['id'])
        self._redraw()
        self.status.configure(text='' if slot else 'No free space remains. Adjust the element position or size to arrange it.')

    def add_source(self):
        binding = self.bindings.get(self.binding.get())
        if binding is None:
            return
        plugin, field = binding
        width, height = self.draft['compound']['size']
        field_w, field_h = self.owner._field_size(field, field.kind, None)
        self._append(dict(id='', kind=field.kind, label=field.label, value='—', unit=field.unit,
            source=field.source, plugin=plugin, x=0, y=0, w=min(width, field_w), h=min(height, field_h),
            accent=field.accent, refresh=field.refresh, caution=field.caution, critical=field.critical))

    def add_text(self):
        width, height = self.draft['compound']['size']
        self._append(dict(id='', kind='TEXT', label='Text', value='Text', unit='', source='', plugin='',
                          x=0, y=0, w=min(width, 160), h=min(height, 40), accent='#e8ecef'))

    def bind_source(self):
        child, binding = self._selected_widget(), self.bindings.get(self.binding.get())
        if child is None or binding is None:
            return
        plugin, field = binding
        for key in TRANSIENT:
            child.pop(key, None)
        child.update(plugin=plugin, source=field.source, unit=field.unit, value='—')
        child.pop('secondary_source', None)
        self._redraw()

    def unbind_source(self):
        child = self._selected_widget()
        if child is not None:
            literal = f"{child.get('value', '')} {child.get('unit', '')}".strip()
            child.update(source='', plugin='', kind='TEXT', value=literal, unit='')
            child.pop('secondary_source', None)
            for key in TRANSIENT:
                child.pop(key, None)
            self._redraw()

    def commit(self, key):
        child = self._selected_widget()
        if self._loading or child is None or key == 'value' and child.get('source'):
            return
        original = child.get(key, '')
        try:
            value = int(self.entries[key].get()) if key in ('x', 'y', 'w', 'h') else self.entries[key].get()
            child[key] = value
            clean_widgets([self.draft])
        except ValueError as exc:
            child[key] = original
            self._put(self.entries[key], original)
            self.status.configure(text=str(exc))
            return
        self.status.configure(text='')
        self._redraw()

    def set_kind(self, kind):
        child = self._selected_widget()
        if child is not None and kind in LEAF_KINDS:
            child['kind'] = kind
            self._redraw()

    def accent(self, color):
        child = self._selected_widget()
        if child is not None:
            child['accent'] = color
            self._redraw()

    def reorder(self, delta):
        index = next((i for i, child in enumerate(self.widgets) if child['id'] == self.selected), None)
        if index is not None and 0 <= index + delta < len(self.widgets):
            self.widgets[index], self.widgets[index + delta] = self.widgets[index + delta], self.widgets[index]
            self._redraw()

    def remove(self):
        if not self.selection:
            return
        self.visual.cancel()
        self.widgets[:] = [child for child in self.widgets if child['id'] not in self.selection]
        self._choose({self.widgets[0]['id']} if self.widgets else set())
        self._redraw()

    def apply(self):
        if self.visual.drag:
            self.visual.cancel()
        self._commit_pending()
        try:
            clean = clean_widgets([self.draft])[0]
        except ValueError as exc:
            self.status.configure(text=str(exc))
            return False
        if self.is_new:
            self.owner._insert_compound(clean, preserve_editor_id=True)
            self.close()
            return True
        parent = next((widget for widget in self.owner.widgets if widget['id'] == self.draft['id']), None)
        if parent is None:
            self.status.configure(text='This compound is no longer on the canvas.')
            return False
        parent['compound'] = clean['compound']
        if self.owner._sensor_feed is not None:
            self.owner.apply_sensor_values(*self.owner._sensor_feed, network=self.owner._network_contexts,
                                          weather=self.owner._weather_snapshot, redraw=False)
        self.owner._redraw()
        self.close()
        return True

    def close(self):
        self.visual.remember_pan()
        self.visual.flush_pan()
        self.visual.closed = True
        timer = getattr(self, 'timer', None)
        if timer:
            self.window.after_cancel(timer)
        self.window.grab_release()
        self.window.destroy()


class SavedWidgetBrowser:
    def __init__(self, page):
        self.page = page
        self.library = page.widget_library()
        self.entries = self.library.entries()
        self.window = tk.Toplevel(page.canvas.winfo_toplevel())
        self.window.title('Saved compound widgets')
        self.window.configure(bg=page.p.bg)
        self.window.transient(page.canvas.winfo_toplevel())
        tk.Label(self.window, text='Select a saved widget to add an independent copy.', bg=page.p.bg,
                 fg=page.p.text1, font=DATA).pack(padx=12, pady=12)
        list_frame = tk.Frame(self.window, bg=page.p.bg)
        list_frame.pack(fill='both', expand=True, padx=12)
        self.listbox = tk.Listbox(list_frame, width=48, height=12, bg=page.p.surface,
                                  fg=page.p.text1, selectbackground=page.p.raised, font=DATA)
        self.listbox.pack(side='left', fill='both', expand=True)
        scrollbar = StudioScrollbar(list_frame, page.p, command=self.listbox.yview)
        scrollbar.pack(side='right', fill='y')
        self.listbox.configure(yscrollcommand=scrollbar.set)
        for entry in self.entries:
            self.listbox.insert('end', entry.name)
        if self.entries:
            self.listbox.selection_set(0)
        tk.Label(self.window, text=f'{len(self.library.errors)} unreadable file(s) skipped.' if self.library.errors else
                 ('No saved widgets yet. Save a compound from Inspector > Data.' if not self.entries else ''),
                 bg=page.p.bg, fg=page.p.amber, font=DATA).pack(padx=12, pady=6)
        page.shell._button(self.window, 'ADD WIDGET', self.add).pack(fill='x', padx=12, pady=8)
        page.shell._button(self.window, 'CANCEL', self.close).pack(fill='x', padx=12, pady=(0, 12))
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.window.grab_set()

    def add(self):
        selected = self.listbox.curselection()
        if not selected:
            return
        try:
            _name, widget = self.library.read(self.entries[selected[0]])
            self.page._insert_compound(widget)
        except (ValueError, OSError) as exc:
            messagebox.showerror('Could not load widget', str(exc), parent=self.window)
            return
        self.close()

    def close(self):
        self.window.grab_release()
        self.window.destroy()
