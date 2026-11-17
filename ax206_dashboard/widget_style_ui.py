"""Inspector presentation controls; layout state stays in the widget model."""

from copy import deepcopy
import tkinter as tk
from tkinter import messagebox

from ax206_dashboard.settings_ui import CheckRow
from ax206_dashboard.styled_art import default_padding, label_visible
from ax206_dashboard.widget_style import ELEMENT_NAMES, SIDES, LAYOUT_OPTIONS, WidgetDefaults, clean_style, element_ids, autofit

DATA = ('Share Tech Mono', 9)
MODES = {'AUTO': None, 'PX': 'px', '% HEIGHT': 'percent'}


class WidgetStyleControls:
    def __init__(self, page, parent):
        self.page, self.p = page, page.p
        self.frame = tk.Frame(parent, bg=self.p.surface)
        self.frame.pack(fill='x')
        self._heading(self.frame, 'CONTENT ALIGNMENT')
        self.alignment_vars = {}
        for key, title in (('align', 'ALIGN'), ('valign', 'V ALIGN'), ('label_position', 'LABEL POSITION')):
            self._caption(self.frame, title).pack(anchor='w', padx=12, pady=(6, 0))
            variable = tk.StringVar(value='DEFAULT')
            menu = tk.OptionMenu(self.frame, variable, 'DEFAULT', *(value.upper() for value in LAYOUT_OPTIONS[key]),
                                 command=lambda _value, key=key: self._alignment(key))
            menu.configure(bg=self.p.void, fg=self.p.text1, highlightthickness=0, font=DATA)
            menu.pack(fill='x', padx=12, pady=2)
            self.alignment_vars[key] = variable
        self.show_label = tk.BooleanVar()
        self.label_row = CheckRow(self.frame, self.p, self.show_label, 'SHOW LABEL', self._visibility)
        self.label_row.pack(fill='x', padx=12, pady=4)
        self._heading(self.frame, 'INTERIOR PADDING · PX')
        self.linked = tk.BooleanVar(value=True)
        self.link_row = CheckRow(self.frame, self.p, self.linked, 'LINK ALL SIDES', lambda: None)
        self.link_row.pack(fill='x', padx=12)
        self.padding = {}
        for side in SIDES:
            row = tk.Frame(self.frame, bg=self.p.surface)
            row.pack(fill='x', padx=12, pady=2)
            self._caption(row, side.upper()).pack(side='left')
            entry = self._entry(row, lambda side=side: self._padding(side))
            entry.pack(side='right')
            self.padding[side] = entry
        self._heading(self.frame, 'TEXT SIZES')
        self._caption(self.frame, 'AUTOFIT CAN SHRINK TEXT · PX IS FIXED WHEN OFF · % USES CONTENT HEIGHT', wraplength=225, justify='left').pack(anchor='w', padx=12)
        self.elements = {}
        self.element_captions = {}
        self.element_alignment_vars = {}
        self.autofit_vars = {}
        self.autofit_rows = {}
        for ident, name in ELEMENT_NAMES.items():
            row = tk.Frame(self.frame, bg=self.p.surface)
            self.element_captions[ident] = self._caption(row, name.upper())
            self.element_captions[ident].pack(anchor='w')
            tools = tk.Frame(row, bg=self.p.surface)
            tools.pack(fill='x')
            mode = tk.StringVar(value='AUTO')
            menu = tk.OptionMenu(tools, mode, *MODES, command=lambda _value, ident=ident: self._font_mode(ident))
            menu.configure(bg=self.p.void, fg=self.p.text1, highlightthickness=0, font=DATA)
            menu.pack(side='left')
            entry = self._entry(tools, lambda ident=ident: self._font(ident))
            entry.pack(side='right')
            self.elements[ident] = (row, mode, entry)
            fit = tk.BooleanVar(value=True)
            control = CheckRow(row, self.p, fit, 'AUTOFIT', lambda ident=ident: self._autofit(ident))
            control.pack(fill='x', pady=(2, 0))
            self.autofit_vars[ident] = fit
            self.autofit_rows[ident] = control
            self.element_alignment_vars[ident] = {}
            for axis, title in (('align', 'ALIGN'), ('valign', 'V ALIGN')):
                variable = tk.StringVar(value='INHERIT')
                self.element_alignment_vars[ident][axis] = variable
                if axis == 'align' and ident in ('unit', 'secondary_unit'):
                    continue  # Units move horizontally with their value run.
                line = tk.Frame(row, bg=self.p.surface)
                line.pack(fill='x', pady=(2, 0))
                self._caption(line, title).pack(side='left')
                menu = tk.OptionMenu(line, variable, 'INHERIT', *(value.upper() for value in LAYOUT_OPTIONS[axis]),
                    command=lambda _value, ident=ident, axis=axis: self._element_alignment(ident, axis))
                menu.configure(width=9, bg=self.p.void, fg=self.p.text1, highlightthickness=0, font=DATA)
                menu.pack(side='right')
        page.shell._button(self.frame, 'RESET WIDGET STYLING', self._reset, small=True).pack(fill='x', padx=12, pady=10)

    def _caption(self, parent, text, **options):
        return tk.Label(parent, text=text, bg=self.p.surface, fg=self.p.text3, font=DATA, **options)

    def _heading(self, parent, text):
        self._caption(parent, text).pack(anchor='w', padx=12, pady=(12, 4))

    def _entry(self, parent, command):
        entry = tk.Entry(parent, width=7, bg=self.p.void, fg=self.p.text1,
                         insertbackground=self.p.text1, disabledbackground=self.p.void,
                         disabledforeground=self.p.text3, relief='flat', font=DATA)
        entry._designer_commit = command
        entry.bind('<Return>', lambda _event: command())
        entry.bind('<FocusOut>', lambda _event: command())
        return entry

    def _widget(self):
        return None if self.page._loading or not self.page._can_edit() else self.page._selected_widget()

    def _change(self, update):
        widget = self._widget()
        if widget is None:
            return
        style = deepcopy(widget.get('style', {'version': 1}))
        update(style)
        widget['style'] = clean_style(style)
        self.page._redraw()

    def _visibility(self):
        self._change(lambda style: style.setdefault('elements', {}).setdefault('label', {}).update(visible=self.show_label.get()))

    def _alignment(self, key):
        value = self.alignment_vars[key].get()
        def update(style):
            if value == 'DEFAULT':
                style.pop(key, None)
            else:
                style[key] = value.lower()
        self._change(update)

    def _element_alignment(self, ident, axis):
        widget = self._widget()
        if widget is None:
            return
        value = self.element_alignment_vars[ident][axis].get()
        if value == 'INHERIT' and axis not in widget.get('style', {}).get('elements', {}).get(ident, {}):
            return
        def update(style):
            element = style.setdefault('elements', {}).setdefault(ident, {})
            if value == 'INHERIT':
                element.pop(axis, None)
            else:
                element[axis] = value.lower()
        self._change(update)

    def _padding(self, side):
        widget = self._widget()
        if widget is None:
            return
        try:
            value = int(self.padding[side].get())
            if not 0 <= value <= 4096:
                raise ValueError()
        except ValueError:
            self.load(widget)
            return
        sides = SIDES if self.linked.get() else (side,)
        current = widget.get('style', {}).get('padding', default_padding(widget))
        if all(current[key] == value for key in sides):
            return
        def update(style):
            padding = style.setdefault('padding', default_padding(widget))
            for key in sides:
                padding[key] = value
        self._change(update)

    def _font_mode(self, ident):
        if self._widget() is None:
            return
        _row, mode, entry = self.elements[ident]
        if mode.get() != 'AUTO' and not entry.get():
            self.page._put(entry, 16 if mode.get() == 'PX' else 20)
        self._font(ident, selecting=True)

    def _autofit(self, ident):
        enabled = self.autofit_vars[ident].get()
        def update(style):
            element = style.setdefault('elements', {}).setdefault(ident, {})
            element['autofit'] = enabled
            if not enabled and 'font' not in element:
                element['font'] = {'mode': 'px', 'size': 16}
        self._change(update)

    def _font(self, ident, selecting=False):
        widget = self._widget()
        if widget is None:
            return
        _row, mode, entry = self.elements[ident]
        if mode.get() == 'AUTO':
            if not selecting and 'font' not in widget.get('style', {}).get('elements', {}).get(ident, {}):
                return
            def reset(style):
                element = style.setdefault('elements', {}).setdefault(ident, {})
                element.pop('font', None)
                element['autofit'] = True
            self._change(reset)
            return
        try:
            size = int(entry.get())
            if not 1 <= size <= 256:
                raise ValueError()
        except ValueError:
            self.load(widget)
            return
        def update(style):
            element = style.setdefault('elements', {}).setdefault(ident, {})
            if selecting and 'font' not in element:
                element['autofit'] = False
            element['font'] = {'mode': MODES[mode.get()], 'size': size}
        self._change(update)

    def _reset(self):
        widget = self._widget()
        if widget is not None:
            widget.pop('style', None)
            self.page._redraw()

    def load(self, widget):
        style = widget.get('style', {})
        for key, variable in self.alignment_vars.items():
            variable.set(style[key].upper() if key in style else 'DEFAULT')
        self.show_label.set(label_visible(widget))
        self.label_row.apply_palette(self.page.p)
        padding = style.get('padding', default_padding(widget))
        self.linked.set(len(set(padding.values())) == 1)
        self.link_row.apply_palette(self.page.p)
        for side, entry in self.padding.items():
            self.page._put(entry, padding[side])
        available = element_ids(widget)
        for ident, (row, mode, entry) in self.elements.items():
            paired = widget['kind'] == 'SPARKLINE' and widget.get('secondary_source')
            names = {'value': 'IN VALUE', 'secondary_value': 'OUT VALUE', 'unit': 'IN UNIT', 'secondary_unit': 'OUT UNIT'}
            self.element_captions[ident].configure(text=names.get(ident, ELEMENT_NAMES[ident].upper()) if paired else ELEMENT_NAMES[ident].upper())
            for axis, variable in self.element_alignment_vars[ident].items():
                override = style.get('elements', {}).get(ident, {}).get(axis)
                variable.set(override.upper() if override is not None else 'INHERIT')
            if ident in available:
                row.pack(fill='x', padx=12, pady=3, before=self.frame.winfo_children()[-1])
            else:
                row.pack_forget()
            font = style.get('elements', {}).get(ident, {}).get('font')
            enabled = autofit(style, ident)
            self.autofit_vars[ident].set(enabled)
            self.autofit_rows[ident].apply_palette(self.page.p)
            if font is None and not enabled:
                font = {'mode': 'px', 'size': 16}
            mode.set('AUTO' if font is None else 'PX' if font['mode'] == 'px' else '% HEIGHT')
            self.page._put(entry, '' if font is None else font['size'])
            entry.configure(state='disabled' if font is None else 'normal',
                            disabledbackground=self.page.p.void, disabledforeground=self.page.p.text3)


class WidgetDefaultControls:
    def __init__(self, page, parent):
        self.page, self.p = page, page.p
        frame = tk.Frame(parent, bg=self.p.surface)
        frame.pack(fill='x', pady=10)
        self.title = tk.Label(frame, bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.title.pack(anchor='w', padx=12)
        self.entries = {}
        for key, name in (('w', 'DEFAULT WIDTH'), ('h', 'DEFAULT HEIGHT')):
            tk.Label(frame, text=name, bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor='w', padx=12, pady=(6, 0))
            entry = tk.Entry(frame, bg=self.p.void, fg=self.p.text1, insertbackground=self.p.text1, relief='flat', font=DATA)
            entry.pack(fill='x', padx=12, ipady=3)
            self.entries[key] = entry
        self.note = tk.Label(frame, text='For new widgets only. Save also includes this widget’s text styles and padding.',
                             wraplength=220, justify='left', bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.note.pack(anchor='w', padx=12, pady=6)
        page.shell._button(frame, 'SAVE SIZE + STYLE DEFAULTS', self.save, small=True).pack(fill='x', padx=12, pady=3)
        page.shell._button(frame, 'RESTORE FACTORY DEFAULTS', self.reset, small=True).pack(fill='x', padx=12, pady=3)
        self.status = tk.Label(frame, wraplength=220, justify='left', bg=self.p.surface, fg=self.p.text3, font=DATA)
        self.status.pack(anchor='w', padx=12, pady=6)
        self._loaded = None

    def store(self):
        return WidgetDefaults(self.page.canvas_library().saved.parent)

    def load(self, widget):
        key = (self.store().path, widget['id'], widget['kind'])
        if key == self._loaded:
            return  # Keep unfinished default dimension entries intact.
        self._loaded = key
        self.title.configure(text=f"NEW {widget['kind']} DEFAULTS")
        try:
            preset = self.store().load().get(widget['kind'])
            self.status.configure(text='Custom defaults saved.' if preset else 'Factory defaults active.')
        except (OSError, ValueError) as exc:
            preset = None
            self.status.configure(text=f'Could not load defaults: {exc}')
        for name, entry in self.entries.items():
            self.page._put(entry, (preset or widget)[name])

    def save(self):
        widget = self.page._selected_widget()
        if widget is None or not self.page._can_edit():
            return
        try:
            preset = {key: int(entry.get()) for key, entry in self.entries.items()}
            if 'style' in widget:
                preset['style'] = widget['style']
            self.store().save(widget['kind'], preset)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Could not save widget defaults', str(exc), parent=self.page.canvas.winfo_toplevel())
            return
        self.status.configure(text=f"Saved defaults for new {widget['kind']} widgets.")

    def reset(self):
        widget = self.page._selected_widget()
        if widget is None or not self.page._can_edit():
            return
        try:
            self.store().save(widget['kind'])
        except (OSError, ValueError) as exc:
            messagebox.showerror('Could not reset widget defaults', str(exc), parent=self.page.canvas.winfo_toplevel())
            return
        self._loaded = None
        self.load(widget)
