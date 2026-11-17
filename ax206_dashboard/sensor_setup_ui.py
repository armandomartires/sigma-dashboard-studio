"""Hardware setup stays responsive while Windows handles UAC authorization."""

import queue
import threading
import time
import tkinter as tk

from ax206_dashboard.sensor_setup import READER, driver_installed, install_driver


class SensorStartup:
    """One nonblocking availability/activation attempt per Studio launch."""
    def __init__(self, page):
        self.page = page
        self.started = False
        self.finished = False
        self.results = queue.SimpleQueue()

    def start(self):
        if self.started or not self.page.parent.winfo_exists():
            return
        controller = getattr(self.page.shell, 'live_dashboards', None)
        if not callable(getattr(controller, 'enable_hardware', None)):
            return
        self.started = True
        library = getattr(self.page, 'library', None)
        if library is not None and not library.view('system-monitor').enabled:
            self.finished = True
            return
        self.page.hardware_button.configure(state='disabled')
        self.page.notice.configure(text='Checking hardware sensor availability…', fg=self.page.p.text3)
        def work():
            try:
                reader = getattr(controller, 'sensor_reader', None)
                if reader is not None and reader.latest() is not None:
                    message, colour = 'Hardware sensor reader is already active.', 'cyan'
                elif not driver_installed():
                    message, colour = 'Hardware sensor driver is not installed. Use Enable Hardware Sensors to set it up.', 'text3'
                elif not READER.is_file():
                    message, colour = 'The bundled hardware sensor reader is unavailable.', 'amber'
                else:
                    controller.enable_hardware()
                    message, colour = 'Hardware sensor reader started automatically. Available readings will refresh.', 'cyan'
                self.results.put((message, colour))
            except Exception as exc:
                self.results.put((f'Automatic sensor activation: {exc} Use Enable Hardware Sensors to retry.', 'amber'))
        threading.Thread(target=work, daemon=True).start()
        self.poll()

    def poll(self):
        if self.finished:
            return
        try:
            if not self.page.parent.winfo_exists():
                return
        except tk.TclError:
            return
        if not self.results.empty():
            message, colour = self.results.get()
            self.page.notice.configure(text=message, fg=getattr(self.page.p, colour))
            self.page.hardware_button.configure(state='normal')
            self.finished = True
            return
        self.page.parent.after(100, self.poll)


class SensorSetupDialog:
    def __init__(self, page):
        self.page = page
        self.results = queue.SimpleQueue()
        self.busy = False
        self.message = ''
        self.refresh_at = 0
        self.window = top = tk.Toplevel(page.parent.winfo_toplevel())
        top.title('Enable hardware sensors')
        top.configure(bg=page.p.bg)
        top.transient(page.parent.winfo_toplevel())
        top.minsize(600, 330)
        tk.Label(top, text='HARDWARE SENSORS', bg=page.p.bg, fg=page.p.text1,
                 font=('Rajdhani', 14, 'bold')).pack(anchor='w', padx=20, pady=(20, 10))
        tk.Label(top, text='CPU temperature and motherboard fans need low-level hardware access. '
                 'Enable installs the bundled official PawnIO driver if missing, then starts a dedicated sensor reader. '
                 'Windows may ask for administrator authorization. Studio stays open with its existing permissions.\n\n'
                 'PSU fan readings require a supported telemetry-capable PSU and its data connection. '
                 'No fan speeds or hardware settings are changed.',
                 bg=page.p.bg, fg=page.p.text2, wraplength=560, justify='left',
                 font=('Share Tech Mono', 10)).pack(anchor='w', padx=20)
        self.status = tk.Label(top, bg=page.p.bg, fg=page.p.amber, wraplength=560,
                               justify='left', font=('Share Tech Mono', 10))
        self.status.pack(fill='x', padx=20, pady=16)
        row = tk.Frame(top, bg=page.p.bg)
        row.pack(fill='x', padx=20, pady=(0, 20))
        self.enable = page.shell._button(row, 'ENABLE HARDWARE SENSORS', self.start)
        self.enable.pack(side='left')
        page.shell._button(row, 'CLOSE', top.destroy).pack(side='right')
        self.refresh()
        self.window.after(100, self.poll)

    def refresh(self, note=''):
        try:
            if note:
                self.message = note
            installed = driver_installed()
            reader = getattr(getattr(self.page.shell, 'live_dashboards', None), 'sensor_reader', None)
            active = reader is not None and reader.latest() is not None
            text = 'PawnIO: ' + ('installed' if installed else 'not installed')
            text += '\nSensor access: ' + ('administrator reader connected' if active else 'limited; click Enable')
            if reader is not None and reader.error:
                text += '\n' + reader.error
            if active:
                rows = reader.latest() or []
                fans = [r for r in rows if r.get('SensorType') == 'Fan' and r.get('Value') is not None]
                cpu = [r for r in rows if r.get('HardwareType') == 'Cpu' and r.get('SensorType') == 'Temperature' and (r.get('Value') or 0) > 0]
                text += f'\nCPU temperature: {"available" if cpu else "not exposed"} · Fan sensors: {len(fans)}'
                psu_fans = [r for r in fans if 'psu' in str(r.get('HardwareType', '')).lower()]
                text += '\nPSU fan: ' + ('available' if psu_fans else 'not exposed; check PSU model and data connection')
            self.status.configure(text=(self.message + '\n' if self.message else '') + text)
            self.refresh_at = time.monotonic() + 1
        except OSError as exc:
            self.status.configure(text=f'Could not check hardware access: {exc}')

    def start(self):
        if self.busy:
            return
        self.busy = True
        self.enable.configure(state='disabled')
        self.status.configure(text='Waiting for Windows authorization and sensor detection…')
        def work():
            try:
                reboot = install_driver() if not driver_installed() else False
                if reboot:
                    self.results.put('PawnIO installed. Windows requires a restart before enabling sensors.')
                    return
                enable = getattr(self.page.shell.live_dashboards, 'enable_hardware', None)
                if enable is None:
                    raise OSError('Restart Studio using its normal desktop entry point to enable the sensor reader.')
                enable()
                self.results.put('Hardware access enabled. Live readings will refresh automatically.')
            except Exception as exc:
                self.results.put(str(exc))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        if not self.window.winfo_exists():
            return
        if not self.results.empty():
            self.busy = False
            self.enable.configure(state='normal')
            self.refresh(self.results.get())
        if not self.busy and time.monotonic() >= self.refresh_at:
            self.refresh()
        self.window.after(100, self.poll)
