"""Opening websites, in a particular browser if asked."""
import difflib
import re
import subprocess
import urllib.parse
import urllib.request
import webbrowser
import winreg

BROWSERS = {"brave": "brave", "chrome": "chrome", "google chrome": "chrome", "edge": "msedge",
            "microsoft edge": "msedge", "firefox": "firefox", "opera": "opera", "opera gx": "opera"}

SITES = {
    "whatsapp web": "https://web.whatsapp.com", "whatsapp": "https://web.whatsapp.com", "youtube": "https://www.youtube.com",
    "youtube music": "https://music.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "my email": "https://mail.google.com", "google drive": "https://drive.google.com", "google docs": "https://docs.google.com",
    "google maps": "https://maps.google.com", "maps": "https://maps.google.com", "google calendar": "https://calendar.google.com",
    "tiktok": "https://www.tiktok.com", "instagram": "https://www.instagram.com", "facebook": "https://www.facebook.com",
    "twitter": "https://x.com", "x": "https://x.com", "reddit": "https://www.reddit.com", "netflix": "https://www.netflix.com",
    "twitch": "https://www.twitch.tv", "amazon": "https://www.amazon.co.uk", "github": "https://github.com",
    "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai", "gemini": "https://gemini.google.com",
    "roblox": "https://www.roblox.com", "discord": "https://discord.com/app", "spotify": "https://open.spotify.com",
    "snapchat": "https://web.snapchat.com", "pinterest": "https://www.pinterest.com", "prime video": "https://www.primevideo.com",
    "disney plus": "https://www.disneyplus.com", "roblox creator hub": "https://create.roblox.com/dashboard/creations",
    "google classroom": "https://classroom.google.com", "classroom": "https://classroom.google.com",
    "canva": "https://www.canva.com", "wikipedia": "https://en.wikipedia.org", "bbc news": "https://www.bbc.co.uk/news",
}


def browser_path(spoken: str) -> str | None:
    """The program for a browser name, allowing for it being misheard ("braid" for "Brave")."""
    close = difflib.get_close_matches(spoken.lower().removesuffix(" browser"), BROWSERS, n=1, cutoff=0.6)
    if not close:
        return None
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            return winreg.QueryValue(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{BROWSERS[close[0]]}.exe").strip('"')
        except OSError:
            pass
    return None


def open_url(url: str, browser: str | None = None) -> str:
    parts = urllib.parse.urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return "FAILED: only http and https addresses can be opened."
    if browser:
        path = browser_path(browser)
        if not path:
            return f"FAILED: the browser {browser!r} isn't installed."
        subprocess.Popen([path, url])
    else:
        webbrowser.open(url)
    return f"Opened {parts.netloc.removeprefix('www.')}."


def youtube_url(query: str) -> str:
    """The first video for a search, or the search page if that can't be read."""
    search = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query})
    try:
        request = urllib.request.Request(search, headers={"User-Agent": "Mozilla/5.0", "Cookie": "SOCS=CAI"})
        with urllib.request.urlopen(request, timeout=5) as response:
            page = response.read().decode("utf-8", "replace")
    except OSError:
        return search
    video = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page)
    return f"https://www.youtube.com/watch?v={video.group(1)}" if video else search
