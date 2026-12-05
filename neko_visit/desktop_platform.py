"""Operating-system parts of the desktop visit companion."""

from __future__ import annotations

import ast
import ctypes
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse


def desktop_error() -> str | None:
    if sys.platform == "win32":
        return None
    if sys.platform == "linux" and os.environ.get("XDG_SESSION_TYPE") != "wayland" and os.environ.get("DISPLAY"):
        return None
    return "neko-visit 目前支援 Windows 桌面與 Linux X11 工作階段。"


def discover_wallpaper() -> Path | None:
    candidate = os.environ.get("NEKO_VISIT_WALLPAPER")
    if candidate and Path(candidate).is_file():
        return Path(candidate)
    if sys.platform == "win32":
        return _windows_wallpaper()
    if sys.platform == "linux":
        return _gnome_wallpaper()
    return None


def _windows_wallpaper() -> Path | None:
    # SPI_GETDESKWALLPAPER returns a local file; slideshow or dynamic backgrounds
    # may return no usable path, in which case the user chooses an image in the UI.
    buffer = ctypes.create_unicode_buffer(260)
    if not ctypes.windll.user32.SystemParametersInfoW(0x0073, len(buffer), buffer, 0):  # type: ignore[attr-defined]
        return None
    path = Path(buffer.value)
    return path if buffer.value and path.is_file() else None


def _gnome_wallpaper() -> Path | None:
    try:
        result = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.background", "picture-uri"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        uri = ast.literal_eval(result.stdout.strip())
        if isinstance(uri, str) and uri.startswith("file://"):
            path = Path(unquote(urlparse(uri).path))
            if path.is_file():
                return path
    except (OSError, ValueError, SyntaxError, subprocess.TimeoutExpired):
        pass
    return None


def register_windows_protocol(executable: Path) -> None:
    """Register temineko:// for this Windows user, without administrator rights."""
    if sys.platform != "win32":
        return
    import winreg

    root = r"Software\Classes\temineko"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, root, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL:TemiNeko Visit")
        winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, root + r"\shell\open\command", 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f'"{executable.resolve()}" "%1"')


def capture_bounds(rect: tuple[int, int, int, int], origin: tuple[int, int], scale: float) -> dict[str, int]:
    """Map a Qt screen-local rectangle to MSS's native desktop coordinates."""
    x, y, width, height = rect
    return {
        "left": origin[0] + round(x * scale),
        "top": origin[1] + round(y * scale),
        "width": max(1, round(width * scale)),
        "height": max(1, round(height * scale)),
    }
