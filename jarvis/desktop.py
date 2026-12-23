"""Typing, shortcuts, files, screen, notes and memory."""
import ctypes
import io
import json
import os
import subprocess
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from . import config
from .toolkit import tool

MEMORY = config.HOME / "memory.json"
user32 = ctypes.windll.user32


class _Keyboard(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    class _Union(ctypes.Union):
        _fields_ = [("keyboard", _Keyboard), ("padding", ctypes.c_byte * 32)]
    _fields_ = [("type", wintypes.DWORD), ("union", _Union)]


def _send(events: list[tuple[int, int, int]]):
    """events: (virtual key, unicode character, flags)"""
    inputs = (_Input * len(events))()
    for item, (vk, char, flags) in zip(inputs, events):
        item.type = 1
        item.union.keyboard = _Keyboard(vk, char, flags, 0, 0)
    user32.SendInput(len(inputs), inputs, ctypes.sizeof(_Input))


WIN, CTRL, ALT, SHIFT, TAB = 0x5B, 0x11, 0x12, 0x10, 0x09
SHORTCUTS = {
    "copy": (CTRL, ord("C")), "paste": (CTRL, ord("V")), "cut": (CTRL, ord("X")), "undo": (CTRL, ord("Z")),
    "redo": (CTRL, ord("Y")), "select_all": (CTRL, ord("A")), "save": (CTRL, ord("S")), "find": (CTRL, ord("F")),
    "new_tab": (CTRL, ord("T")), "close_tab": (CTRL, ord("W")), "reopen_tab": (CTRL, SHIFT, ord("T")),
    "next_tab": (CTRL, TAB), "refresh": (0x74,), "full_screen": (0x7A,), "escape": (0x1B,),
    "scroll_down": (0x22,), "scroll_up": (0x21,), "show_desktop": (WIN, ord("D")), "switch_window": (ALT, TAB),
    "maximise_window": (WIN, 0x26), "minimise_window": (WIN, 0x28), "snap_left": (WIN, 0x25), "snap_right": (WIN, 0x27),
}


@tool
def press_shortcut(name: str) -> str:
    """Press a keyboard shortcut in the window the user has in front.

    Args:
        name: One of copy, paste, cut, undo, redo, select_all, save, find, new_tab, close_tab, reopen_tab, next_tab, refresh, full_screen, escape, scroll_down, scroll_up, show_desktop, switch_window, maximise_window, minimise_window, snap_left, snap_right.
    """
    keys = SHORTCUTS.get(name)
    if not keys:
        return f"FAILED: unknown shortcut. Use one of {', '.join(SHORTCUTS)}."
    _send([(k, 0, 0) for k in keys] + [(k, 0, 2) for k in reversed(keys)])
    return "Done."


@tool
def type_text(text: str) -> str:
    """Type text where the user's cursor is, for dictation. It never presses Enter, so nothing gets sent.

    Args:
        text: Exactly what to type, with punctuation.
    """
    units = " ".join(text.split()).encode("utf-16-le")
    codes = [int.from_bytes(units[i:i + 2], "little") for i in range(0, len(units), 2)]
    for code in codes:
        _send([(0, code, 4), (0, code, 6)])     # 4 = unicode, 2 = key up
        time.sleep(0.002)
    return "Typed it. The user has to press Enter or send it themselves."


# Opening these can't run a program, unlike .exe, .bat or .lnk.
SAFE_FILES = set(".pdf .doc .docx .odt .rtf .txt .md .csv .xls .xlsx .ppt .pptx .png .jpg .jpeg .gif .webp .bmp .heic "
                 ".mp3 .wav .m4a .flac .ogg .mp4 .mov .mkv .avi .webm .psd .rbxl .rbxlx .blend .fbx .obj .stl .glb".split())


def _folders() -> dict[str, Path]:
    home = Path.home()
    found = {}
    for name in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
        for base in (home / "OneDrive", home):
            if (base / name).is_dir():
                found[name.lower()] = base / name
                break
    return found


def _find(name: str) -> list[Path]:
    words, found, give_up = name.lower().split(), [], time.time() + 4
    for folder in _folders().values():
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if not d.startswith((".", "node_modules", "__pycache__"))]
            for file in files:
                path = Path(root, file)
                if path.suffix.lower() in SAFE_FILES and all(w in file.lower() for w in words):
                    found.append(path)
            if time.time() > give_up:
                break
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


@tool
def open_file(name: str) -> str:
    """Find and open the newest matching document, picture, song or video, or open a personal folder.

    Args:
        name: Words from the file name such as "maths homework", or a folder: desktop, documents, downloads, pictures, music or videos.
    """
    folders = _folders()
    key = name.lower().removesuffix(" folder").removeprefix("my ").strip()
    if key in folders:
        os.startfile(folders[key])
        return f"Opened the {key} folder."
    matches = _find(key)
    if not matches:
        return f"FAILED: no file in your personal folders has {name!r} in its name."
    os.startfile(matches[0])
    others = f" Other matches: {', '.join(p.name for p in matches[1:4])}." if matches[1:] else ""
    return f"Opened {matches[0].name}.{others}"


@tool
def take_note(text: str) -> str:
    """Add a line to the user's notes file, "Jarvis notes" in Documents.

    Args:
        text: The note.
    """
    path = _folders().get("documents", Path.home()) / "Jarvis notes.txt"
    with path.open("a", encoding="utf-8") as file:
        file.write(f"{datetime.now():%Y-%m-%d %H:%M}  {text}\n")
    return "Noted."


def memories() -> list[str]:
    try:
        return json.loads(MEMORY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


@tool
def remember(fact: str) -> str:
    """Remember something about the user for all future conversations. Only when they ask, or tell you a lasting
    preference such as their name or home town. Never passwords or card numbers.

    Args:
        fact: One short sentence, e.g. "The user lives in Leeds."
    """
    MEMORY.write_text(json.dumps([*memories(), fact][-60:], indent=1, ensure_ascii=False), encoding="utf-8")
    return "Remembered."


@tool
def forget(about: str) -> str:
    """Delete remembered facts that mention something.

    Args:
        about: A word or phrase in the facts to delete.
    """
    kept = [m for m in memories() if about.lower() not in m.lower()]
    gone = len(memories()) - len(kept)
    MEMORY.write_text(json.dumps(kept, indent=1, ensure_ascii=False), encoding="utf-8")
    return f"Forgot {gone} thing(s)." if gone else f"FAILED: nothing remembered mentions {about!r}."


@tool
def set_brightness(percent: int) -> str:
    """Set the laptop screen's brightness.

    Args:
        percent: From 0 to 100.
    """
    percent = max(0, min(100, percent))
    done = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "$ErrorActionPreference='Stop'; Invoke-CimMethod -InputObject (Get-CimInstance -Namespace root/WMI "
         f"-ClassName WmiMonitorBrightnessMethods) -MethodName WmiSetBrightness -Arguments @{{Timeout=0;Brightness={percent}}}"],
        capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
    return "FAILED: this screen's brightness can't be changed." if done.returncode else f"Brightness is {percent} percent."


@tool
def read_clipboard() -> str:
    """Read the text the user last copied. Only when they ask about it, e.g. "summarise what I copied"."""
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"],
                         capture_output=True, encoding="utf-8", errors="replace", timeout=15, creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return out.strip()[:12000] or "FAILED: no text has been copied."


def screen_jpeg() -> bytes:
    """The main screen, shrunk to keep it quick."""
    from PIL import ImageGrab
    picture = ImageGrab.grab().convert("RGB")
    picture.thumbnail((1600, 1600))
    data = io.BytesIO()
    picture.save(data, "JPEG", quality=80)
    return data.getvalue()


DESKTOP_TOOLS = [press_shortcut, type_text, open_file, take_note, remember, forget, set_brightness, read_clipboard]
