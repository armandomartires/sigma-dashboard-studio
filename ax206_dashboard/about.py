"""Facts for Settings → About. Values come from this install."""

from __future__ import annotations

import platform
import subprocess
import sys
from functools import lru_cache
from importlib.metadata import metadata, version
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]


def about_facts(update_channel: str) -> dict[str, str]:
    facts = dict(_install_facts())
    channel = "BETA" if str(update_channel).strip().lower() == "beta" else "STABLE"
    facts["version"] = f"{facts.pop('package_version')} · {channel}"
    return facts


def clear_about_cache() -> None:
    _install_facts.cache_clear()


def licence_lines() -> list[str]:
    """Short lines for the Licences dialog. Full licence texts stay in the packages."""

    lines = ["ax206-dashboard — no licence file in this project"]
    for name in ("pyusb", "libusb-package"):
        try:
            meta = metadata(name)
        except Exception:
            lines.append(f"{name} — not installed")
            continue
        found = meta.get("Version") or ""
        notice = _short_licence(meta)
        lines.append(f"{name} {found} — {notice}".rstrip())
    return lines


def package_version() -> str:
    try:
        return version("ax206-dashboard")
    except Exception:
        pass
    path = _ROOT / "pyproject.toml"
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("version") and "=" in line:
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return "0.1.0"


@lru_cache(maxsize=1)
def _install_facts() -> dict[str, str]:
    return {
        "package_version": package_version(),
        "build": _build_label(),
        "platform": _platform_label(),
        "host_agent": "NOT RUNNING",
        "usb_driver": _usb_driver_label(),
        "sensor_provider": "NOT CONNECTED",
    }


def _build_label() -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(_ROOT), "log", "-1", "--format=%cs %h"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "UNKNOWN"
    if done.returncode != 0:
        if "does not have any commits" in (done.stderr or "").lower():
            return "NO COMMITS"
        return "UNKNOWN"
    parts = (done.stdout or "").strip().split()
    if len(parts) != 2:
        return "UNKNOWN"
    return f"{parts[0]} · {parts[1].upper()}"


def _platform_label() -> str:
    machine = platform.machine().upper()
    if machine in {"AMD64", "X86_64"}:
        arch = "X64"
    elif machine in {"ARM64", "AARCH64"}:
        arch = "ARM64"
    else:
        arch = machine or "UNKNOWN"
    if sys.platform == "win32":
        build = sys.getwindowsversion().build
        if build >= 22000:
            name = "WINDOWS 11"
        elif build >= 10240:
            name = "WINDOWS 10"
        else:
            name = "WINDOWS"
        return f"{name} · {arch}"
    return f"{platform.system().upper()} · {arch}"


def _usb_driver_label() -> str:
    try:
        import ctypes

        import libusb_package

        backend = libusb_package.get_libusb1_backend()
        if backend is None:
            return "LIBUSB UNAVAILABLE"

        class Version(ctypes.Structure):
            _fields_ = (
                ("major", ctypes.c_uint16),
                ("minor", ctypes.c_uint16),
                ("micro", ctypes.c_uint16),
                ("nano", ctypes.c_uint16),
                ("rc", ctypes.c_char_p),
                ("describe", ctypes.c_char_p),
            )

        reader = backend.lib.libusb_get_version
        reader.restype = ctypes.POINTER(Version)
        found = reader().contents
        return f"LIBUSB {found.major}.{found.minor}.{found.micro}"
    except Exception:
        return "LIBUSB UNAVAILABLE"


def _short_licence(meta) -> str:
    text = meta.get("License-Expression") or meta.get("License") or ""
    text = " ".join(str(text).split())
    if not text or len(text) > 80:
        return "see the package metadata"
    return text
