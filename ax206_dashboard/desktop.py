"""General preferences connected to desktop behavior and local sessions."""

from __future__ import annotations

import json
from pathlib import Path
import queue
import threading
import time

from ax206_dashboard.session import SessionStore, clean_widgets
from ax206_dashboard.windows_startup import StartupRegistration

UPDATES_NOTE = 'Updates unavailable: no release feed is configured for this source checkout.'


class TrayIcon:
    def __init__(self, enqueue, *, name='AX206DashboardStudio', title='AX206 Dashboard Studio', entries=None,
                 disabled_actions=None):
        import pystray
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new('RGBA', (64, 64), '#07080a')
        font = ImageFont.truetype(str(Path(__file__).with_name('fonts') / 'Orbitron-Medium.ttf'), 24)
        ImageDraw.Draw(image).text((7, 16), 'AX', font=font, fill='#7fe7ff')
        ready = threading.Event()
        errors = []
        if entries is None:
            entries = (('Open Studio', 'show'), ('Restart engine', 'restart'), ('Quit', 'quit'))

        def callback(action):
            return lambda icon, item: enqueue(action)

        icon_type = pystray.Icon
        disabled = frozenset()
        if disabled_actions is not None:
            from pystray._util.win32 import WM_RBUTTONUP

            disabled = disabled_actions()

            class MenuIcon(pystray.Icon):
                def _on_notify(self, wparam, lparam):
                    # The Windows backend caches its native menu until updated.
                    nonlocal disabled
                    if lparam == WM_RBUTTONUP:
                        current = disabled_actions()
                        if current != disabled:
                            disabled = current
                            self.update_menu()
                    return super()._on_notify(wparam, lparam)

            icon_type = MenuIcon

        items = [pystray.MenuItem(label, callback(action), default=index == 0,
                                  enabled=lambda item, action=action: action not in disabled)
                 for index, (label, action) in enumerate(entries)]
        self.icon = icon_type(name, image, title, menu=pystray.Menu(*items))
        def setup(icon):
            try:
                icon.visible = True
            except Exception as exc:
                errors.append(exc)
            finally:
                ready.set()
        self.icon.run_detached(setup=setup)
        if not ready.wait(2) or errors:
            self.icon.stop()
            raise OSError('The system tray icon could not be created.')

    def close(self):
        self.icon.stop()


class DesktopRuntime:
    def __init__(self, window, *, startup=None, tray_factory=TrayIcon, activation=None):
        self.window = window
        self.root = window.root
        self.settings = window.studio.settings
        self.startup = startup or StartupRegistration(Path.cwd())
        self.tray_factory = tray_factory
        self.activation = activation
        self.tray = None
        self.actions = queue.SimpleQueue()
        self.store = None
        self.folder = None
        self.closed = False
        self.last_signature = None
        self.pending_signature = None
        self.save_at = None

    def _ensure_tray(self):
        if self.tray is None:
            self.tray = self.tray_factory(self.actions.put)

    def apply(self, previous=None):
        """Apply saved settings; failures are reported to the settings transaction."""
        folder = Path(self.settings.library_folder).expanduser().resolve()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'plugins').mkdir(exist_ok=True)
        candidate = SessionStore(folder)
        if self.folder is not None and folder != self.folder:
            candidate.save(self.snapshot())
        if self.settings.keep_in_tray or self.settings.start_minimized:
            self._ensure_tray()
        if previous is None or previous['start_with_os'] != self.settings.start_with_os:
            self.startup.set_enabled(self.settings.start_with_os)
        if self.folder != folder:
            switch_assignments = getattr(self.window.live_dashboards, 'switch_assignment_library', None)
            self.window.switch_library(folder)
            if self.folder is not None and switch_assignments is not None:
                try:
                    switch_assignments(folder)
                except (OSError, RuntimeError, ValueError):
                    self.window.switch_library(self.folder)
                    raise
            self.store = candidate
            self.folder = folder
            self.last_signature = None

    def start(self):
        self.root.protocol('WM_DELETE_WINDOW', self.close_requested)
        self.root.bind('<Destroy>', lambda event: self.close() if event.widget is self.root else None, add='+')
        applied = True
        try:
            self.apply()
        except Exception as exc:
            applied = False
            self.window.status.configure(text=f'General settings could not be applied: {exc}')
            # Restore stays available even if the startup entry or tray failed.
            self.folder = Path(self.settings.library_folder).expanduser().resolve()
            self.store = SessionStore(self.folder)
        if self.settings.restore_dashboards:
            try:
                self.restore()
            except (OSError, ValueError, TypeError) as exc:
                applied = False  # Keep restore failures visible even on a minimized launch.
                self.window.status.configure(text=f'Could not restore dashboard: {exc}')
                if self.store.path.exists():
                    backup = self.store.path.with_name('last-session.invalid-' + str(time.time_ns()) + '.json')
                    try:
                        backup.write_bytes(self.store.path.read_bytes())
                    except OSError:
                        pass
        assignment_error = getattr(self.window.live_dashboards, 'assignment_error', None)
        if assignment_error:
            applied = False
            self.window.status.configure(text=f'Could not restore engine assignments: {assignment_error}')
        if applied and self.settings.start_minimized and self.tray is not None:
            self.root.withdraw()
        self.root.after(100, self.poll)

    def snapshot(self):
        page = self.window.designer_page
        active = {}
        for name, target in self.window.live_dashboards.targets.items():
            widgets = target if isinstance(target, list) else target.widgets
            active[name] = clean_widgets(widgets)
        document = {'version': 1, 'widgets': clean_widgets(page.widgets), 'selected': page.selected,
                'zoom': page.zoom, 'target': self.window.target_name.get(),
                'preview': self.window.preview_name.get(), 'page': self.window._page, 'active': active,
                'workspace_mode': getattr(self.window, 'workspace_mode', 'edit'),
                'canvas': page.session_canvas_ref() if hasattr(page, 'session_canvas_ref') else None}
        mosaic_page = getattr(self.window, 'mosaic_page', None)
        if mosaic_page is not None:
            mosaic_session = getattr(self.window.live_dashboards, 'mosaic_session', None)
            mosaic_active = mosaic_session() if mosaic_session else None
            if mosaic_active is not None:
                mosaic_active = {'widgets': clean_widgets(mosaic_active['widgets']),
                                 'excluded': list(mosaic_active['excluded'])}
            document['mosaic'] = mosaic_page.session_state(mosaic_active)
        return document

    def restore(self):
        document = self.store.load()
        output = self.window.live_dashboards
        engine_owned = getattr(output, 'owns_assignments', False)
        pushed = output.pushed_mosaic() if engine_owned else None
        if document is None:
            if pushed is not None:
                self.window.mosaic_page.restore_session(pushed, revision=output.mosaic_revision)
            return
        page = self.window.designer_page
        if hasattr(page, 'history'):
            page.history.reset()
        page.widgets = document['widgets']
        selected = document.get('selected')
        page.selected = selected if isinstance(selected, str) and selected in {item['id'] for item in page.widgets} else None
        if hasattr(page, '_choose'):
            page._choose({page.selected} if page.selected else set(), page.selected)
        page.zoom = document['zoom']
        if hasattr(page, 'restore_canvas_ref'):
            page.restore_canvas_ref(document.get('canvas'))
        self.window.target_name.set(document.get('target', ''))
        if hasattr(self.window, 'set_workspace_mode'):
            self.window.set_workspace_mode(document.get('workspace_mode', 'edit'))
        if document.get('page') in self.window._pages or document.get('page') == 'preview':
            self.window.show(document['page'])
        if self.window.preview_name is not self.window.target_name:
            self.window.preview_name.set(document.get('preview', ''))
        page._redraw()
        if engine_owned:
            if pushed is not None:
                self.window.mosaic_page.restore_session(pushed, revision=output.mosaic_revision)
            elif document.get('mosaic') is not None:
                self.window.mosaic_page.restore_session({**document['mosaic'], 'active': None})
            return
        saved = {item.name for item in self.window.studio.desk.store.displays}
        for name, widgets in document['active'].items():
            if name in saved:
                self.window.live_dashboards.start(name, widgets)
        if document.get('mosaic') is not None:
            self.window.mosaic_page.restore_session(document['mosaic'])

    @staticmethod
    def signature(document):
        document = json.loads(json.dumps(document))
        from ax206_dashboard.compound import layout_copy
        layouts = [document['widgets'], *document['active'].values()]
        mosaic = document.get('mosaic')
        if mosaic and mosaic['active'] is not None:
            layouts.append(mosaic['active']['widgets'])
        for widgets in layouts:
            widgets[:] = layout_copy(widgets, signature=True)
        return json.dumps(document, sort_keys=True)

    def save(self):
        if self.store is not None:
            document = self.snapshot()
            self.store.save(document)
            self.last_signature = self.signature(document)
            self.save_at = None

    def poll(self):
        if self.closed:
            return
        try:
            if self.activation is not None and self.activation.exists():
                self.activation.unlink()
                self.show()
            while not self.actions.empty():
                action = self.actions.get()
                if action == 'show':
                    self.show()
                elif action == 'restart':
                    self.window._restart_engine()
                elif action == 'quit':
                    self.quit()
                    return
            signature = self.signature(self.snapshot())
            if signature != self.pending_signature:
                self.pending_signature = signature
                if signature != self.last_signature:
                    self.save_at = time.monotonic() + .5
            if self.save_at is not None and time.monotonic() >= self.save_at:
                self.save_at = None
                self.save()
        except (OSError, ValueError, TypeError) as exc:
            self.window.status.configure(text=f'Could not save dashboard session: {exc}')
        finally:
            if not self.closed:
                self.root.after(100, self.poll)

    def show(self):
        self.root.deiconify()
        self.root.lift()

    def close_requested(self):
        if self.settings.keep_in_tray:
            try:
                self._ensure_tray()
                self.save()
                self.root.withdraw()
                return
            except Exception as exc:
                self.window.status.configure(text=f'Could not close to tray: {exc}')
                return
        self.quit()

    def quit(self):
        try:
            self.save()
        except (OSError, ValueError) as exc:
            self.window.status.configure(text=f'Could not save dashboard session: {exc}')
            self.show()
            return
        self.close()
        self.root.destroy()

    def close(self):
        self.closed = True
        if self.tray is not None:
            self.tray.close()
            self.tray = None
