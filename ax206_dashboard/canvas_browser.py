"""Select a canvas or template and inspect its rendered preview before loading."""

import tkinter as tk
from ax206_dashboard.scrollbar import StudioScrollbar
from PIL import Image, ImageTk

from ax206_dashboard.render import frame_image, layout_image, render_dashboard

DATA = ('Share Tech Mono', 10)
NAV = ('Rajdhani', 12, 'bold')


class CanvasBrowser:
    def __init__(self, page, templates=False):
        self.page = page
        self.library = page.canvas_library()
        self.templates = templates
        self.entry = self.document = None
        p = page.p
        self.window = top = tk.Toplevel(page.canvas.winfo_toplevel())
        top.title('Templates' if templates else 'Load canvas')
        top.configure(bg=p.bg)
        top.transient(page.canvas.winfo_toplevel())
        top.minsize(820, 490)
        top.protocol('WM_DELETE_WINDOW', self.close)
        tk.Label(top, text='TEMPLATES' if templates else 'SAVED CANVASES', bg=p.bg, fg=p.text1, font=NAV).pack(anchor='w', padx=16, pady=(16, 4))
        tk.Label(top, text='Choose a starting point. Use Template opens an editable copy.' if templates else str(self.library.saved),
                 bg=p.bg, fg=p.text3, font=DATA, wraplength=780, justify='left').pack(anchor='w', padx=16, pady=(0, 12))
        body = tk.Frame(top, bg=p.bg)
        body.pack(fill='both', expand=True, padx=16)
        names = tk.Frame(body, bg=p.bg)
        names.pack(side='left', fill='both', expand=True, padx=(0, 16))
        self.listbox = tk.Listbox(names, bg=p.surface, fg=p.text1, selectbackground=p.raised,
                                 selectforeground=p.cyan, font=DATA, exportselection=False, width=25)
        self.listbox.pack(side='left', fill='both', expand=True)
        scroll = StudioScrollbar(names, p, command=self.listbox.yview)
        scroll.pack(side='right', fill='y')
        self.listbox.configure(yscrollcommand=scroll.set)
        preview = tk.Frame(body, bg=p.bg)
        preview.pack(side='left', fill='y')
        self.caption = tk.Label(preview, bg=p.bg, fg=p.text1, font=NAV, text='Select a canvas', wraplength=480, justify='left')
        self.caption.pack(anchor='w', pady=(0, 8))
        self.blank = ImageTk.PhotoImage(Image.new('RGB', (480, 320), '#07080a'), master=top)
        self.preview = tk.Label(preview, image=self.blank, width=480, height=320, bg=p.void)
        self.preview.pack()
        tk.Label(preview, text='480 × 320 · SAVED / SAMPLE VALUES · LIVE DATA RESUMES AFTER LOAD',
                 bg=p.bg, fg=p.text3, font=('Share Tech Mono', 8)).pack(anchor='w', pady=8)
        self.note = tk.Label(top, bg=p.bg, fg=p.amber, font=DATA, anchor='w', wraplength=780)
        self.note.pack(fill='x', padx=16, pady=8)
        actions = tk.Frame(top, bg=p.bg)
        actions.pack(fill='x', padx=16, pady=(0, 16))
        page.shell._button(actions, 'CANCEL', self.close).pack(side='right')
        self.load_button = page.shell._button(actions, 'USE TEMPLATE' if templates else 'LOAD CANVAS', self.load)
        self.load_button.pack(side='right', padx=8)
        self.load_button.configure(state='disabled')
        self.entries = self.library.entries(templates)
        for entry in self.entries:
            self.listbox.insert('end', entry.name)
        self.note.configure(text=f'{len(self.library.errors)} unreadable file(s) skipped.' if self.library.errors else
                            ('No saved canvases yet. Save your current canvas first.' if not self.entries else ''))
        self.listbox.bind('<<ListboxSelect>>', self.select)
        if self.entries:
            self.listbox.selection_set(0)
            self.select()
        top.grab_set()

    def select(self, _event=None):
        selection = self.listbox.curselection()
        self.entry = self.document = None
        self.load_button.configure(state='disabled')
        if not selection:
            return
        entry = self.entries[selection[0]]
        try:
            document = self.library.read(entry)
            image = (frame_image(render_dashboard(document['widgets'], 480, 320), 480, 320)
                     if document['size'] == [480, 320] else layout_image(document['widgets'], document['size'], (480, 320)))
            photo = ImageTk.PhotoImage(image, master=self.preview)
        except (OSError, ValueError, TypeError) as exc:
            self.preview.configure(image=self.blank)
            self.note.configure(text=f'Cannot preview canvas: {exc}')
            return
        self.photo = photo
        self.preview.configure(image=photo, width=480, height=320)
        self.caption.configure(text=f'{entry.name} · {len(document["widgets"])} WIDGETS' + (' · TEMPLATE' if entry.template else ''))
        self.entry, self.document = entry, document
        self.load_button.configure(state='normal')

    def load(self):
        if self.document is not None and self.page.load_canvas(self.entry, self.document):
            self.close()
        elif self.window.winfo_exists():
            self.window.grab_set()

    def close(self):
        self.window.grab_release()
        self.window.destroy()
