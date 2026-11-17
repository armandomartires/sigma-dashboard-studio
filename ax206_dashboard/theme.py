"""SIGMAorbital 4.3.0 colours for the desktop studio.

Night ops is the dark theme. Daylight is the light theme. High contrast is
the accessibility theme. System follows the Windows app theme, and Windows
high contrast when that mode is on. Values for Night ops and Daylight are
the brand kit tokens.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

CHOICES = ("light", "dark", "system", "contrast")


@dataclass(frozen=True)
class Palette:
    name: str
    void: str
    bg: str
    surface: str
    raised: str
    line: str
    line_strong: str
    text3: str
    text2: str
    text1: str
    white: str
    cyan: str
    amber: str
    red: str

    def pairs(self) -> dict[str, str]:
        return {
            "void": self.void,
            "bg": self.bg,
            "surface": self.surface,
            "raised": self.raised,
            "line": self.line,
            "line_strong": self.line_strong,
            "text3": self.text3,
            "text2": self.text2,
            "text1": self.text1,
            "white": self.white,
            "cyan": self.cyan,
            "amber": self.amber,
            "red": self.red,
        }


NIGHT = Palette(
    "dark",
    void="#07080a",
    bg="#0e1013",
    surface="#15181c",
    raised="#1c2026",
    line="#3a4048",
    line_strong="#6b737d",
    text3="#7e8790",
    text2="#b4bbc2",
    text1="#e8ecef",
    white="#ffffff",
    cyan="#7fe7ff",
    amber="#ffc857",
    red="#ff5a5f",
)

DAYLIGHT = Palette(
    "light",
    void="#dfe2dc",
    bg="#eceee9",
    surface="#f6f7f4",
    raised="#ffffff",
    line="#b4b8b1",
    line_strong="#7a808a",
    text3="#5c626b",
    text2="#3d434b",
    text1="#101215",
    white="#000000",
    cyan="#00708a",
    amber="#8a5a00",
    red="#b8360a",
)

CONTRAST = Palette(
    "contrast",
    void="#000000",
    bg="#050505",
    surface="#101010",
    raised="#1a1a1a",
    line="#bdbdbd",
    line_strong="#ffffff",
    text3="#8d8d8d",
    text2="#d6d6d6",
    text1="#f7f7f7",
    white="#fff4c2",
    cyan="#5ce1ff",
    amber="#ffd000",
    red="#ff4b4b",
)


def palette_for(
    choice: str,
    *,
    system_is_light: bool | None = None,
    high_contrast: bool | None = None,
) -> Palette:
    name = _choice(choice)
    if name == "contrast":
        return CONTRAST
    if name == "system":
        # A caller that pins system_is_light is simulating the colour theme.
        # High contrast is read from Windows only on the unpinned path, unless
        # the caller passes high_contrast itself.
        if high_contrast is None and system_is_light is None:
            high_contrast = windows_high_contrast()
        if high_contrast:
            return CONTRAST
        light = windows_apps_use_light() if system_is_light is None else system_is_light
        name = "light" if light else "dark"
    return DAYLIGHT if name == "light" else NIGHT


def _choice(choice: str) -> str:
    name = choice.strip().lower()
    if name not in CHOICES:
        raise ValueError("theme must be light, dark, system, or contrast")
    return name


def register_brand_fonts() -> None:
    """Load the kit's desktop fonts for this process. Tk then sees the family names."""

    if sys.platform != "win32":
        return
    import ctypes

    folder = Path(__file__).with_name("fonts")
    if not folder.is_dir():
        return
    gdi = ctypes.windll.gdi32
    for path in folder.glob("*.ttf"):
        gdi.AddFontResourceExW(str(path), 0x10, 0)


def windows_high_contrast() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    class HighContrast(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("dwFlags", wintypes.DWORD),
            ("lpszDefaultScheme", wintypes.LPWSTR),
        ]

    info = HighContrast()
    info.cbSize = ctypes.sizeof(info)
    # SPI_GETHIGHCONTRAST. HCF_HIGHCONTRASTON is the low bit.
    found = ctypes.windll.user32.SystemParametersInfoW(0x0042, info.cbSize, ctypes.byref(info), 0)
    if not found:
        return False
    return bool(info.dwFlags & 0x1)


def windows_apps_use_light() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _kind = winreg.QueryValueEx(key, "AppsUseLightTheme")
    except OSError:
        return False
    return bool(value)
