"""Offer Windows desktop monitors to Browser Studio as paired overlay targets."""

from dataclasses import asdict, dataclass, field, replace
import os
from pathlib import Path
from queue import Empty, Full, Queue, SimpleQueue
import sys
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace

from ax206_dashboard.compatibility import DisplayRef
from ax206_dashboard.desktop_monitors import DRAWER_EDGES, MAX_SIZE, MIN_OPACITY, MIN_SIZE, POSITIONS, Placement, WindowsDesktop
from ax206_dashboard.overlay_window import OverlayWindow
from ax206_dashboard.screen_overlay import DRIVER, valid_overlay_settings, valid_screen_dimension
from ax206_dashboard.state_json import read_json, write_json


FRAME_LIFETIME = 4.0
IDENTIFY_MS = 3000


class OverlayPlacements:
    def __init__(self, directory, *, enabled=False):
        self.path = directory / 'monitor-placements.json'
        self.values = {}
        self.studio_policies = {}
        self.error = ''
        self.enabled = enabled
        try:
            document = read_json(self.path)
            if (not isinstance(document, dict) or type(document.get('version')) is not int
                    or document['version'] != 1 or not isinstance(document.get('monitors'), dict)):
                raise ValueError('Unsupported monitor placement file.')
            if type(document.get('enabled')) is bool:
                self.enabled = document['enabled']
            policies = document.get('studio_policies', {})
            if isinstance(policies, dict):
                self.studio_policies = {key: value for key, value in policies.items()
                                        if valid_overlay_settings(value, internal=True) and 'enabled' in value}
            for key, value in document['monitors'].items():
                if isinstance(value, dict):
                    corner, size = value.get('corner'), value.get('size')
                    origin, opacity, drawer = value.get('origin'), value.get('opacity'), value.get('drawer')
                    drawer_mode = value.get('drawer_mode') is not False
                    drawer_edge = value.get('drawer_edge')
                    drawer_depth = value.get('drawer_depth')
                    custom_origin = (isinstance(origin, list) and len(origin) == 2 and
                                     all(type(part) in (int, float) and 0 <= part <= 1 for part in origin))
                    self.values[key] = Placement(
                        corner if isinstance(corner, str) and corner in POSITIONS else Placement().corner,
                        size if type(size) is int and MIN_SIZE <= size <= MAX_SIZE else Placement().size,
                        tuple(origin) if custom_origin else None,
                        opacity if type(opacity) is int and MIN_OPACITY <= opacity <= 100 else 100,
                        drawer if drawer_mode and drawer in DRAWER_EDGES else None,
                        drawer_mode,
                        value.get('drawer_full_edge') is True,
                        drawer_edge if drawer_edge in DRAWER_EDGES else None,
                        drawer_depth if valid_screen_dimension(drawer_depth) else None,
                        value.get('reserve_desktop_space') is True,
                    )
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            self.error = f'Could not read saved monitor placements. {error}'

    def get(self, key):
        return self.values.get(key, Placement())

    def save(self, key, placement, *, studio_policy=None):
        policies = (self.studio_policies if studio_policy is None
                    else {**self.studio_policies, key: studio_policy})
        self.write({**self.values, key: placement}, self.enabled, policies)

    def set_enabled(self, enabled):
        self.write(self.values, enabled, self.studio_policies)

    def write(self, values, enabled, policies):
        document = {'version': 1, 'enabled': enabled,
                    'monitors': {key: asdict(value) for key, value in values.items()}}
        if policies:
            document['studio_policies'] = policies
        write_json(self.path, document)
        self.values, self.enabled, self.studio_policies = values, enabled, policies


@dataclass
class FrameDelivery:
    key: str
    pixels: bytes
    cancelled: object
    deadline: float
    image_size: tuple[int, int] | None = None
    done: Event = field(default_factory=Event)
    accepted: bool = False

    def current(self):
        return not self.cancelled() and monotonic() < self.deadline


class OverlayMailbox:
    def __init__(self):
        self.keys = ()
        self.monitors = {}
        self.policies = {}
        self.frames = Queue(maxsize=16)

    def agent(self, agent_id):
        return OverlayAgent(self, agent_id)


class OverlayAgent:
    def __init__(self, mailbox, agent_id):
        self.mailbox, self.agent_id = mailbox, agent_id
        self.closed = Event()

    def display_ref(self, key):
        return DisplayRef(self.agent_id, DRIVER, key)

    def discover_displays(self):
        return [SimpleNamespace(reference=self.display_ref(key)) for key in self.mailbox.keys]

    def overlay_inventory(self):
        return self.mailbox.monitors

    def set_overlay_policy(self, policies):
        if (not isinstance(policies, dict) or len(policies) > 16 or any(
                not isinstance(key, str) or (policy is not None and
                    (not valid_overlay_settings(policy, internal=True) or 'enabled' not in policy))
                for key, policy in policies.items())):
            raise ValueError('The server returned invalid overlay settings.')
        self.mailbox.policies = policies

    def show(self, ref, pixels, *, cancelled):
        self._show(ref, pixels, None, cancelled)

    def show_overlay_frame(self, ref, pixels, size, *, cancelled):
        self._show(ref, pixels, size, cancelled)

    def _show(self, ref, pixels, size, cancelled):
        key = ref.device_key
        policy = self.mailbox.policies.get(key)
        available = key in self.mailbox.monitors and policy['enabled'] if policy is not None else key in self.mailbox.keys
        if ref != self.display_ref(key) or not available:
            raise OSError('The overlay monitor is unavailable.')
        request = FrameDelivery(ref.device_key, pixels, lambda: self.closed.is_set() or cancelled(),
                                monotonic() + 1.5, size)
        try:
            self.mailbox.frames.put_nowait(request)
        except Full as error:
            raise OSError('The overlay window is busy.') from error
        while request.current() and not request.done.wait(.05):
            pass
        if not request.accepted:
            raise OSError('The overlay window did not accept a fresh frame.')

    def close(self):
        self.closed.set()


class OverlayControl:
    def __init__(self, root, desktop, installation, instance, *, mailbox=None):
        import tkinter as tk
        from tkinter import ttk

        self.root, self.desktop, self.installation, self.instance = root, desktop, installation, instance
        self.mailbox = mailbox if mailbox is not None else OverlayMailbox()
        self.events = SimpleQueue()
        self.stopped = Event()
        self.worker = None
        self.monitors = {}
        self.windows = {}
        self.identifiers = {}
        self.identify_timer = None
        self.tick_timer = None
        self.placements = OverlayPlacements(installation, enabled=self.credential_exists())
        self.applied_policies = {}
        self.next_policy_retry = 0
        self.next_inventory = 0
        self.status = tk.StringVar(root, 'Pair with your Browser Studio server.')
        self.selected_monitor = tk.StringVar(root)
        self.corner = tk.StringVar(root)
        self.size = tk.DoubleVar(root, 100)
        self.transparency = tk.DoubleVar(root, 0)
        self.size_text = tk.StringVar(root)
        self.transparency_text = tk.StringVar(root)
        self.placement_status = tk.StringVar(root, self.placements.error)
        self.enabled = tk.BooleanVar(root, self.placements.enabled)

        root.title('Dashboard Overlay')
        root.minsize(390, 150)
        root.protocol('WM_DELETE_WINDOW', self.dismiss)
        panel = ttk.Frame(root, padding=14)
        panel.pack(fill='both', expand=True)
        ttk.Label(panel, textvariable=self.status, wraplength=410).pack(fill='x')
        self.pair_button = ttk.Button(panel, text='Import server invitation', command=self.choose_invitation)
        self.pair_button.pack(anchor='w', pady=8)
        ttk.Checkbutton(panel, text='Show overlays on older servers', variable=self.enabled,
                        command=self.set_enabled).pack(anchor='w')
        self.identify_button = ttk.Button(panel, text='Identify Monitors', command=self.identify)
        self.identify_button.pack(anchor='w', pady=(8, 4))
        fields = ttk.Frame(panel)
        fields.pack(fill='x')
        fields.columnconfigure(1, weight=1)
        self.monitor_choice = self._choice(fields, 0, 'Monitor', self.selected_monitor, (), self.load_placement)
        self.corner_choice = self._choice(fields, 1, 'Position', self.corner, tuple(POSITIONS), self.save_placement)
        self.size_slider = self._slider(fields, 2, 'Size', self.size, self.size_text, MIN_SIZE, MAX_SIZE,
                                        lambda value: self.save_placement(size=round(float(value))))
        self.transparency_slider = self._slider(
            fields, 3, 'Transparency', self.transparency, self.transparency_text, 0, 100 - MIN_OPACITY,
            lambda value: self.save_placement(opacity=100 - round(float(value))))
        ttk.Label(panel, textvariable=self.placement_status, wraplength=410).pack(fill='x', pady=(8, 0))
        ttk.Button(panel, text='Exit overlay helper', command=self.close).pack(anchor='w', pady=(8, 0))

    @staticmethod
    def _choice(parent, row, label, variable, values, callback):
        from tkinter import ttk

        ttk.Label(parent, text=label).grid(row=row, column=0, sticky='w', padx=(0, 10), pady=2)
        box = ttk.Combobox(parent, textvariable=variable, values=values, state='readonly', width=29)
        box.grid(row=row, column=1, columnspan=2, sticky='ew', pady=2)
        box.bind('<<ComboboxSelected>>', lambda _: callback())
        return box

    @staticmethod
    def _slider(parent, row, label, variable, text, minimum, maximum, callback):
        from tkinter import ttk

        ttk.Label(parent, text=label).grid(row=row, column=0, sticky='w', padx=(0, 10), pady=2)
        slider = ttk.Scale(parent, variable=variable, from_=minimum, to=maximum, command=callback)
        slider.grid(row=row, column=1, sticky='ew', pady=2)
        ttk.Label(parent, textvariable=text, width=8, anchor='e').grid(row=row, column=2, padx=(6, 0))
        return slider

    def load_placement(self):
        key = self.selected_monitor.get()
        placement = self.placements.get(key)
        choices = (*POSITIONS, 'Free position') if placement.origin is not None else tuple(POSITIONS)
        self.corner_choice.configure(values=choices)
        corner = 'Free position' if placement.origin is not None else placement.corner
        self.corner.set(corner if key else '')
        self.size.set(placement.size)
        self.transparency.set(100 - placement.opacity)
        edge = placement.full_drawer_edge()
        monitor = self.monitors.get(key)
        self.size_slider.state(['!disabled'] if monitor and not edge else ['disabled'])
        if monitor and edge:
            _, _, width, height = monitor.overlay_bounds(placement)
            self.size_text.set(f'{width if edge in ("left", "right") else height} px')
        else:
            self.size_text.set(f'{placement.size}%' if key else '')
        self.transparency_text.set(f'{100 - placement.opacity}%' if key else '')

    def save_placement(self, **changes):
        from tkinter import TclError

        key = self.selected_monitor.get()
        if key not in self.monitors:
            return
        current = self.placements.get(key)
        if not changes and self.corner.get() in POSITIONS:
            changes = {'corner': self.corner.get(), 'origin': None, 'drawer_edge': None}
        placement = replace(current, **changes)
        if placement == current:
            return
        if not self.commit_placement(key, placement):
            self.load_placement()
            return
        window = self.windows.get(key)
        if window and window.pixels is not None and monotonic() - window.last_frame < FRAME_LIFETIME:
            try:
                window.draw(window.pixels, self.monitors[key], placement)
            except (OSError, RuntimeError, ValueError, TclError) as error:
                self.placement_status.set(f'Placement saved. Could not move the overlay. {error}')

    def commit_placement(self, key, placement, *, studio_policy=None):
        try:
            self.placements.save(key, placement, studio_policy=studio_policy)
        except OSError as error:
            self.placement_status.set(f'Could not save monitor placement. {error}')
            return False
        self.placement_status.set(f'Saved for {key}.')
        if key == self.selected_monitor.get():
            self.load_placement()
        self.publish_monitors()
        return True

    def set_enabled(self):
        try:
            self.placements.set_enabled(self.enabled.get())
        except OSError as error:
            self.placement_status.set(f'Could not save overlay visibility. {error}')
            self.enabled.set(self.placements.enabled)
        self.refresh_monitors()

    def identify(self):
        import tkinter as tk

        self.refresh_monitors()
        self.clear_identifiers()
        try:
            for key, monitor in self.monitors.items():
                window = tk.Toplevel(self.root, background='#142835')
                self.identifiers[key] = window
                window.withdraw()
                window.overrideredirect(True)
                window.title(f'Identify monitor · {key}')
                tk.Label(window, text=f'windows-overlay / {key}', background='#142835', foreground='white',
                         font=('Segoe UI', 16, 'bold')).pack(fill='both', expand=True)
                self.desktop.show_window(window, monitor.identification_bounds())
        except (OSError, tk.TclError) as error:
            self.clear_identifiers()
            self.placement_status.set(f'Could not identify monitors. {error}')
        if self.identifiers:
            self.identify_timer = self.root.after(IDENTIFY_MS, self.clear_identifiers)

    def clear_identifiers(self):
        if self.identify_timer is not None:
            self.root.after_cancel(self.identify_timer)
            self.identify_timer = None
        for window in self.identifiers.values():
            window.destroy()
        self.identifiers.clear()

    def choose_invitation(self):
        from tkinter import filedialog

        if self.credential_exists():
            self.connect()
            return
        path = filedialog.askopenfilename(parent=self.root, title='Open server invitation',
                                          filetypes=[('Server invitation', '*.json')])
        if path:
            self.connect(Path(path))

    def credential_exists(self):
        return (self.installation / 'pairing/credential.json').is_file()

    def connect(self, invitation=None):
        if self.worker is not None and self.worker.is_alive():
            return
        self.status.set('Connecting to the server…')
        self.pair_button.state(['disabled'])
        self.worker = Thread(target=self._connect, args=(invitation,), daemon=True, name='overlay-server')
        self.worker.start()

    def _connect(self, invitation):
        from ax206_dashboard.agent_manage import connect_screen_output, pair

        def register(agent_id):
            self.events.put(f'Connected as {agent_id}. Choose a windows-overlay target in Browser Studio.')
            return self.mailbox.agent(agent_id)

        try:
            if invitation is not None:
                pair(self.installation, invitation)
            connect_screen_output(self.installation, register, self.stopped)
        except Exception as error:
            self.events.put(f'Overlay connection failed: {error}')

    def refresh_monitors(self):
        previous = self.monitors
        try:
            self.monitors = self.desktop.monitors()
        except OSError:
            self.monitors = {}
        self.publish_monitors()
        update_choices = tuple(self.monitors) != tuple(previous) or not self.selected_monitor.get()
        if update_choices:
            keys = tuple(self.monitors)
            self.monitor_choice.configure(values=keys)
            if self.selected_monitor.get() not in keys:
                self.selected_monitor.set(keys[0] if keys else '')
            for widget in (self.monitor_choice, self.corner_choice, self.transparency_slider,
                           self.identify_button):
                widget.state(['!disabled'] if keys else ['disabled'])
        if update_choices or self.monitors != previous:
            self.load_placement()
        self.next_inventory = monotonic() + .75
        for key in tuple(self.windows):
            if key not in self.mailbox.keys:
                self.windows.pop(key).close()
        if self.identifiers and self.monitors != previous:
            self.clear_identifiers()

    def publish_monitors(self):
        policies = self.applied_policies
        self.mailbox.keys = tuple(key for key in self.monitors
                                  if (policies.get(key) or {'enabled': self.enabled.get()})['enabled'])
        enabled = set(self.mailbox.keys)
        inventory = {}
        for key, monitor in self.monitors.items():
            placement = self.placements.get(key)
            left, top, right, bottom = monitor.screen or monitor.work
            inventory[key] = {'corner': placement.corner, 'size': placement.size,
                              'transparency': 100 - placement.opacity, 'enabled': key in enabled,
                              'drawer_mode': placement.drawer_mode, 'drawer_full_edge': placement.drawer_full_edge,
                              'reserve_desktop_space': placement.reserve_desktop_space,
                              'resize_token': (policies.get(key) or {}).get('resize_token', 0),
                              'screen': {'width': right - left, 'height': bottom - top,
                                         'drawer_edge': placement.full_drawer_edge()}}
            if placement.drawer_depth is not None:
                inventory[key]['drawer_depth'] = placement.drawer_depth
            window = self.windows.get(key)
            if window is not None and (size := window.dock_geometry(placement)) is not None:
                inventory[key]['dock_size'] = size
        self.mailbox.monitors = inventory

    def apply_overlay_policies(self):
        desired = self.mailbox.policies
        now = monotonic()
        waiting = now < self.next_policy_retry
        if desired == self.applied_policies and (not self.next_policy_retry or waiting):
            return
        policies = {}
        failed = False
        for key, policy in desired.items():
            previous = self.placements.studio_policies.get(key, {})
            if policy is None or policy == previous:
                policies[key] = policy
                continue
            changes = {field: value for field, value in policy.items() if previous.get(field) != value}
            if previous.get('drawer_depth') is not None and 'drawer_depth' not in policy:
                changes['drawer_depth'] = None
            if previous.get('resize_token', 0) != policy.get('resize_token', 0):
                changes['drawer_depth'] = policy.get('drawer_depth')
            placement = self.placements.get(key)
            if 'corner' in changes:
                placement = replace(placement, corner=changes['corner'], origin=None, drawer=None, drawer_edge=None)
            if 'size' in changes:
                placement = replace(placement, size=changes['size'])
            if 'transparency' in changes:
                placement = replace(placement, opacity=100 - changes['transparency'])
            if 'drawer_mode' in changes:
                mode = changes['drawer_mode']
                if not mode and placement.drawer and key in self.monitors:
                    placement = replace(placement, origin=self.monitors[key].drawer_open_origin(placement))
                placement = replace(placement, drawer_mode=mode, drawer=placement.drawer if mode else None)
            if 'drawer_full_edge' in changes:
                placement = replace(placement, drawer_full_edge=changes['drawer_full_edge'])
            if 'drawer_depth' in changes:
                placement = replace(placement, drawer_depth=changes['drawer_depth'])
            if 'reserve_desktop_space' in changes:
                placement = replace(placement, reserve_desktop_space=changes['reserve_desktop_space'])
            show_requested = previous.get('enabled') is False or 'show_token' in changes
            if show_requested and policy['enabled'] and placement.drawer and key in self.monitors:
                placement = replace(placement, origin=self.monitors[key].drawer_open_origin(placement),
                                    drawer_edge=placement.full_drawer_edge(), drawer=None)
            if not waiting and self.commit_placement(key, placement, studio_policy=policy):
                policies[key] = policy
            else:
                policies[key] = {**previous, 'enabled': policy['enabled']}
                failed = True
        if not failed:
            self.next_policy_retry = 0
        elif not waiting:
            self.next_policy_retry = now + 1
        self.applied_policies = policies
        self.publish_monitors()
        for key in tuple(self.windows):
            if key not in self.mailbox.keys:
                self.windows.pop(key).close()

    def tick(self):
        from tkinter import TclError

        self.tick_timer = None
        if monotonic() >= self.next_inventory:
            self.refresh_monitors()
        self.apply_overlay_policies()
        while not self.events.empty():
            self.status.set(self.events.get_nowait())
        if self.worker is not None and not self.worker.is_alive():
            self.worker = None
            self.pair_button.configure(text='Reconnect' if self.credential_exists() else 'Import server invitation')
            self.pair_button.state(['!disabled'])
        try:
            self.instance.marker.unlink()
        except FileNotFoundError:
            pass
        else:
            self.root.deiconify()
            self.root.lift()
            if self.worker is None and self.credential_exists():
                self.connect()
        for _ in range(self.mailbox.frames.maxsize):
            try:
                frame = self.mailbox.frames.get_nowait()
            except Empty:
                break
            try:
                if frame.current() and frame.key in self.mailbox.keys:
                    monitor = self.monitors[frame.key]
                    if frame.key not in self.windows:
                        self.windows[frame.key] = OverlayWindow(
                            self.root, self.desktop, monitor,
                            lambda placement, key=frame.key: self.commit_placement(key, placement))
                    self.windows[frame.key].present(frame.pixels, monitor, self.placements.get(frame.key),
                                                    image_size=frame.image_size)
                    frame.accepted = frame.current()
            except (OSError, RuntimeError, ValueError, TclError) as error:
                self.status.set(f'Could not draw the overlay: {error}')
                window = self.windows.pop(frame.key, None)
                if window is not None:
                    window.close()
            finally:
                frame.done.set()
        for key, window in tuple(self.windows.items()):
            if monotonic() - window.last_frame >= FRAME_LIFETIME:
                self.windows.pop(key).close()
        self.tick_timer = self.root.after(35, self.tick)

    def dismiss(self):
        if self.credential_exists():
            self.root.withdraw()
        else:
            self.close()

    def close(self):
        self.stopped.set()
        self.mailbox.keys = ()
        if self.tick_timer is not None:
            self.root.after_cancel(self.tick_timer)
            self.tick_timer = None
        self.clear_identifiers()
        for window in self.windows.values():
            window.close()
        self.windows.clear()
        self.root.destroy()


def overlay_installation():
    return Path(os.getenv('LOCALAPPDATA', Path.home())) / 'SigmaRecon' / 'AX206 Overlay'


def run_overlay(installation=None, invitation=None, *, background=False):
    if sys.platform != 'win32':
        raise ValueError('Desktop overlay is available on Windows.')
    import tkinter as tk
    from ax206_dashboard.windows_startup import SingleInstance

    directory = Path(installation or overlay_installation()).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    instance = SingleInstance(directory)
    if not instance.acquire(activate=not background):
        return 0
    try:
        desktop = WindowsDesktop()
        desktop.enable_monitor_dpi()
        root = tk.Tk()
        if background:
            root.withdraw()
        control = OverlayControl(root, desktop, directory, instance)
        control.tick()
        if invitation is not None or control.credential_exists():
            control.connect(invitation)
        try:
            root.mainloop()
        finally:
            control.stopped.set()
            if control.worker is not None:
                control.worker.join(timeout=2)
        return 0
    finally:
        instance.close()
