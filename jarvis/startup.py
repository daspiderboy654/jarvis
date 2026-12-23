"""Shortcuts and the few choices made in the menu."""
import json
import os
import sys
from pathlib import Path

import comtypes.client

from . import config

FILE = config.HOME / "menu.json"
ICON = config.HOME / "jarvis.ico"
PROGRAMS = Path(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs")


def _all() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load(name: str, default):
    return _all().get(name, default)


def save(name: str, value):
    FILE.write_text(json.dumps({**_all(), name: value}, indent=1), encoding="utf-8")


def install(icon, start_with_windows: bool):
    """Put Jarvis in the Start menu, and in the Startup folder if wanted."""
    if not ICON.exists():
        icon.pixmap(256, 256).save(str(ICON), "ICO")
    shortcut(PROGRAMS / "Jarvis.lnk")
    at_login = PROGRAMS / "Startup" / "Jarvis.lnk"
    if start_with_windows:
        shortcut(at_login)
    else:
        at_login.unlink(missing_ok=True)


def shortcut(path: Path):
    link = comtypes.client.CreateObject("WScript.Shell", dynamic=True).CreateShortcut(str(path))
    link.TargetPath = str(Path(sys.prefix, "Scripts", "pythonw.exe"))
    link.Arguments = "-m jarvis"
    link.WorkingDirectory = str(Path(__file__).parents[1])
    link.IconLocation = str(ICON)
    link.Description = "Jarvis voice assistant"
    link.Save()
