"""One Tk root for the process. A second interpreter fails to load tk.tcl on this machine."""

import pytest


@pytest.fixture(scope="session")
def tk_root():
    tk = pytest.importorskip("tkinter")
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()
