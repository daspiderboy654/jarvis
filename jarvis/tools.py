"""What Jarvis can do on this PC. Add a function with @tool and list it in build_tools()."""
import ctypes
import difflib
import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

import psutil

from . import hub
from .desktop import DESKTOP_TOOLS, _folders
from .lookup import LOOKUP_TOOLS
from .names import build_keyword_tools, resolve
from .phone import PHONE_TOOLS
from .links import build_link_tools
from .messages import build_message_tools
from .phrases import build_phrase_tools
from .planner import build_planner_tools
from .screen import build_screen_tools
from .toolkit import tool
from .web import open_url, youtube_url

NO_WINDOW = subprocess.CREATE_NO_WINDOW


class Apps:
    """Everything in the Start menu, including Store apps."""

    def __init__(self):
        self.by_name: dict[str, str] = {}
        self.ready = threading.Event()
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                capture_output=True, encoding="utf-8", timeout=30, creationflags=NO_WINDOW).stdout
            apps = json.loads(out)
            self.by_name = {a["Name"]: a["AppID"] for a in ([apps] if isinstance(apps, dict) else apps)}
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            print(f"(could not list your apps: {e})")
        self.ready.set()

    def exact(self, wanted: str) -> str | None:
        self.ready.wait(10)
        key = _simplify(wanted)
        return next((n for n in self.by_name if key and _simplify(n) == key), None)

    def starting(self, wanted: str) -> str | None:
        """For names that go on to give a version, such as "Blender 5.3"."""
        names = [n for n in self.by_name if _simplify(n).startswith(_simplify(wanted) + " ")]
        return min(names, key=len, default=None)

    def find(self, wanted: str) -> tuple[str | None, list[str]]:
        """Returns (match, suggestions)."""
        self.ready.wait(10)
        key = _simplify(wanted)
        names = {_simplify(n): n for n in self.by_name}
        if not key:
            return None, []
        if key in names:
            return names[key], []
        words = key.split()
        contains = sorted((n for s, n in names.items() if all(w in s.split() for w in words)), key=len)
        # "Uninstall X" or "X Help" is never what someone means by "open X"
        extras = re.compile(r"uninstall|help|website|documentation|manual|release notes|reset|support|faq|updater|reporter", re.I)
        contains = [n for n in contains if not extras.search(n) or extras.search(key)]
        if contains:
            return contains[0], []
        close = difflib.get_close_matches(key, names, n=3, cutoff=0.6)
        if close and difflib.SequenceMatcher(None, key, close[0]).ratio() >= 0.85:
            return names[close[0]], []
        return None, [names[c] for c in close]


def _simplify(name: str) -> str:
    return " ".join(re.findall(r"[a-z0-9+#]+", name.lower()))


class Timers:
    def __init__(self, announce):
        self.announce = announce
        self.active: dict[str, tuple[threading.Timer, float]] = {}
        self.lock = threading.Lock()

    def start(self, seconds: float, label: str):
        with self.lock:
            if label in self.active:
                self.active.pop(label)[0].cancel()
            timer = threading.Timer(seconds, self._ring, [label])
            timer.daemon = True
            self.active[label] = (timer, time.time() + seconds)
            timer.start()

    def _ring(self, label: str):
        with self.lock:
            if self.active.pop(label, None) is None:
                return
        self.announce(f"Sir, your {label} is up." if "timer" in label else f"Sir, a reminder: {label}.")

    def remaining(self) -> dict[str, int]:
        with self.lock:
            return {name: max(0, round(end - time.time())) for name, (_, end) in self.active.items()}

    def cancel(self, label: str) -> bool:
        with self.lock:
            entry = self.active.pop(label, None)
        if entry:
            entry[0].cancel()
        return bool(entry)


MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


def _press(key: int):
    ctypes.windll.user32.keybd_event(key, 0, 0, 0)
    ctypes.windll.user32.keybd_event(key, 0, 2, 0)


def _volume():
    import comtypes
    from pycaw.pycaw import AudioUtilities
    comtypes.CoInitialize()
    return AudioUtilities.GetSpeakers().EndpointVolume


def _windows_of(name: str) -> dict[int, str]:
    """Visible top-level windows whose program or title matches."""
    user32, key, found = ctypes.windll.user32, _simplify(name), {}

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def visit(hwnd, _):
        length = user32.GetWindowTextLengthW(ctypes.c_void_p(hwnd))
        if not length or not user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
            return True
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(ctypes.c_void_p(hwnd), title, length + 1)
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
        try:
            program = _simplify(psutil.Process(pid.value).name().removesuffix(".exe"))
        except psutil.Error:
            program = ""
        # Titles usually end with the app's name: "notes.txt - Notepad"
        app_title = _simplify(re.split(r"\s[-–—|]\s", title.value)[-1])
        if program != "explorer" and key and (key == program or key == app_title
                                              or key.replace(" ", "") == program.replace(" ", "")):
            found[hwnd] = title.value
        return True

    user32.EnumWindows(visit, None)
    return found


UNFINISHED = {".crdownload", ".part", ".partial", ".opdownload", ".download"}


def build_tools(apps, announce, ask_deep, ask_about_screen, point_at, ask_web, find_pages=lambda what: []):
    """announce(text) speaks out of turn; ask_deep(question) thinks for longer; ask_web(question) searches the web; find_pages(what) gives [(title, address)];
    ask_about_screen(question) and point_at(what, picture) send the AI a picture of the screen."""
    timers = hub.timers = Timers(announce)

    @tool
    def open_app(name: str) -> str:
        """Open a program or website by name or by the user's keyword for it.

        Args:
            name: The name as the user said it, e.g. "Spotify", "File Explorer" or "yt".
        """
        found = resolve(name, apps)
        if found and found[1] == "site":
            return open_url(found[2])
        match = found[0] if found else None
        if not match:
            _, suggestions = apps.find(name)
            hint = f" Similar: {', '.join(suggestions)}." if suggestions else ""
            return f"FAILED: no installed app called {name!r}.{hint}"
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{apps.by_name[match]}"])
        return f"Opened {match}."

    @tool
    def close_app(name: str) -> str:
        """Ask a program's windows to close, like clicking the X. It can still ask about unsaved work.

        Args:
            name: The program's name, e.g. "Notepad".
        """
        windows = _windows_of(name)
        if not windows and (found := resolve(name, apps)) and found[1] == "app":
            program = apps.by_name[found[2]]
            windows = _windows_of(found[2]) or (_windows_of(Path(program).stem) if program.lower().endswith(".exe") else {})
        if not windows:
            return f"FAILED: no open window belongs to {name!r}."
        for hwnd in windows:
            ctypes.windll.user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, 0, 0)   # WM_CLOSE
        return f"Asked {len(windows)} window(s) to close: {', '.join(windows.values())}"

    @tool
    def switch_to_app(name: str) -> str:
        """Bring a program that is already open to the front.

        Args:
            name: The program's name, e.g. "Discord".
        """
        user32 = ctypes.windll.user32
        windows = _windows_of(name)
        if not windows and (found := resolve(name, apps)) and found[1] == "app":
            windows = _windows_of(found[2])
        if not windows:
            return f"FAILED: no open window belongs to {name!r}. Use open_app to start it."
        window = ctypes.c_void_p(next(iter(windows)))
        if user32.IsIconic(window):
            user32.ShowWindow(window, 9)        # restore
        _press(0x12)        # Windows only lets a program change the front window just after a key press
        user32.SetForegroundWindow(window)
        time.sleep(0.15)
        front = user32.GetForegroundWindow()
        return f"{windows[window.value]} is in front." if front == window.value else "FAILED: Windows wouldn't bring it to the front."

    @tool
    def open_website(url: str, browser: str | None = None) -> str:
        """Open a page. To search or find something on a site, use that site's search address.

        Args:
            url: Full address starting with https://
            browser: Only if the user names one: brave, chrome, edge, firefox or opera.
        """
        return open_url(url, browser)

    @tool
    def play_on_youtube(query: str) -> str:
        """Find a song or video on YouTube and start playing it.

        Args:
            query: What to play, e.g. "Blinding Lights The Weeknd".
        """
        open_url(youtube_url(query))
        return f"Playing the top result for {query}."

    @tool
    def control_media(action: str) -> str:
        """Control whatever music or video is playing.

        Args:
            action: One of play_pause, next, previous, stop.
        """
        if action not in MEDIA_KEYS:
            return f"FAILED: action must be one of {', '.join(MEDIA_KEYS)}."
        _press(MEDIA_KEYS[action])
        return "Done."

    @tool
    def set_volume(level: int | None = None, change: int | None = None, mute: bool | None = None) -> str:
        """Set, change, mute or read the PC's volume. With no arguments it only reports the volume.

        Args:
            level: Exact volume from 0 to 100.
            change: Amount to add, negative to turn down. "A bit" is about 10.
            mute: true to mute, false to unmute.
        """
        volume = _volume()
        now = round(volume.GetMasterVolumeLevelScalar() * 100)
        if level is not None or change is not None:
            now = max(0, min(100, level if level is not None else now + change))
            volume.SetMasterVolumeLevelScalar(now / 100, None)
        if mute is not None:
            volume.SetMute(int(mute), None)
        return f"Volume is {now} percent{', muted' if volume.GetMute() else ''}."

    @tool
    def set_timer(seconds: int, label: str) -> str:
        """Start a countdown or short reminder that is spoken aloud. It is lost if Jarvis is closed, so use
        add_to_calendar for anything with a clock time or more than an hour away.

        Args:
            seconds: How long from now, in seconds.
            label: "10 minute timer", "pasta timer", or what to be reminded of, e.g. "call Mum".
        """
        if not 1 <= seconds <= 7 * 86400:
            return "FAILED: the time must be between one second and seven days."
        timers.start(seconds, label)
        return f"Started: {label}."

    @tool
    def check_timers(cancel: str | None = None) -> str:
        """List running timers and reminders, or cancel one.

        Args:
            cancel: Label of the one to cancel. Leave out to only list them.
        """
        if cancel and not timers.cancel(cancel):
            return f"FAILED: nothing called {cancel!r}. Running, in seconds left: {timers.remaining()}"
        return f"Running, in seconds left: {timers.remaining() or 'none'}"

    @tool
    def take_screenshot() -> str:
        """Save a picture of the screen to the Pictures folder. You cannot see the picture yourself."""
        from PIL import ImageGrab
        folder = Path.home() / "Pictures" / "Jarvis"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"screenshot {datetime.now():%Y-%m-%d %H.%M.%S}.png"
        ImageGrab.grab(all_screens=True).save(path)
        return f"Saved to Pictures, Jarvis folder, as {path.name}."

    @tool
    def pc_status() -> str:
        """Battery, processor, memory and disk usage of this PC."""
        battery, memory = psutil.sensors_battery(), psutil.virtual_memory()
        power = f"battery {battery.percent:.0f}% ({'charging' if battery.power_plugged else 'unplugged'}), " if battery else ""
        disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        return (f"{power}CPU {psutil.cpu_percent(0.3):.0f}%, memory {memory.percent:.0f}% of "
                f"{memory.total / 2**30:.0f} GB, {disk.free / 2**30:.0f} GB free on disk")

    @tool
    def lock_pc() -> str:
        """Lock the screen."""
        return "Locked." if ctypes.windll.user32.LockWorkStation() else "FAILED: Windows refused to lock."

    @tool
    def think_hard(question: str) -> str:
        """Consult a slower, more careful version of yourself. Use it for hard reasoning,
        maths, planning, comparisons or advice where a quick answer could be wrong. Takes several seconds, so never for simple sums or facts.

        Args:
            question: The full question with all the context needed; it cannot see this conversation.
        """
        return ask_deep(question)

    @tool
    def look_at_screen(question: str) -> str:
        """Look at what is on the user's screen. Only when they ask about something they are looking at.

        Args:
            question: What to find out, e.g. "What does this error mean?"
        """
        return ask_about_screen(question)

    @tool
    def search_web(question: str) -> str:
        """Search the web. Use it for anything current or that you aren't sure of: prices, opening times, results,
        fixtures, releases, reviews, how to fix something, who holds a job now.

        Args:
            question: A full question that makes sense by itself, with names and places filled in.
        """
        return ask_web(question)

    @tool
    def tell_me_when_download_finishes() -> str:
        """Watch the downloads now in progress and tell the user aloud when they are done."""
        folder = _folders().get("downloads")
        started = {p for p in folder.iterdir() if p.suffix.lower() in UNFINISHED} if folder else set()
        if not started:
            return "FAILED: nothing is downloading in the Downloads folder."
        before = set(folder.iterdir())

        def watch():
            end = time.time() + 12 * 3600
            while time.time() < end and any(p.exists() for p in started):
                time.sleep(2)
            if time.time() < end:
                new = [p for p in folder.iterdir() if p not in before or p in {s.with_suffix("") for s in started}]
                announce("Sir, your download has finished." if new else "Sir, that download has stopped without finishing.")
        threading.Thread(target=watch, daemon=True).start()
        return "Watching it."

    @tool
    def conversation_mode(on: bool) -> str:
        """Keep listening after each answer, so the user can talk without saying "Hey Jarvis" every time.

        Args:
            on: true when they want to chat or talk for a while, false when they are done.
        """
        hub.hands_free = on
        return "On. It ends when they say \"that's all\" or go quiet." if on else "Off."

    @tool
    def more_abilities() -> str:
        """Get the rest of your tools, when none of these fits what the user wants. You have others for reminders, calendar,
        lists, timers, routines, files, notes, closing and switching apps, scrolling, typing, keyboard shortcuts, news,
        PC status, brightness, screenshots, locking, keywords, memory and the user's phone."""
        return "You have all of your tools now. Carry on with the request."

    return [open_app, close_app, switch_to_app, open_website, play_on_youtube, control_media, set_volume, set_timer, check_timers,
            take_screenshot, pc_status, lock_pc, think_hard,
            look_at_screen, search_web, tell_me_when_download_finishes, conversation_mode, more_abilities,
            *build_link_tools(find_pages), *build_message_tools(lambda name: open_app.call({"name": name})), *build_screen_tools(point_at), *LOOKUP_TOOLS, *DESKTOP_TOOLS, *PHONE_TOOLS, *build_keyword_tools(apps),
            *build_phrase_tools(apps), *build_planner_tools(announce)]
