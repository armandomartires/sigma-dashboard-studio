"""Palette-driven scrollbars with square Studio chrome and ttk interactions."""

from tkinter import ttk


class StudioScrollbar(ttk.Scrollbar):
    def __init__(self, parent, palette, *, orient='vertical', command=None):
        self.orientation = orient
        super().__init__(parent, orient=orient, command=command, takefocus=True)
        self.set_palette(palette)
        directions = (('Up', -1), ('Down', 1)) if orient == 'vertical' else (('Left', -1), ('Right', 1))
        for key, amount in directions:
            self.bind('<' + key + '>', lambda event, amount=amount: self._send('scroll', amount, 'units'))
        self.bind('<Prior>', lambda event: self._send('scroll', -1, 'pages'))
        self.bind('<Next>', lambda event: self._send('scroll', 1, 'pages'))
        self.bind('<Home>', lambda event: self._send('moveto', 0))
        self.bind('<End>', lambda event: self._send('moveto', 1))
        self.bind('<MouseWheel>', lambda event: self._send('scroll', -int(event.delta / 120), 'units'))

    def _send(self, *args):
        if self.instate(['disabled']):
            return 'break'
        command = self.cget('command')
        if command:
            self.tk.call(*self.tk.splitlist(command), *args)
        return 'break'

    def set_palette(self, palette):
        self.p = palette
        style = ttk.Style(self)
        axis = 'Vertical' if self.orientation == 'vertical' else 'Horizontal'
        prefix = 'Studio.' + axis + '.Scrollbar.'
        # Clone only scrollbar elements; leave the application's ttk theme alone.
        elements = set(style.element_names())
        for part in ('trough', 'thumb', 'uparrow', 'downarrow', 'leftarrow', 'rightarrow'):
            if prefix + part not in elements:
                style.element_create(prefix + part, 'from', 'clam', axis + '.Scrollbar.' + part)
        first, last = ('uparrow', 'downarrow') if axis == 'Vertical' else ('leftarrow', 'rightarrow')
        side_first, side_last = ('top', 'bottom') if axis == 'Vertical' else ('left', 'right')
        name = f'Studio.{palette.name}.{axis}.TScrollbar'
        style.layout(name, [(prefix + 'trough', {'sticky': 'nswe', 'children': [
            (prefix + first, {'side': side_first, 'sticky': 'nswe'}),
            (prefix + last, {'side': side_last, 'sticky': 'nswe'}),
            (prefix + 'thumb', {'expand': True, 'sticky': 'nswe'}),
        ]})])
        style.configure(name, troughcolor=palette.void, background=palette.line_strong,
                        bordercolor=palette.line, lightcolor=palette.line, darkcolor=palette.line,
                        arrowcolor=palette.text2, arrowsize=12, borderwidth=1, relief='flat')
        style.map(name,
                  background=[('disabled', palette.line), ('pressed', palette.cyan), ('active', palette.text3)],
                  arrowcolor=[('disabled', palette.line), ('pressed', palette.cyan), ('active', palette.cyan)],
                  bordercolor=[('focus', palette.cyan)],
                  lightcolor=[('focus', palette.cyan)], darkcolor=[('focus', palette.cyan)])
        self.configure(style=name)
