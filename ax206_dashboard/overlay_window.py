"""Interactive per-monitor dashboard window and collapsed edge handle."""

from dataclasses import replace
from io import BytesIO
from time import monotonic

from ax206_dashboard.desktop_monitors import HEIGHT, MAX_SIZE, MIN_SIZE, WIDTH


RESIZE_ZONE = 14
DRAWER_BUTTON_WIDTH, DRAWER_BUTTON_HEIGHT = 18, 36
TUCK_ARROWS = {'left': '<', 'right': '>', 'top': '↑', 'bottom': '↓'}
OPEN_ARROWS = {'left': '▶', 'right': '◀', 'top': '▼', 'bottom': '▲'}
DRAWER_COLOR = '#192b36'
DRAWER_BACKGROUND_OPACITY = .25
SLIDE_SECONDS = .24
SLIDE_FRAME_MS = 15


class OverlayWindow:
    def __init__(self, root, desktop, monitor, save):
        import tkinter as tk

        self.desktop, self.monitor, self.save = desktop, monitor, save
        self.window = tk.Toplevel(root, background='black')
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.title(f'Dashboard overlay · {monitor.key}')
        self.label = tk.Label(self.window, bg='black', borderwidth=0, highlightthickness=0, cursor='fleur')
        drawer_style = dict(bg=DRAWER_COLOR, fg='white', activebackground='#304957', activeforeground='white',
                            borderwidth=0, highlightthickness=0, padx=0, pady=0, cursor='hand2')
        self.drawer_buttons = {edge: tk.Button(self.window, text=arrow, command=lambda edge=edge: self.set_drawer(edge),
                                               compound='center', relief='flat', **drawer_style)
                               for edge, arrow in TUCK_ARROWS.items()}
        self.drawer_left, self.drawer_right = self.drawer_buttons['left'], self.drawer_buttons['right']
        self.handle = tk.Button(self.window, command=lambda: self.set_drawer(None), **drawer_style)
        self.resize_grip = tk.Frame(self.window, background=DRAWER_COLOR, borderwidth=0)
        self.resize_grip.bind('<ButtonPress-1>', self.start_drawer_resize)
        self.resize_grip.bind('<B1-Motion>', self.drag_drawer_resize)
        self.resize_grip.bind('<ButtonRelease-1>', self.finish_drawer_resize)
        # A color-keyed layer keeps the arrow solid over the translucent button.
        self.arrow_window = tk.Toplevel(self.window, background='black')
        self.arrow_window.withdraw()
        self.arrow_window.overrideredirect(True)
        self.arrow_window.attributes('-transparentcolor', 'black')
        self.handle_arrow = tk.Label(self.arrow_window, bg='black', fg='white', cursor='hand2',
                                     borderwidth=0, highlightthickness=0)
        self.handle_arrow.pack(fill='both', expand=True)
        self.handle_arrow.bind('<ButtonRelease-1>', lambda _: self.handle.invoke())
        self.last_frame = 0
        self.bounds = None
        self.pixels = None
        self.image_size = None
        self.image = self.photo = None
        self.drawer_photos = ()
        self.image_pixels = self.photo_size = None
        self.placement = None
        self.gesture = self.preview = None
        self.drawer_resize = None
        self.reservation = None
        self.dock_request = self.dock_bounds = None
        self.slide_after = None
        self.window.bind('<Enter>', self.update_drawer_buttons)
        self.window.bind('<Leave>', self.update_drawer_buttons)
        self.label.bind('<Enter>', self.update_cursor)
        self.label.bind('<Motion>', self.update_cursor)
        self.label.bind('<ButtonPress-1>', self.start)
        self.label.bind('<B1-Motion>', self.drag)
        self.label.bind('<ButtonRelease-1>', self.finish)

    def present(self, pixels, monitor, placement, *, image_size=None):
        drawer_mode_changed = self.placement is not None and (
            self.placement.drawer_mode != placement.drawer_mode
            or self.placement.drawer_full_edge != placement.drawer_full_edge)
        physical_change = (monitor.screen or monitor.work) != (self.monitor.screen or self.monitor.work)
        if physical_change or drawer_mode_changed or placement != self.placement or (
                monitor != self.monitor and not placement.full_drawer_edge()):
            self.gesture = self.preview = None
            self.drawer_resize = None
        if physical_change or placement != self.placement or (monitor != self.monitor and not placement.full_drawer_edge()):
            self.cancel_slide()
        self.monitor = monitor
        self.placement = placement
        self.pixels = pixels
        self.image_size = image_size
        if self.slide_after is None:
            self.render(self.preview or placement)
            if drawer_mode_changed:
                self.show_drawer_buttons_at(*self.window.winfo_pointerxy())
        self.last_frame = monotonic()

    def draw(self, pixels, monitor, placement):
        self.cancel_slide()
        self.monitor, self.placement, self.pixels = monitor, placement, pixels
        self.render(self.preview or placement)

    def dock_parameters(self, placement):
        edge = placement.full_drawer_edge()
        screen = self.monitor.drawer_area(placement)
        size = self.monitor.overlay_bounds(placement)[2:]
        return edge, screen, size[0] if edge in ('left', 'right') else size[1]

    def dock_geometry(self, placement):
        bounds = self.approved_bounds(placement)
        if bounds is not None:
            return bounds[2:]

    def approved_bounds(self, placement):
        if placement.reserve_desktop_space and placement.full_drawer_edge() and self.dock_request == self.dock_parameters(placement):
            return self.dock_bounds

    def release_reservation(self):
        if self.reservation is not None:
            self.reservation.close()
            self.reservation = None

    def render(self, placement):
        edge = placement.full_drawer_edge()
        if not (edge and placement.reserve_desktop_space and not placement.drawer):
            self.release_reservation()
        if placement.drawer:
            self.resize_grip.place_forget()
            self.label.place_forget()
            self.hide_drawer_buttons()
            self.handle_arrow.configure(text=OPEN_ARROWS[placement.drawer])
            self.handle.place(x=0, y=0, relwidth=1, relheight=1)
            self.window.attributes('-alpha', DRAWER_BACKGROUND_OPACITY)
            bounds = self.monitor.drawer_bounds(placement)
        else:
            if self.arrow_window.state() != 'withdrawn':
                self.arrow_window.withdraw()
            self.handle.place_forget()
            bounds = self.monitor.overlay_bounds(placement)
            if edge and placement.reserve_desktop_space:
                if self.reservation is None:
                    from ax206_dashboard.windows_appbar import AppBar

                    if self.window.state() == 'withdrawn':
                        self.desktop.show_window(self.window, bounds)
                    self.reservation = AppBar(self.desktop, self.window)
                request = self.dock_parameters(placement)
                bounds = self.reservation.reserve(*request)
                if placement == self.placement:
                    self.dock_request, self.dock_bounds = request, bounds
            self.draw_frame(bounds[2:], fit=bool(edge))
            # Tk retains omitted place options. Use pixel sizes both here and during the slide.
            self.label.place(x=0, y=0, width=bounds[2], height=bounds[3])
            self.window.attributes('-alpha', placement.opacity / 100)
            self.place_resize_grip(edge, bounds[2:])
        changed = bounds != self.bounds
        if changed:
            if self.bounds is None or bounds[2:] != self.bounds[2:]:
                self.desktop.show_window(self.window, bounds)
            else:
                self.desktop.place(self.window, bounds)
            self.bounds = bounds
            if self.reservation is not None:
                self.reservation.moved()
        if placement.drawer:
            if self.arrow_window.state() == 'withdrawn':
                self.desktop.show_window(self.arrow_window, bounds)
            elif changed:
                self.desktop.place(self.arrow_window, bounds)
        elif changed:
            self.show_drawer_buttons_at(*self.window.winfo_pointerxy())

    def draw_frame(self, size, *, fit=False):
        from PIL import Image, ImageOps, ImageTk
        from ax206_dashboard.render import frame_image

        if self.image is None or self.pixels != self.image_pixels:
            if self.image_size is None:
                self.image = frame_image(self.pixels)
            else:
                try:
                    with Image.open(BytesIO(self.pixels), formats=['PNG']) as source:
                        if source.size != self.image_size:
                            raise ValueError('The overlay image dimensions do not match its frame.')
                        self.image = source.convert('RGB')
                except Image.DecompressionBombError as error:
                    raise ValueError('The overlay image exceeds the raster limit.') from error
            self.image_pixels = self.pixels
            self.photo_size = None
        if (size, fit) != self.photo_size:
            image = self.image
            if size != image.size:
                image = (ImageOps.pad(image, size, method=Image.Resampling.BILINEAR, color='black') if fit
                         else image.resize(size, Image.Resampling.BILINEAR))
            self.photo = ImageTk.PhotoImage(image, master=self.window)
            self.label.configure(image=self.photo)
            photos = []
            for edge, (left, top, width, height) in self.drawer_button_bounds(size).items():
                tint = Image.new('RGB', (width, height), DRAWER_COLOR)
                background = image.crop((left, top, left + width, top + height)).convert('RGB')
                blended = Image.blend(background, tint, DRAWER_BACKGROUND_OPACITY)
                photo = ImageTk.PhotoImage(blended, master=self.window)
                self.drawer_buttons[edge].configure(image=photo)
                photos.append(photo)
            self.drawer_photos = photos
            self.photo_size = size, fit

    @staticmethod
    def drawer_button_bounds(size):
        width, height = size
        side_width = min(DRAWER_BUTTON_WIDTH, max(1, width // 2))
        side_height = min(DRAWER_BUTTON_HEIGHT, height)
        end_width = min(DRAWER_BUTTON_HEIGHT, width)
        end_height = min(DRAWER_BUTTON_WIDTH, max(1, height // 2))
        side_y = (height - side_height) // 2
        end_x = (width - end_width) // 2
        return {'left': (0, side_y, side_width, side_height),
                'right': (width - side_width, side_y, side_width, side_height),
                'top': (end_x, 0, end_width, end_height),
                'bottom': (end_x, height - end_height, end_width, end_height)}

    def update_drawer_buttons(self, event):
        self.show_drawer_buttons_at(event.x_root, event.y_root)

    def show_drawer_buttons_at(self, x, y):
        if self.bounds is None or self.placement is None or self.placement.drawer or self.slide_after is not None:
            return
        left, top, width, height = self.bounds
        if not self.placement.drawer_mode or not (left <= x < left + width and top <= y < top + height):
            self.hide_drawer_buttons()
            return
        for edge, (x, y, button_width, button_height) in self.drawer_button_bounds((width, height)).items():
            self.drawer_buttons[edge].place(x=x, y=y, width=button_width, height=button_height)

    def hide_drawer_buttons(self):
        for button in self.drawer_buttons.values():
            button.place_forget()

    def place_resize_grip(self, edge, size):
        width, height = size
        if edge in ('left', 'right'):
            self.resize_grip.configure(cursor='sb_h_double_arrow')
            thickness = min(6, width)
            self.resize_grip.place(x=width - thickness if edge == 'left' else 0,
                                   y=height // 4, width=thickness, height=max(1, min(48, height // 4)))
        elif edge:
            self.resize_grip.configure(cursor='sb_v_double_arrow')
            thickness = min(6, height)
            self.resize_grip.place(x=width // 4, y=height - thickness if edge == 'top' else 0,
                                   width=max(1, min(48, width // 4)), height=thickness)
        else:
            self.resize_grip.place_forget()
            return
        self.resize_grip.lift()

    def start_drawer_resize(self, event):
        edge = self.placement.full_drawer_edge()
        if edge and not self.placement.drawer and self.slide_after is None:
            side = edge in ('left', 'right')
            self.drawer_resize = (edge, event.x_root if side else event.y_root, self.bounds[2 if side else 3])

    def drag_drawer_resize(self, event):
        if self.drawer_resize is None:
            return
        edge, start, depth = self.drawer_resize
        left, top, right, bottom = self.monitor.drawer_area(self.placement)
        side = edge in ('left', 'right')
        maximum = right - left if side else bottom - top
        sign = -1 if edge in ('right', 'bottom') else 1
        delta = (event.x_root if side else event.y_root) - start
        depth = max(1, min(maximum, depth + sign * delta))
        if delta or self.preview is not None:
            self.preview = replace(self.placement, drawer_depth=depth)
            self.render(self.preview)

    def finish_drawer_resize(self, event):
        self.drag_drawer_resize(event)
        self.drawer_resize = None
        preview, self.preview = self.preview, None
        if preview is not None:
            self.commit(preview)

    def resize_corner(self, event):
        left, top, width, height = self.bounds
        x, y = event.x_root - left, event.y_root - top
        horizontal_zone, vertical_zone = min(RESIZE_ZONE, width // 2), min(RESIZE_ZONE, height // 2)
        horizontal = -1 if 0 <= x < horizontal_zone else 1 if width - horizontal_zone <= x < width else 0
        vertical = -1 if 0 <= y < vertical_zone else 1 if height - vertical_zone <= y < height else 0
        return (horizontal, vertical) if horizontal and vertical else None

    def update_cursor(self, event):
        if self.bounds is None or self.gesture is not None or self.slide_after is not None:
            return
        full_edge = self.placement.full_drawer_edge()
        corner = None if full_edge else self.resize_corner(event)
        cursor = 'arrow' if full_edge else 'fleur'
        if corner:
            cursor = 'size_nw_se' if corner[0] == corner[1] else 'size_ne_sw'
        self.label.configure(cursor=cursor)

    def start(self, event):
        if self.placement is not None and not self.placement.drawer and self.slide_after is None:
            self.update_cursor(event)
            if not self.placement.full_drawer_edge():
                self.gesture = (event.x_root, event.y_root, self.bounds, self.placement, self.resize_corner(event))

    def drag(self, event):
        if self.gesture is None:
            return
        mouse_x, mouse_y, (x, y, width, height), current, corner = self.gesture
        dx, dy = event.x_root - mouse_x, event.y_root - mouse_y
        if not dx and not dy and self.preview is None:
            return
        if corner:
            horizontal, vertical = corner
            dw, dh = dx * horizontal, dy * vertical * WIDTH / HEIGHT
            delta = dw if abs(dw) >= abs(dh) else dh
            size = max(MIN_SIZE, min(MAX_SIZE, round((width + delta) * 100 / WIDTH)))
            current = replace(current, size=size)
            _, _, new_width, new_height = self.monitor.overlay_bounds(current)
            if horizontal < 0:
                x += width - new_width
            if vertical < 0:
                y += height - new_height
        else:
            x, y = x + dx, y + dy
        self.preview = replace(current, origin=self.monitor.free_origin(current, x, y))
        self.render(self.preview)

    def finish(self, event):
        gesture = self.gesture
        self.gesture = None
        preview, self.preview = self.preview, None
        if preview is not None:
            if not gesture[-1]:
                preview = replace(preview, origin=self.monitor.snapped_origin(preview))
            self.commit(preview)
        self.update_cursor(event)

    def set_drawer(self, side):
        current = self.placement
        if current is None or not current.drawer_mode or current.drawer == side or self.slide_after is not None:
            return
        target = replace(current, drawer=side)
        if current.drawer_full_edge:
            target = replace(target, drawer_edge=side or current.drawer)
        if side is None:
            target = replace(target, origin=self.monitor.drawer_open_origin(current))
        if self.save(target):
            self.placement = target
            self.start_slide(side or current.drawer, opening=side is None)

    def start_slide(self, side, *, opening):
        self.gesture = self.preview = self.drawer_resize = None
        self.release_reservation()
        self.resize_grip.place_forget()
        self.hide_drawer_buttons()
        self.handle.place_forget()
        if self.arrow_window.state() != 'withdrawn':
            self.arrow_window.withdraw()
        x, y, width, height = (self.approved_bounds(self.placement)
                               or self.monitor.overlay_bounds(self.placement))
        left, top, right, bottom = self.monitor.drawer_area(self.placement)
        # Keep one pixel visible at the edge until the final frame swaps in the handle.
        tucked = {'left': (left - width + 1, y), 'right': (right - 1, y),
                  'top': (x, top - height + 1), 'bottom': (x, bottom - 1)}[side]
        start, end = (tucked, (x, y)) if opening else ((x, y), tucked)
        self.draw_frame((width, height), fit=bool(self.placement.full_drawer_edge()))
        self.window.attributes('-alpha', self.placement.opacity / 100)
        start_time = monotonic()

        def step():
            progress = (monotonic() - start_time) / SLIDE_SECONDS
            if progress >= 1:
                self.slide_after = self.bounds = None
                self.render(self.placement)
                return
            eased = progress * progress * (3 - 2 * progress)
            frame_x = round(start[0] + (end[0] - start[0]) * eased)
            frame_y = round(start[1] + (end[1] - start[1]) * eased)
            visible_x, visible_right = max(left, frame_x), min(right, frame_x + width)
            visible_y, visible_bottom = max(top, frame_y), min(bottom, frame_y + height)
            bounds = (visible_x, visible_y, visible_right - visible_x, visible_bottom - visible_y)
            # The native window clips the full-size dashboard where it passes the edge.
            self.label.place(x=frame_x - visible_x, y=frame_y - visible_y, width=width, height=height)
            if bounds != self.bounds:
                self.desktop.place(self.window, bounds)
                self.bounds = bounds
            self.slide_after = self.window.after(SLIDE_FRAME_MS, step)

        self.slide_after = self.window.after(0, step)

    def cancel_slide(self):
        if self.slide_after is not None:
            self.window.after_cancel(self.slide_after)
            self.slide_after = self.bounds = None

    def commit(self, placement):
        if self.save(placement):
            self.placement = placement
        self.render(self.placement)

    def close(self):
        self.cancel_slide()
        self.release_reservation()
        self.window.destroy()
