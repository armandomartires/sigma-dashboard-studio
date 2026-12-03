"""Win32 monitor discovery and foreground-session overlay placement."""

from dataclasses import dataclass, replace
from hashlib import sha256
import re


WIDTH, HEIGHT = 480, 320
POSITIONS = {'Top left': (0, 0), 'Top center': (.5, 0), 'Top right': (1, 0),
             'Left center': (0, .5), 'Right center': (1, .5),
             'Bottom left': (0, 1), 'Bottom center': (.5, 1), 'Bottom right': (1, 1)}
DRAWER_EDGES = ('left', 'right', 'top', 'bottom')
MIN_SIZE, MAX_SIZE = 25, 300
MIN_OPACITY = 30
MAX_SCREEN_DIMENSION = 65535
SNAP_DISTANCE = 16


@dataclass(frozen=True)
class Placement:
    corner: str = 'Top right'
    size: int = 100
    origin: tuple[float, float] | None = None
    opacity: int = 100
    drawer: str | None = None
    drawer_mode: bool = True
    drawer_full_edge: bool = False
    drawer_edge: str | None = None
    drawer_depth: int | None = None
    reserve_desktop_space: bool = False

    def full_drawer_edge(self):
        if self.drawer_mode and self.drawer_full_edge:
            return self.drawer or self.drawer_edge or self.corner.split()[0].lower()


@dataclass(frozen=True)
class Monitor:
    key: str
    work: tuple[int, int, int, int]
    screen: tuple[int, int, int, int] | None = None

    def drawer_area(self, placement):
        return (self.screen or self.work) if placement.full_drawer_edge() else self.work

    def overlay_bounds(self, placement=Placement()):
        edge = placement.full_drawer_edge()
        if edge:
            left, top, right, bottom = self.drawer_area(placement)
            if edge in ('left', 'right'):
                width = min(right - left, placement.drawer_depth or round(WIDTH * placement.size / 100))
                return left if edge == 'left' else right - width, top, width, bottom - top
            height = min(bottom - top, placement.drawer_depth or round(HEIGHT * placement.size / 100))
            return left, top if edge == 'top' else bottom - height, right - left, height
        left, top, right, bottom = self.work
        width, height = right - left, bottom - top
        margin = min(16, (min(width, height) - 1) // 2)
        scale = min(placement.size / 100, (width - 2 * margin) / WIDTH, (height - 2 * margin) / HEIGHT)
        width, height = max(1, round(WIDTH * scale)), max(1, round(HEIGHT * scale))
        if placement.origin is not None:
            horizontal, vertical = placement.origin
            return left + round(horizontal * (right - left - width)), top + round(vertical * (bottom - top - height)), width, height
        horizontal, vertical = POSITIONS[placement.corner]
        x = left + margin + round(horizontal * (right - left - 2 * margin - width))
        y = top + margin + round(vertical * (bottom - top - 2 * margin - height))
        return x, y, width, height

    def free_origin(self, placement, x, y):
        left, top, right, bottom = self.work
        _, _, width, height = self.overlay_bounds(placement)
        return (min(1, max(0, (x - left) / max(1, right - left - width))),
                min(1, max(0, (y - top) / max(1, bottom - top - height))))

    def snapped_origin(self, placement):
        left, top, right, bottom = self.work
        x, y, width, height = self.overlay_bounds(placement)
        edge_x = min((left, right - width), key=lambda edge: abs(x - edge))
        edge_y = min((top, bottom - height), key=lambda edge: abs(y - edge))
        return self.free_origin(placement, edge_x if abs(x - edge_x) <= SNAP_DISTANCE else x,
                                edge_y if abs(y - edge_y) <= SNAP_DISTANCE else y)

    def drawer_open_origin(self, placement):
        placement = replace(placement, drawer_full_edge=False)
        horizontal, vertical = placement.origin if placement.origin is not None else self.free_origin(
            placement, *self.overlay_bounds(placement)[:2])
        if placement.drawer in ('left', 'right'):
            return (1.0 if placement.drawer == 'right' else 0.0), vertical
        return horizontal, (1.0 if placement.drawer == 'bottom' else 0.0)

    def drawer_bounds(self, placement):
        left, top, right, bottom = self.drawer_area(placement)
        full_edge = placement.full_drawer_edge()
        if full_edge in ('left', 'right'):
            width = min(18, right - left)
            return left if full_edge == 'left' else right - width, top, width, bottom - top
        if full_edge:
            height = min(18, bottom - top)
            return left, top if full_edge == 'top' else bottom - height, right - left, height
        x, y, overlay_width, overlay_height = self.overlay_bounds(placement)
        if placement.drawer in ('top', 'bottom'):
            width, height = min(104, right - left), min(18, bottom - top)
            left = max(left, min(right - width, x + (overlay_width - width) // 2))
            return left, top if placement.drawer == 'top' else bottom - height, width, height
        width, height = min(18, right - left), min(104, bottom - top)
        x = left if placement.drawer == 'left' else right - width
        return x, max(top, min(bottom - height, y + (overlay_height - height) // 2)), width, height

    def identification_bounds(self):
        left, top, right, bottom = self.work
        width, height = min(520, right - left), min(104, bottom - top)
        return (left + right - width) // 2, (top + bottom - height) // 2, width, height


def monitor_key(device, interface):
    number = re.fullmatch(r'\\\\\.\\DISPLAY(\d+)', device, re.IGNORECASE)
    name = f'Display {number[1]}' if number else device
    if interface:
        return f'{name} [{sha256(interface.casefold().encode()).hexdigest()[:12]}]'
    return name


class WindowsDesktop:
    def __init__(self):
        import ctypes as ct
        from ctypes import wintypes as wt

        class MonitorInfo(ct.Structure):
            _fields_ = [('size', wt.DWORD), ('screen', wt.RECT), ('work', wt.RECT),
                        ('flags', wt.DWORD), ('device', ct.c_wchar * 32)]

        class DisplayDevice(ct.Structure):
            _fields_ = [('size', wt.DWORD), ('name', ct.c_wchar * 32), ('description', ct.c_wchar * 128),
                        ('flags', wt.DWORD), ('interface', ct.c_wchar * 128), ('key', ct.c_wchar * 128)]

        self.ct, self.wt = ct, wt
        self.monitor_info, self.display_device = MonitorInfo, DisplayDevice
        self.callback = ct.WINFUNCTYPE(wt.BOOL, wt.HANDLE, wt.HDC, ct.POINTER(wt.RECT), wt.LPARAM)
        self.user = user = ct.WinDLL('user32', use_last_error=True)
        user.EnumDisplayMonitors.argtypes = (wt.HDC, ct.POINTER(wt.RECT), self.callback, wt.LPARAM)
        user.EnumDisplayMonitors.restype = wt.BOOL
        user.GetMonitorInfoW.argtypes = (wt.HANDLE, ct.POINTER(MonitorInfo))
        user.GetMonitorInfoW.restype = wt.BOOL
        user.EnumDisplayDevicesW.argtypes = (wt.LPCWSTR, wt.DWORD, ct.POINTER(DisplayDevice), wt.DWORD)
        user.EnumDisplayDevicesW.restype = wt.BOOL
        user.GetAncestor.argtypes = (wt.HWND, wt.UINT)
        user.GetAncestor.restype = wt.HWND
        user.GetWindowLongW.argtypes = (wt.HWND, ct.c_int)
        user.GetWindowLongW.restype = wt.LONG
        user.SetWindowLongW.argtypes = (wt.HWND, ct.c_int, wt.LONG)
        user.SetWindowLongW.restype = wt.LONG
        user.SetWindowPos.argtypes = (wt.HWND, wt.HWND, ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.UINT)
        user.SetWindowPos.restype = wt.BOOL

    def enable_monitor_dpi(self):
        set_context = getattr(self.user, 'SetProcessDpiAwarenessContext', None)
        if set_context is not None:
            set_context.argtypes = (self.ct.c_void_p,)
            set_context.restype = self.wt.BOOL
            set_context(-4)  # Per-monitor v2, before creating any Tk windows.

    def monitors(self):
        result = {}

        @self.callback
        def collect(handle, _dc, _rect, _context):
            info = self.monitor_info(size=self.ct.sizeof(self.monitor_info))
            if self.user.GetMonitorInfoW(handle, self.ct.byref(info)):
                work = info.work
                if work.right > work.left and work.bottom > work.top:
                    device = self.display_device(size=self.ct.sizeof(self.display_device))
                    found = self.user.EnumDisplayDevicesW(info.device, 0, self.ct.byref(device), 1)
                    key = monitor_key(info.device, device.interface if found else '')
                    screen = info.screen
                    result[key] = Monitor(key, (work.left, work.top, work.right, work.bottom),
                                          (screen.left, screen.top, screen.right, screen.bottom))
            return True

        if not self.user.EnumDisplayMonitors(None, None, collect, 0):
            raise self.ct.WinError(self.ct.get_last_error())
        return result

    def handle(self, window):
        return self.user.GetAncestor(window.winfo_id(), 2) or window.winfo_id()

    def place(self, window, bounds):
        handle = self.handle(window)
        style = self.user.GetWindowLongW(handle, -20)
        self.user.SetWindowLongW(handle, -20, style | 0x08000080)  # No activation, no taskbar entry.
        if not self.user.SetWindowPos(handle, -1, *bounds, 0x10):  # Topmost, do not take focus.
            raise self.ct.WinError(self.ct.get_last_error())

    def show_window(self, window, bounds):
        window.geometry(f'{bounds[2]}x{bounds[3]}')
        window.update_idletasks()
        self.place(window, bounds)
        if window.state() == 'withdrawn':
            window.deiconify()
            window.update_idletasks()
            self.place(window, bounds)
