"""Country/city selection for the Weather API source; network work never uses Tk."""

import json
from pathlib import Path
import queue
import threading
import tkinter as tk
import webbrowser

from ax206_dashboard.settings_ui import CheckRow
from ax206_dashboard.weather import WeatherClient

DATA = ('Share Tech Mono', 9)


class WeatherPanel(tk.Frame):
    def __init__(self, parent, page, client=None):
        self.page = page
        self.p = page.p
        super().__init__(parent, bg=self.p.surface)
        self.client = client or WeatherClient()
        self.results = []
        self.queue = queue.SimpleQueue()
        self.busy = False
        countries = json.loads(Path(__file__).with_name('countries.json').read_text(encoding='utf-8'))
        self.country_codes = {'All countries': ''}
        self.country_codes.update({f'{name} ({code})': code for code, name in sorted(countries.items(), key=lambda item: item[1])})
        self.automatic = tk.BooleanVar(value=page.library.weather['automatic'])
        self.auto_row = CheckRow(self, self.p, self.automatic, 'DETECT LOCATION AUTOMATICALLY', self._automatic)
        self.auto_row.pack(fill='x', pady=(0, 6))
        self.current = tk.Label(self, bg=self.p.surface, fg=self.p.cyan, font=DATA, anchor='w', justify='left', wraplength=440)
        self.current.pack(fill='x')
        hint = tk.Label(self, text='Approximate location from public IP. Choose a result below to override.',
                        bg=self.p.surface, fg=self.p.text3, font=DATA, wraplength=440, justify='left')
        hint.pack(fill='x', pady=(2, 6))
        self.country = tk.StringVar(value='All countries')
        location = page.library.weather.get('location') or {}
        self.country.set(next((name for name, code in self.country_codes.items() if code == location.get('country_code')), 'All countries'))
        tk.Label(self, text='COUNTRY', bg=self.p.surface, fg=self.p.text3, font=DATA).pack(anchor='w')
        self.country_menu = tk.OptionMenu(self, self.country, *self.country_codes)
        self.country_menu.configure(bg=self.p.void, fg=self.p.text1, activebackground=self.p.raised,
                                    activeforeground=self.p.text1, font=DATA, highlightthickness=1,
                                    highlightbackground=self.p.line, relief='flat', anchor='w')
        self.country_menu['menu'].configure(bg=self.p.void, fg=self.p.text1, activebackground=self.p.raised,
                                             activeforeground=self.p.cyan, font=DATA)
        self.country_menu.pack(fill='x', pady=(2, 6))
        row = tk.Frame(self, bg=self.p.surface)
        row.pack(fill='x')
        self.search_button = page.shell._button(row, 'SEARCH', self.search, small=True)
        self.search_button.pack(side='right', padx=(6, 0))
        self.query = tk.Entry(row, bg=self.p.void, fg=self.p.text1, insertbackground=self.p.text1, font=DATA, relief='flat')
        self.query.pack(side='left', fill='x', expand=True, ipady=4)
        self.query.insert(0, location.get('name', ''))
        self.query.bind('<Return>', lambda event: self.search())
        self.matches = tk.Listbox(self, height=4, font=DATA, bg=self.p.void, fg=self.p.text1,
                                  selectbackground=self.p.raised, selectforeground=self.p.cyan, exportselection=False)
        self.matches.pack(fill='x', pady=6)
        self.matches.bind('<Double-Button-1>', lambda event: self.use_selected())
        self.matches.bind('<Return>', lambda event: self.use_selected())
        actions = tk.Frame(self, bg=self.p.surface)
        actions.pack(fill='x')
        self.use_button = page.shell._button(actions, 'USE SELECTED LOCATION', self.use_selected, small=True)
        self.use_button.pack(side='left')
        self.use_button.configure(state='disabled')
        self.detect_button = page.shell._button(actions, 'DETECT NOW', self.detect, small=True)
        self.detect_button.pack(side='left', padx=6)
        self.note = tk.Label(self, bg=self.p.surface, fg=self.p.text3, font=DATA, anchor='w', justify='left', wraplength=440)
        self.note.pack(fill='x', pady=(4, 0))
        attribution = tk.Label(self, text='Weather: Open-Meteo · Locations: GeoNames (CC BY 4.0)\nIP: ipwho.is · Free weather: non-commercial use. No API key.',
                               bg=self.p.surface, fg=self.p.text3, font=DATA, justify='left', anchor='w', cursor='hand2')
        attribution.pack(fill='x', pady=(6, 0))
        attribution.bind('<Button-1>', lambda event: webbrowser.open('https://open-meteo.com/'))
        self.bind('<Configure>', lambda event: [label.configure(wraplength=max(1, event.width))
                                                for label in (self.current, hint, self.note, attribution)])
        self._after = self.after(100, self._poll)
        self.bind('<Destroy>', self._destroyed, add='+')
        self.refresh()

    def refresh(self):
        config = self.page.library.weather
        state = self.page._weather_state or {}
        location = state.get('location') or config.get('location') or {}
        self.automatic.set(config['automatic'])
        self.auto_row.apply_palette(self.p)
        self.current.configure(text=', '.join(filter(None, (location.get('name'), location.get('admin1'), location.get('country')))) or 'Location not set')
        if not self.busy:
            status = state.get('status', 'CONNECTING')
            note = state.get('error') or (f"Updated {state['updated']} · refreshes every 10 minutes" if state.get('updated') else status)
            self.note.configure(text=note)

    def _automatic(self):
        self._save(automatic=self.automatic.get())

    def detect(self):
        self._save(automatic=True, revision=self.page.library.weather['revision'] + 1)

    def _save(self, **changes):
        error = self.page.library.set_weather(**changes)
        if error:
            self.note.configure(text=error)
            return
        self.page.weather_changed()
        self.refresh()

    def search(self):
        if self.busy:
            return
        query, code = self.query.get().strip(), self.country_codes.get(self.country.get(), '')
        if len(query) < 2:
            self.note.configure(text='Enter a city or postal code (at least two characters).')
            return
        self.busy = True
        self.search_button.configure(state='disabled')
        self.use_button.configure(state='disabled')
        self.note.configure(text='Searching locations…')
        self.results = []
        self.matches.delete(0, 'end')
        def work():
            try:
                result, error = self.client.search(query, code), ''
            except Exception as exc:
                result, error = [], str(exc)
            self.queue.put((query, code, result, error))
        threading.Thread(target=work, daemon=True, name='weather-location-search').start()

    def _poll(self):
        while not self.queue.empty():
            query, code, results, error = self.queue.get()
            self.busy = False
            self.search_button.configure(state='normal')
            if query != self.query.get().strip() or code != self.country_codes.get(self.country.get(), ''):
                self.note.configure(text='Search changed. Search again for the new location.')
                continue
            self.results = results
            for item in results:
                self.matches.insert('end', ', '.join(filter(None, (item['name'], item.get('admin1'), item['country']))))
            if results:
                self.matches.selection_set(0)
                self.use_button.configure(state='normal')
            self.note.configure(text=error or f'{len(results)} locations found. Select one and click Use Selected Location.')
        self._after = self.after(100, self._poll)

    def use_selected(self):
        indexes = self.matches.curselection()
        if indexes and indexes[0] < len(self.results):
            self._save(automatic=False, location=self.results[indexes[0]])

    def _destroyed(self, event):
        if event.widget is self:
            self.after_cancel(self._after)
