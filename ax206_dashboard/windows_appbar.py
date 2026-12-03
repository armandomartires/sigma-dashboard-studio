"""Reserve Windows work area for an open desktop drawer."""


ABM_NEW, ABM_REMOVE, ABM_QUERYPOS, ABM_SETPOS = range(4)
ABM_WINDOWPOSCHANGED = 9
ABN_POSCHANGED = 1
EDGES = {'left': 0, 'top': 1, 'right': 2, 'bottom': 3}


class AppBar:
    def __init__(self, desktop, window):
        ct, wt = desktop.ct, desktop.wt
        self.ct, self.wt = ct, wt
        self.window = desktop.handle(window)
        self.dirty = True
        self.request = self.approved = None

        class AppBarData(ct.Structure):
            _fields_ = [('size', wt.DWORD), ('window', wt.HWND), ('message', wt.UINT),
                        ('edge', wt.UINT), ('rect', wt.RECT), ('param', wt.LPARAM)]

        user = desktop.user
        user.RegisterWindowMessageW.argtypes = (wt.LPCWSTR,)
        user.RegisterWindowMessageW.restype = wt.UINT
        self.message = user.RegisterWindowMessageW('SigmaRecon.AX206.Overlay.AppBar')
        if not self.message:
            raise ct.WinError(ct.get_last_error())
        shell = ct.WinDLL('shell32', use_last_error=True)
        self.send = shell.SHAppBarMessage
        self.send.argtypes = (wt.DWORD, ct.POINTER(AppBarData))
        self.send.restype = ct.c_size_t
        self.data = AppBarData(ct.sizeof(AppBarData), self.window, self.message)

        self.controls = controls = ct.WinDLL('comctl32', use_last_error=True)
        procedure = ct.WINFUNCTYPE(ct.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM,
                                   ct.c_size_t, ct.c_size_t)
        controls.SetWindowSubclass.argtypes = (wt.HWND, procedure, ct.c_size_t, ct.c_size_t)
        controls.SetWindowSubclass.restype = wt.BOOL
        controls.RemoveWindowSubclass.argtypes = (wt.HWND, procedure, ct.c_size_t)
        controls.RemoveWindowSubclass.restype = wt.BOOL
        controls.DefSubclassProc.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
        controls.DefSubclassProc.restype = ct.c_ssize_t

        @procedure
        def notify(hwnd, message, wparam, lparam, _id, _data):
            if message == self.message and wparam == ABN_POSCHANGED:
                self.dirty = True
                return 0
            return controls.DefSubclassProc(hwnd, message, wparam, lparam)

        self.notify = notify
        if not controls.SetWindowSubclass(self.window, notify, 1, 0):
            raise ct.WinError(ct.get_last_error())
        if not self.send(ABM_NEW, ct.byref(self.data)):
            controls.RemoveWindowSubclass(self.window, notify, 1)
            raise OSError('Windows did not register the overlay appbar.')

    def reserve(self, edge, screen, depth):
        request = edge, screen, depth
        if request == self.request and not self.dirty:
            return self.approved
        self.dirty = False
        self.data.edge = EDGES[edge]
        self.data.rect = self.wt.RECT(*screen)
        self.send(ABM_QUERYPOS, self.ct.byref(self.data))
        rect = self.data.rect
        if edge in ('left', 'right'):
            depth = max(1, min(depth, rect.right - rect.left - 1))
            if edge == 'left':
                rect.right = rect.left + depth
            else:
                rect.left = rect.right - depth
        else:
            depth = max(1, min(depth, rect.bottom - rect.top - 1))
            if edge == 'top':
                rect.bottom = rect.top + depth
            else:
                rect.top = rect.bottom - depth
        candidate = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
        if self.approved != candidate or request != self.request:
            self.send(ABM_SETPOS, self.ct.byref(self.data))
        self.request = request
        self.approved = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
        return self.approved

    def moved(self):
        self.send(ABM_WINDOWPOSCHANGED, self.ct.byref(self.data))

    def close(self):
        self.send(ABM_REMOVE, self.ct.byref(self.data))
        self.controls.RemoveWindowSubclass(self.window, self.notify, 1)
