"""Finds the link the user means: on their GitHub, in what they have visited, on the page in front, or on the web."""
import glob
import html
import http.client
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import config, startup
from .toolkit import tool
from .web import youtube_url

AGENT = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) jarvis-voice-assistant"}
GITHUB = "https://api.github.com"
LOCAL, ROAMING = os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", "")
HISTORIES = [rf"{LOCAL}\BraveSoftware\Brave-Browser\User Data\*\History", rf"{LOCAL}\Google\Chrome\User Data\*\History",
             rf"{LOCAL}\Microsoft\Edge\User Data\*\History", rf"{ROAMING}\Opera Software\*\History", rf"{ROAMING}\Opera Software\*\*\History"]
IGNORE = set("a an the my our your his her their this that it its of for to on in at with and or from by link links url address page pages website site webpage "
             "web please me i we you made make created built new latest one thing about version v send get find pull up open was were is are looking "
             "watching reading earlier yesterday today ago last which what repo repository project".split())
# Addresses that could let somebody else in, or are nobody's business. They are never offered.
PRIVATE = re.compile(r"[?&#](?:[\w-]*(?:token|code|secret|session|password|passwd|signature|sig|auth|otp|ticket|credential|apikey|api_key|key))=|"
                     r"/(?:login|log-in|signin|sign-in|oauth\d?|auth|sso|logout|reset|verify|checkout|account)\b|"
                     r"^https?://(?:accounts|login|auth|sso|mail|webmail|bank\w*|online|secure|my)\.|^https?://(?:localhost|127\.|192\.168\.|10\.|\[)", re.I)
SEARCH_PAGE = re.compile(r"^https?://(?:www\.)?(?:google|bing|duckduckgo|search\.brave|yahoo|ecosia)\.[\w.]+/(?:search|\?q=|url)|/search\?|[?&](?:search_query|q)=", re.I)


def words_in(text: str) -> list[str]:
    found = re.findall(r"\d+(?:\.\d+)+|[^\W_]+", text.lower().replace("'s", ""))
    return [w for w in dict.fromkeys(found) if w not in IGNORE]


# ---- places visited ----
def visited(words: list[str], limit: int = 4) -> list[tuple[float, str, str]]:
    """(score, title, address) of pages in the browsers on this PC. Only matches ever leave this function."""
    if not config.FIND_IN_HISTORY or not words:
        return []
    main = [w for w in words if not w[0].isdigit()] or words
    where = " OR ".join("title LIKE ? OR url LIKE ?" for _ in main)
    values = [f"%{w}%" for w in main for _ in range(2)]
    pages: dict[str, tuple[float, str, str]] = {}
    for file in {f for pattern in HISTORIES for f in glob.glob(pattern) if "Guest Profile" not in f and "System Profile" not in f}:
        try:
            rows = _rows(file, f"SELECT url, title, visit_count, last_visit_time FROM urls WHERE hidden = 0 AND ({where}) ORDER BY last_visit_time DESC LIMIT 1500", values)
        except (sqlite3.Error, OSError):
            continue
        for address, title, visits, last in rows:
            if not address.startswith("http") or PRIVATE.search(address) or SEARCH_PAGE.search(address) or len(address) > 400:
                continue
            days = max(0.0, (time.time() - (last / 1e6 - 11644473600)) / 86400)
            score = _fit(words, title, address) + min(visits, 20) / 100 - min(days, 60) / 300
            address = _trim(address)
            if score > 0.55 and score > pages.get(address, (0,))[0]:
                pages[address] = (score, " ".join((title or address).split())[:120], address)
    return sorted(pages.values(), reverse=True)[:limit]


def _rows(file: str, query: str, values: list) -> list:
    """The browser keeps this file open, so read it without locking it, or from a copy if that fails."""
    try:
        with sqlite3.connect(f"file:{urllib.parse.quote(file)}?mode=ro&immutable=1", uri=True, timeout=1) as history:
            return history.execute(query, values).fetchall()
    except sqlite3.Error:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            copy = shutil.copy(file, folder)
            history = sqlite3.connect(copy)
            try:
                return history.execute(query, values).fetchall()
            finally:
                history.close()


def _fit(words: list[str], title: str, address: str) -> float:
    """How many of the words a page has, from 0 to 1, a little less if they are only parts of longer words."""
    text, total = f"{title or ''} {urllib.parse.unquote(address)}".lower(), 0.0
    have = set(re.findall(r"\d+(?:\.\d+)+|[^\W_]+", text))
    for word in words:
        total += 1 if word in have else 0.7 if len(word) > 3 and word in text else 0
    extra = len(urllib.parse.urlparse(address).path.strip("/").split("/")) - 1
    return total / len(words) - max(0, extra) * 0.03          # the main page rather than something deep inside it


def fits(what: str, title: str, address: str) -> bool:
    return bool(words := words_in(what)) and _fit(words, title, address) >= 0.5


def _trim(address: str) -> str:
    """Without the parts that only track where somebody came from."""
    parts = urllib.parse.urlparse(address)
    kept = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if not re.match(r"utm_|fbclid|gclid|si$|ref|igsh|feature|sender_device|is_from_webapp", k)]
    return urllib.parse.urlunparse(parts._replace(query=urllib.parse.urlencode(kept), fragment="" if "/" not in parts.fragment else parts.fragment))


# ---- their GitHub ----
def my_github() -> str | None:
    """Their GitHub name: told, or worked out from pages only the owner of a project can open."""
    if name := startup.load("github", None):
        return name
    guesses: dict[str, int] = {}
    for pattern in HISTORIES if config.FIND_IN_HISTORY else []:
        for file in glob.glob(pattern):
            try:
                for (address,) in _rows(file, "SELECT url FROM urls WHERE url LIKE 'https://github.com/%/%/settings%' OR url LIKE 'https://github.com/%/%/releases/new%'"
                                              " OR url LIKE 'https://github.com/%/%/releases/edit/%' LIMIT 300", []):
                    owner = address.split("/")[3].lower()
                    guesses[owner] = guesses.get(owner, 0) + (owner not in ("settings", "organizations", "orgs", "enterprises"))
            except (sqlite3.Error, OSError):
                pass
    if best := max(guesses, key=guesses.get, default=None):
        return best if guesses[best] else None
    try:
        email = subprocess.run(["git", "config", "--global", "user.email"], capture_output=True, text=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW).stdout
        return found.group(1) if (found := re.match(r"(?:\d+\+)?([\w-]+)@users\.noreply\.github\.com", email.strip())) else None
    except (OSError, subprocess.SubprocessError):
        return None


def _get(address: str, wait: float = 6):
    with urllib.request.urlopen(urllib.request.Request(address, headers=AGENT), timeout=wait) as answer:
        return json.load(answer)


def on_github(words: list[str], owner: str) -> list[tuple[float, str, str]]:
    """Public projects of theirs. If a version is named, such as 2.1, the page of that release."""
    names, versions = [w for w in words if not re.fullmatch(r"[\d.]+", w) and w != "github"], [w for w in words if re.fullmatch(r"\d+(?:\.\d+)+", w)]
    found = []
    for repo in _get(f"{GITHUB}/users/{urllib.parse.quote(owner)}/repos?per_page=100&sort=updated"):
        text = f"{repo['name']} {repo.get('description') or ''}"
        fit = sum(1.0 if w in repo["name"].lower() else 0.6 if w in text.lower() else 0 for w in names) / max(1, len(names)) if names else 0.6
        if fit < 0.5:
            continue
        if versions:
            for release in _get(f"{GITHUB}/repos/{repo['full_name']}/releases?per_page=30"):
                if re.match(rf"v?{re.escape(versions[0])}(?:\.0)*$", release["tag_name"]):
                    found.append((fit + 0.6, f"{release['name'] or release['tag_name']}, the release on GitHub", release["html_url"]))
        found.append((fit + 0.3, f"{repo['name']} on GitHub: {repo.get('description') or 'no description'}"[:140], repo["html_url"]))
    return sorted(found, reverse=True)[:4]


# ---- anywhere else ----
def look(address: str) -> str | None:
    """The title of a page, "" if it is there but won't say, or None if there is no such page. Never looks inside the home network."""
    if not re.match(r"https?://[\w.-]+\.[a-z]{2,}(?::\d+)?(?:[/?#]|$)", address, re.I) or PRIVATE.search(address):
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(address, headers=AGENT), timeout=5) as answer:
            start = answer.read(200_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:         # some sites turn programs away, which still means that it exists
        return "" if e.code in (401, 403, 405, 406, 429, 999) or e.code >= 500 else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    title = re.search(r"<title[^>]*>(.*?)</title>", start, re.I | re.S)
    return " ".join(html.unescape(title[1]).split())[:120] if title else ""


def looked_up(pages: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """The ones that exist, with their real titles."""
    with ThreadPoolExecutor(6) as pool:
        titles = list(pool.map(lambda page: look(page[1]), pages))
    return [(title or name, address) for title, (name, address) in zip(titles, pages) if title is not None]


def page_in_front() -> tuple[str, str] | None:
    """(title, address) of the page in the browser window the user has in front."""
    import ctypes

    from . import screen
    window = screen.front_window()
    if not window:
        return None
    title = ctypes.create_unicode_buffer(300)
    screen.user32.GetWindowTextW(ctypes.c_void_p(window), title, 300)
    address = screen.address(window)
    return (re.sub(r" [-–—] [^-–—]+$", "", title.value), address) if address else None


def build_link_tools(find_on_web):
    """find_on_web(question) returns [(title, address)] from a web search."""

    @tool
    def find_link(what: str, where: str = "anywhere", likely_address: str = "") -> str:
        """Find the exact link to something, to open it, copy it or send it to somebody. Never make a link up: get it here.
        Knows the user's own GitHub projects and releases, pages they have visited before, videos, and the web.

        Args:
            what: What it is, with names filled in from the conversation, e.g. "Jarvis 2.1 GitHub" or "BBC article about owls".
            where: One of anywhere, my github (something they made there), visited (a page they were on before), video, this page
                (the one in their browser now), web.
            likely_address: The full address, if you are fairly sure of it. It will be checked.
        """
        if where not in ("anywhere", "my github", "visited", "video", "this page", "web"):
            return "FAILED: where must be anywhere, my github, visited, video, this page or web."
        if where == "this page":
            page = page_in_front()
            return f"{page[0]}: {page[1]}" if page else "FAILED: there's no web page in front."
        words, notes = words_in(what), []
        if not words:
            return "FAILED: say what to look for."
        found: list[tuple[float, str, str]] = []
        with ThreadPoolExecutor(4) as pool:
            jobs = []
            if where in ("anywhere", "visited"):
                jobs.append(pool.submit(visited, words))
            if where == "my github" or where == "anywhere" and "github" in words:
                if owner := my_github():
                    jobs.append(pool.submit(on_github, words, owner))
                elif where == "my github":
                    notes.append("I don't know their GitHub username. Ask, then use more_abilities and set_my_github.")
            if likely_address and re.match(r"https?://", likely_address):
                jobs.append(pool.submit(lambda: [(0.9 if _fit(words, title, address) >= 0.5 else 0.5, title, address) for title, address in looked_up([(what, likely_address)])]))
            if where == "video" or where == "anywhere" and re.search(r"\b(?:video|youtube|song|trailer|clip)\b", what, re.I):
                jobs.append(pool.submit(lambda: [(1.1, f"Top YouTube result for {what}", youtube_url(what))]))
            for job in jobs:
                try:
                    found += job.result(timeout=12)
                except Exception as e:
                    notes.append(f"One place couldn't be searched ({type(e).__name__}).")
        if where in ("anywhere", "web") and max((f[0] for f in found), default=0) < 0.85:
            found += [(0.8 - i / 100, title, address) for i, (title, address) in enumerate(find_on_web(what)[:4])]
        best = list({address: f"{title or what}: {address}" for _, title, address in sorted(found, reverse=True)}.values())[:5]
        if not best:
            return f"FAILED: no link found for {what!r}. {' '.join(notes)} You can offer to open a Google search for it instead."
        return "Best match first. Use it if it clearly fits, otherwise ask which one.\n" + "\n".join(best + notes)

    @tool
    def set_my_github(username: str) -> str:
        """Save the user's GitHub username, so their projects can be found.

        Args:
            username: The username.
        """
        username = username.strip().lstrip("@").rstrip("/").rsplit("/", 1)[-1]
        if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", username) or look(f"https://github.com/{username}") is None:
            return f"FAILED: there is no GitHub user called {username!r}. Ask them to spell it."
        startup.save("github", username)
        return f"Saved: {username}."

    return [find_link, set_my_github]
