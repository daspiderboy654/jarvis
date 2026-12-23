"""Asks GitHub once a day whether there is a newer Jarvis. He never installs it himself."""
import json
import re
import threading
import time
import urllib.request

from . import __version__

LATEST = "https://api.github.com/repos/daspiderboy654/jarvis/releases/latest"
PAGE = "https://github.com/daspiderboy654/jarvis/releases/latest"


def number(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


def newer() -> str | None:
    request = urllib.request.Request(LATEST, headers={"User-Agent": "jarvis-voice-assistant"})
    with urllib.request.urlopen(request, timeout=10) as answer:
        latest = str(json.load(answer).get("tag_name", ""))
    return latest.lstrip("v") if number(latest) > number(__version__) else None


def watch(found):
    def work():
        while True:
            try:
                if version := newer():
                    return found(version)
            except (OSError, ValueError):
                pass        # no internet, or no release yet
            time.sleep(24 * 3600)
    threading.Thread(target=work, daemon=True).start()
