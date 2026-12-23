"""Keywords: short names for apps and websites, such as "yt" for YouTube.

The user's own are in keywords.txt, one per line as "keyword = app, website or address"."""
import re

from . import config
from .toolkit import tool
from .web import SITES

FILE = config.HOME / "keywords.txt"
START = """# Your keywords for Jarvis, one per line:   keyword = app, website or address
# Say "Hey Jarvis, open <keyword>". Changes work as soon as you save this file.
# Examples (remove the # to use one):
# homework = https://classroom.google.com
# editing = CapCut
"""

# Keyword: what it opens. Ones for apps that aren't installed are skipped.
BUILT_IN = {
    # apps
    "roblox": "Roblox Player", "studio": "Roblox Studio", "rs": "Roblox Studio", "chrome": "Google Chrome",
    "opera": "Opera GX Browser", "opera gx": "Opera GX Browser", "edge": "Microsoft Edge", "browser": "Brave",
    "music": "Spotify", "minecraft": "Minecraft Launcher", "bedrock": "Minecraft for Windows", "lunar": "Lunar Client", "luna": "Lunar Client",
    "gta": "Grand Theft Auto V", "gta 5": "Grand Theft Auto V", "gta v": "Grand Theft Auto V",
    "siege": "Tom Clancy's Rainbow Six Siege", "rainbow six": "Tom Clancy's Rainbow Six Siege", "r6": "Tom Clancy's Rainbow Six Siege",
    "obs": "OBS Studio", "streamlabs": "Streamlabs Desktop", "vlc": "VLC media player", "movavi": "Movavi Video Editor",
    "blender": "Blender", "files": "File Explorer", "my files": "File Explorer", "explorer": "File Explorer",
    "my computer": "This PC", "cmd": "Command Prompt", "terminal": "Windows PowerShell", "powershell": "Windows PowerShell",
    "notes": "Sticky Notes", "store": "Microsoft Store", "teams": "Microsoft Teams", "zoom": "Zoom Workplace",
    "ppt": "PowerPoint", "snip": "Snipping Tool", "razer": "Razer Synapse", "hyperx": "HyperX NGENUITY",
    "nvidia": "NVIDIA App", "torrent": "qBittorrent", "wallpaper": "Lively Wallpaper", "git": "Git Bash",
    "quest": "Meta Horizon Link", "phone": "Phone Link",
    # websites
    "yt": "youtube", "you tube": "youtube", "yt music": "youtube music", "whats app": "whatsapp", "insta": "instagram",
    "ig": "instagram", "fb": "facebook", "email": "gmail", "emails": "gmail", "my emails": "gmail", "drive": "google drive",
    "docs": "google docs", "gpt": "chatgpt", "chat gpt": "chatgpt", "snap": "snapchat", "prime": "prime video",
    "disney": "disney plus", "creator hub": "roblox creator hub", "news": "bbc news", "wiki": "wikipedia",
}


def _key(name: str) -> str:
    """Ignores spaces and punctuation, so "G.T.A. 5" and "gta5" are the same."""
    return re.sub(r"[^a-z0-9+]", "", name.lower())


def mine() -> dict[str, str]:
    try:
        lines = FILE.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return {}
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.lstrip().startswith("#"))
    return {k.strip().lower(): v.strip() for k, v in pairs if _key(k) and v.strip()}


def _look_up(name: str, keywords: dict[str, str]) -> str | None:
    return next((target for keyword, target in keywords.items() if _key(keyword) == _key(name)), None)


def resolve(name: str, apps, use_mine: bool = True) -> tuple[str, str, str] | None:
    """What a spoken name opens: (its proper name, "app" or "site", app name or address)."""
    if not _key(name):
        return None
    if use_mine and (target := _look_up(name, mine())):
        if found := resolve(target, apps, use_mine=False):
            return found
    if re.fullmatch(r"(https?://)?[\w-]+(\.[\w-]+)+(/\S*)?", name.strip(), re.I) and not apps.exact(name):
        address = name.strip()
        address = address if re.match(r"https?://", address, re.I) else f"https://{address}"
        return re.sub(r"^https?://(www\.)?|/.*$", "", address), "site", address
    target = _look_up(name, BUILT_IN)
    for wanted in filter(None, (target, name)):
        if app := apps.exact(wanted) or (wanted == target and apps.starting(wanted)):
            return app, "app", app
        if address := _look_up(wanted, SITES):
            return wanted, "site", address
    app, _ = apps.find(name)
    return (app, "app", app) if app else None


def make_file():
    if not FILE.exists():
        FILE.write_text(START, encoding="utf-8")


def build_keyword_tools(apps) -> list:
    @tool
    def add_keyword(keyword: str, opens: str) -> str:
        """Teach a keyword, so that "open <keyword>" opens an app or website. Only when the user asks.

        Args:
            keyword: The short name the user wants to say.
            opens: An installed app, a well-known website, or a full address starting with https://
        """
        keyword = " ".join(re.sub(r"[=#\n]", " ", keyword).lower().split())
        found = resolve(opens, apps)
        if not _key(keyword) or not found:
            return f"FAILED: there is no app or website called {opens!r}. Ask for its web address."
        make_file()
        lines = [x for x in FILE.read_text(encoding="utf-8-sig").splitlines()
                 if x.lstrip().startswith("#") or _key(x.split("=")[0]) != _key(keyword)]
        FILE.write_text("\n".join([*lines, f"{keyword} = {found[2]}"]) + "\n", encoding="utf-8")
        return f"Saved: {keyword} now opens {found[0]}."

    @tool
    def remove_keyword(keyword: str) -> str:
        """Delete a keyword the user added.

        Args:
            keyword: The keyword.
        """
        if not _look_up(keyword, mine()):
            return f"FAILED: the user has not added a keyword {keyword!r}."
        lines = [x for x in FILE.read_text(encoding="utf-8-sig").splitlines()
                 if x.lstrip().startswith("#") or _key(x.split("=")[0]) != _key(keyword)]
        FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return f"Removed {keyword}."

    return [add_keyword, remove_keyword]
