"""Scrollable native Tk sensor lists for catalogs of any size."""

import tkinter as tk
from ax206_dashboard.scrollbar import StudioScrollbar


def scroll_list(parent, palette, *, height=300):
    colour = palette.surface
    outer = tk.Frame(parent, bg=colour)
    canvas = tk.Canvas(outer, height=height, bg=colour, highlightthickness=0)
    bar = StudioScrollbar(outer, palette, orient='vertical', command=canvas.yview)
    bar.pack(side='right', fill='y')
    canvas.pack(side='left', fill='both', expand=True)
    canvas.configure(yscrollcommand=bar.set)
    inner = tk.Frame(canvas, bg=colour)
    window = canvas.create_window(0, 0, window=inner, anchor='nw')
    inner.bind('<Configure>', lambda event: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>', lambda event: canvas.itemconfigure(window, width=event.width))
    def wheel(event):
        if canvas.winfo_exists() and canvas.winfo_viewable():
            x, y = canvas.winfo_pointerxy()
            if canvas.winfo_rootx() <= x < canvas.winfo_rootx() + canvas.winfo_width() and canvas.winfo_rooty() <= y < canvas.winfo_rooty() + canvas.winfo_height():
                canvas.yview_scroll(-int(event.delta / 120), 'units')
    outer.bind_all('<MouseWheel>', wheel, add='+')
    return outer, inner
