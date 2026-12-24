"""Messages people for the user in the chat apps they are signed in to, such as Discord and WhatsApp, the way they would do it by hand.

It reads the window as a screen reader does. Nothing is typed until the open chat is known to be the right person's, and nothing is
sent unless the user asked for a message to that person. The first message to somebody new always needs a yes."""
import ctypes
import difflib
import json
import os
import re
import time
import urllib.parse
from _ctypes import COMError
from ctypes import wintypes
from dataclasses import dataclass

from . import config, hub, screen
from .desktop import CTRL, clipboard_text, press, set_clipboard, type_text
from .phrases import NAME, _bones
from .screen import BUTTON, COMBO_BOX, DOCUMENT, EDIT, LINK, LIST_ITEM, TEXT, TREE_ITEM
from .toolkit import tool
from .web import open_url

FILE = config.HOME / "contacts.json"
user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
kernel32.OpenProcess.restype = ctypes.c_void_p
ESC, ENTER, BACK = 0x1B, 0x0D, 0x08
DATA_ITEM, GROUP, PANE = 50029, 50026, 50033
BOXES = {EDIT, COMBO_BOX}
CAN_BE_A_PERSON = {LIST_ITEM, LINK, BUTTON, TREE_ITEM, TEXT, DATA_ITEM, GROUP}


@dataclass
class Chat:
    name: str
    site: str
    jump: tuple[int, ...] = ()          # keys that open its search for people, if it has them
    before: str = ""                    # typed before the name, to find people only
    program: str = "-"                  # its program, if there is one


CHATS = {
    "discord": Chat("Discord", "https://discord.com/channels/@me", (CTRL, ord("K")), "@", program="discord(?:ptb|canary)?"),
    "whatsapp": Chat("WhatsApp", "https://web.whatsapp.com", program="whatsapp(?:\\.root)?"),
    "telegram": Chat("Telegram", "https://web.telegram.org/a/", program="telegram"),
    "instagram": Chat("Instagram", "https://www.instagram.com/direct/inbox/"),
    "messenger": Chat("Messenger", "https://www.messenger.com"),
    "slack": Chat("Slack", "https://app.slack.com/client", (CTRL, ord("K")), program="slack"),
    "teams": Chat("Microsoft Teams", "https://teams.microsoft.com/v2/", program="ms-teams|teams"),
    "snapchat": Chat("Snapchat", "https://web.snapchat.com"),
}
ALIASES = {"whats app": "whatsapp", "whatsapp web": "whatsapp", "insta": "instagram", "ig": "instagram", "facebook": "messenger", "facebook messenger": "messenger",
           "snap": "snapchat", "microsoft teams": "teams", "wa": "whatsapp", "dc": "discord", "disc": "discord", "tele": "telegram"}
SURE = 84           # out of 100: the same name, or the start of it
EMPTY = {"", "message", "typeamessage", "aa", "sendachat", "writeamessage", "typeanewmessage"}      # what an empty message box may say
GENERIC = re.compile(r"^(?:\W*\b(?:write|type|send|reply|message|chat|say|something|a|new|your|here|text|to|aa)\b)*[\s:@.…]*", re.I)
MESSAGE_BOX = re.compile(r"\b(?:message|messages|type|write|reply|say something|send|aa|chat)\b", re.I)
SEARCH_BOX = re.compile(r"\b(?:search|find|filter|where would you like|jump to|look up|switcher|start (?:a )?(?:new )?(?:chat|conversation))\b", re.I)
# "Call Faaiz" and "Block Faaiz" are not Faaiz
DOES_SOMETHING = re.compile(r"\b(?:call|calls|video|voice|block|unblock|remove|add|unfriend|report|delete|mute|unmute|profile|invite|accept|decline|ignore|close|leave|"
                            r"more|options|settings|follow|unfollow|pay|ring|hide|archive|pin|unpin|kick|ban|reply|react|photo|avatar|story|status|typing|wrote|said)\b", re.I)
NOT_THE_NAME = re.compile(r"\((?:direct message|dm|user|you)\)|\b(?:direct message|unread(?: messages?)?|online|offline|idle|do not disturb|invisible|mobile|pinned|muted|"
                          r"active now|\d+ (?:unread|new|mentions?)(?: messages?)?)\b|^[\s,@•·]+|[\s,•·]+$", re.I)


# ---- people ----
def people() -> list[dict]:
    """{"name": as it was heard, "app": "discord", "chat": as the app shows it}. Somebody can be here under several spellings."""
    try:
        saved = json.loads(FILE.read_text(encoding="utf-8-sig"))
        return [p for p in saved if isinstance(p, dict) and all(isinstance(p.get(k), str) and p[k] for k in ("name", "app", "chat"))]
    except (OSError, ValueError, TypeError):
        return []


def save_person(name: str, app: str, chat: str, agreed: bool = True):
    """agreed: the user has said that this is who they mean. Until then it only helps with hearing the name."""
    others = [p for p in people() if (p["name"].lower(), p["app"]) != (name.lower(), app)]
    if not agreed and len(others) < len(people()):
        return
    _write([*others, {"name": name, "app": app, "chat": chat, "agreed": agreed}])


def _write(everybody: list[dict]):
    new = FILE.with_suffix(".new")
    new.write_text(json.dumps(everybody, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(new, FILE)


def known(name: str, app: str = "") -> dict | None:
    """Somebody messaged before, by the same name. A name that is only similar could be somebody else, so it isn't enough."""
    return next((p for p in reversed(people()) if app in ("", p["app"]) and p.get("agreed", True) and _words(name) in (_words(p["name"]), _words(p["chat"]))), None)


def names() -> list[str]:
    """First names of people messaged lately, as they are really spelled, to help with hearing them."""
    return list(dict.fromkeys(p["chat"].split()[0] for p in reversed(people())))[:4]


def for_the_model() -> str:
    found = list(dict.fromkeys(f"{p['chat']} on {CHATS[p['app']].name}" for p in reversed(people()) if p["app"] in CHATS))[:12]
    return found and ("People the user messages: " + "; ".join(found) + ". Speech recognition often mangles names, even into several words. "
                      "Where a name belongs and what you got sounds like one of these, use that name, and keep the mangled words out of the message. "
                      "If Maya were listed, \"send the link I made too my eye on this\" would mean: send the link I made, to Maya, and the message is only the link.") or ""


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", re.sub(r"['’]", "", text.lower()))


def clean(label: str) -> str:
    """"unread, Faaiz (direct message)" is Faaiz."""
    was = None
    while was != label:
        was, label = label, NOT_THE_NAME.sub(" ", label).strip()
    return " ".join(label.split())


def alike(said: str, label: str) -> float:
    """How well a name on screen fits the one that was said, from 0 to 100. Names are often misheard: "Faiz" for Faaiz."""
    want, have = _words(said), _words(clean(label))
    if not want or not have:
        return 0
    one, other = "".join(want), "".join(have)
    if one == other:
        return 100
    if have[:len(want)] == want:                # "Sam" for "Sam Carter"
        return 92 - min(12, 2 * (len(have) - len(want)))
    if other.startswith(one) and len(one) > 2:      # "faaiz" for "faaiz_2009"
        return 84 - min(14, len(other) - len(one))
    if all(w in have for w in want):
        return 80 - min(20, 4 * (len(have) - len(want)))
    first, bones = "".join(have[:len(want)]), _bones([one])
    if one[0] == other[0] and len(bones) > 1 and bones == _bones([first]):
        letters = [re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouyh]", "", w)) for w in (one, first)]
        ends = [w[-1] in "aeiouy" for w in (one, first)]         # "Faiz" sounds like Faaiz, and less like Fiosa
        return 78 - 4 * (letters[0] != letters[1]) - 3 * (ends[0] != ends[1]) - min(5, len(have) - len(want))
    close = max(difflib.SequenceMatcher(None, one, x).ratio() for x in (other, first))
    return round(close * 80) if close >= 0.78 and one[0] == other[0] else 0


def same_person(one: str, other: str) -> float:
    """The same whichever way round: a search may show "Faaiz faaiz_09" for a chat that is headed "Faaiz"."""
    return max(alike(one, other), alike(clean(other), one))


# ---- writing properly ----
# The AI is asked to write well. This makes sure of the basics, every time.
LINK_IN = re.compile(r"(https?://\S+|www\.\S+|\S+@\S+\.\w+)", re.I)
APOSTROPHES = {"im": "I'm", "ive": "I've", "dont": "don't", "cant": "can't", "wont": "won't", "didnt": "didn't", "doesnt": "doesn't", "isnt": "isn't", "wasnt": "wasn't",
               "arent": "aren't", "werent": "weren't", "couldnt": "couldn't", "shouldnt": "shouldn't", "wouldnt": "wouldn't", "havent": "haven't", "hasnt": "hasn't",
               "youre": "you're", "theyre": "they're", "thats": "that's", "whats": "what's", "theres": "there's", "wheres": "where's", "youve": "you've", "youll": "you'll"}
_HELPING = r"(?:is|are|am|was|were|do|does|did|can|could|will|would|should|shall|have|has|isn't|aren't|don't|doesn't|didn't|can't|won't)"
_SOMEBODY = r"(?:you|we|they|he|she|it|i|the|that|this|there|your|my|our|anyone|anybody|everyone)"
QUESTION = re.compile(rf"^(?:(?:hey|hi|hello|yo|so|and|but|ok|okay|well|also)\b[ ,]*)*(?:(?:who|what|where|when|why|how)'(?:s|re|d|ll)\b|when {_HELPING}\b|"
                      rf"(?:who|what|where|why|how|which|whose)(?: (?!{_SOMEBODY}\b)[\w']+){{0,2}}? {_HELPING}\b|{_HELPING} {_SOMEBODY}\b)", re.I)


def polish(text: str) -> str:
    """Capital letters, apostrophes, and a full stop or question mark at the end. Links stay exactly as they are."""
    english = not re.search(r"[^\x00-\x7f‘’“”–—…\U0001f000-\U0001ffff\u2600-\u27bf\ufe0f\u200d]|\b(?:le|la|les|je|est|des|der|das|und|ist|ich|wir|nicht|mit|el|los|que)\b", text, re.I)
    parts = LINK_IN.split(" ".join(text.split(" ")).strip())
    fresh = True            # at the start of a sentence
    for i in range(0, len(parts), 2):
        part = parts[i]
        if english:
            part = re.sub(r"\bi(?=$|[^\w.])", "I", part)
            part = re.sub(r"\b[a-z]+\b(?!['’])", lambda w: APOSTROPHES.get(w[0], w[0]), part)
        part = re.sub(r"[ \t]+([,.!?;:]+)(?=\s|$)", r"\1", part)
        out = ""
        for piece in re.split(r"(?<=[.!?…])(\s+)|(\n+)", part):
            if not piece:
                continue
            word = re.match(r"\W*([^\W\d_][\w'’]*)", piece)
            if word and fresh and word[1].islower():         # iPhone and eBay stay as they are
                piece = piece[:word.start(1)] + word[1][0].upper() + piece[word.start(1) + 1:]
            if piece.strip():
                fresh = bool(re.search(r"[.!?…][\"'”’)]*\s*$|\n\s*$", piece))
            elif "\n" in piece:
                fresh = True
            out += piece
        parts[i] = out
        fresh = fresh and i + 2 >= len(parts)       # a link counts as the start of its sentence
    end = parts[-1].rstrip()
    if end and re.search(r"[A-Za-z\u00c0-\u024f0-9)\"”’']$", end) and not re.search(r"[.!?…][)\"”’']$", end):
        last = re.split(r"(?<=[.!?…])\s+|\n", end)[-1]
        parts[-1] = end + ("?" if english and QUESTION.match(last) else ".")
    return "".join(parts)


# ---- what the user asked for ----
ASKED = re.compile(r"\b(?:send|text|message|msg|dm|tell|ask|reply|respond|answer|share|forward|give|let|ping|remind|invite|wish)\b|\b(?:say|write|type)\b(?=.* to\b)", re.I)
NOT_ASKED = re.compile(r"\b(?:don'?t|do not|never|stop|did|does|has|have|should|when)\b", re.I)


_spent: dict[str, float] = {}        # when each person was last messaged: what the user said before that has had its message


def _heard(names: list[str], since: float) -> tuple[float, str]:
    """(how well it fits, the words) for a name, where the user has just asked for a message to somebody: "send it to Faaiz"."""
    best = (0, "")
    for when, text in hub.recent:
        verb = ASKED.search(NAME.sub(" ", text))
        if when <= since or time.time() - when > 180 or not verb or NOT_ASKED.search(verb.string[:verb.start()]):
            continue
        after = _words(verb.string[verb.end():])
        for name in names:
            for n in {1, max(1, len(_words(name)))}:
                best = max([best, *((alike(name, " ".join(after[i:i + n])), " ".join(after[i:i + n])) for i in range(len(after) - n + 1))])
    return best


def asked_for(name: str, chat: str = "") -> bool:
    """Whether the user themself has just asked for a message to this person. Text on a web page can't. Asking once is good for
    one message. A name that only sounds like it, such as Tim for Tom, isn't enough, unless they have agreed to that one before."""
    return _heard([name, *(p["name"] for p in people() if chat and p["chat"] == chat and p.get("agreed", True))], _spent.get(chat, 0))[0] >= SURE


# ---- waiting for a yes ----
REFUSING = re.compile(r"\b(?:no|nope|nah|don'?t|do not|cancel|stop|never ?mind|leave|forget|not now)\b", re.I)
waiting: dict = {}          # the message that was read out to the user, until they answer


def _allowed(to: str, name: str, app: str, message: str) -> str | None:
    """The message to send if the user has said yes to it, otherwise None, and then it has to be asked."""
    same = waiting and (waiting["name"], waiting["app"]) == (name, app) and waiting["since"] < hub.said_at and waiting.get("answer", hub.said) == hub.said and time.time() - waiting["since"] < 120
    if same and (screen.agreed(hub.said, f"{name} {to}") or waiting["message"] == message and screen.YES.search(hub.said) and not screen.NO.search(hub.said)):
        message = waiting["message"]        # what they said yes to, even if the AI has since put it differently
        waiting.clear()
        return message
    waiting.clear()         # a new question, with a new answer
    waiting.update({"to": to, "name": name, "app": app, "message": message, "since": time.time()})
    words = " ".join(re.sub(r"https?://\S+", " ", message).split()).strip(" :-,")
    words = " ".join(words.split()[:30]) + (" and so on" if len(words.split()) > 30 else "")
    link = "http" in message
    hub.question = (f"I have {name}'s chat open on {CHATS[app].name}, sir. Shall I send "
                    + (f"“{words}”, with the link?" if words and link else "the link?" if link else f"“{words}”?"))
    save_person(to, app, name, agreed=False)
    return None


def moved_on(said: str):
    """The user said something that wasn't a plain yes or no. Only the very next thing they say can be the answer: an "okay" to
    something else, later on, must not send it."""
    if waiting and waiting.setdefault("answer", said) != said:
        waiting.clear()


def answer(said: str, send=None) -> str | None:
    """Their answer to "shall I send it?", dealt with here so that it is quick and does exactly what was read out. None if it
    isn't a plain yes or no. Without send, only says whether it is one."""
    if not waiting or "answer" in waiting or time.time() - waiting["since"] > 120:
        return None
    yes = screen.agreed(said, f"{waiting['name']} {waiting['to']}")
    no = not yes and bool(REFUSING.search(said)) and bool(re.fullmatch(rf"(?:(?:{REFUSING.pattern}|send|it|that|sir|jarvis|please|thanks|thank you)[\s,.!]*)+", said.strip(), re.I))
    if not yes and not no or send is None:
        return "" if yes or no else None
    if no:
        _write([p for p in people() if p.get("agreed", True)])
        waiting.clear()
        return "Very well, sir. I haven't sent anything."
    hub.said, hub.said_at = said, max(time.time(), waiting["since"] + 0.001)
    result = send({"to": waiting["to"], "message": waiting["message"], "app": waiting["app"]})
    if not result.startswith("FAILED"):
        return result if result.startswith("Sent") else hub.question
    result = re.sub(r"Ask (?:them|the user) to look[^.]*\.", "Please have a look.", result.removeprefix("FAILED: "))
    return "It hasn't worked, sir. " + re.sub(r"\s*Ask [^.]*\.", "", result)


# ---- the window ----
class Problem(Exception):
    """Something to tell the user. Nothing was sent."""


def _title(window: int) -> str:
    text = ctypes.create_unicode_buffer(400)
    user32.GetWindowTextW(ctypes.c_void_p(window), text, 400)
    return text.value


def _all_windows() -> list[int]:
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def visit(window, _):
        if user32.IsWindowVisible(ctypes.c_void_p(window)) and user32.GetWindowTextLengthW(ctypes.c_void_p(window)):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(ctypes.c_void_p(window), ctypes.byref(pid))
            if pid.value != os.getpid():
                found.append(window)
        return True
    user32.EnumWindows(visit, None)
    return found


BROWSERS = {"brave", "chrome", "msedge", "opera", "firefox", "vivaldi", "chromium"}


def _program(window: int) -> str:
    """"discord" for Discord.exe"""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(ctypes.c_void_p(window), ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)
    if not process:
        return ""
    path, size = ctypes.create_unicode_buffer(1000), wintypes.DWORD(1000)
    kernel32.QueryFullProcessImageNameW(ctypes.c_void_p(process), 0, path, ctypes.byref(size))
    kernel32.CloseHandle(ctypes.c_void_p(process))
    return os.path.splitext(os.path.basename(path.value))[0].lower()


def is_chat(window: int, chat: Chat) -> bool:
    """Whether a window really is this app or its website. A title alone could be any page about it."""
    if not re.search(rf"\b{re.escape(chat.name)}\b", _title(window), re.I) or user32.GetWindowTextLengthW(ctypes.c_void_p(window)) > 390:
        return False
    program = _program(window)
    if program not in BROWSERS:
        return bool(re.fullmatch(chat.program, program))
    try:
        shown, home = urllib.parse.urlparse(screen.address(window)), urllib.parse.urlparse(chat.site)
    except Exception:
        return False
    return shown.netloc.removeprefix("www.") == home.netloc.removeprefix("www.")


def bring_to_front(window: int) -> bool:
    handle = ctypes.c_void_p(window)
    for _ in range(4):
        if user32.GetForegroundWindow() == window:
            return True
        if user32.IsIconic(handle):
            user32.ShowWindow(handle, 9)        # restore
        press(0xFF)         # Windows only lets a program change the front window just after a key press; this key does nothing
        user32.SetForegroundWindow(handle)
        time.sleep(0.15)
    return user32.GetForegroundWindow() == window


def locked() -> bool:
    """Nothing can be typed while the PC is locked."""
    user32.OpenInputDesktop.restype = ctypes.c_void_p
    desktop = user32.OpenInputDesktop(0, False, 0x0100)
    if desktop:
        user32.CloseDesktop(ctypes.c_void_p(desktop))
    return not desktop


class Page:
    """What a chat app shows: named things, where they are, and which one is being typed in."""

    def __init__(self, window: int):
        self.window = window
        self.root, self.api, self.wanted = screen._automation()

    def _top(self):
        """The page itself, leaving out the browser's tabs and address bar."""
        window = self.root.ElementFromHandle(self.window)
        found = window.FindAll(self.api.TreeScope_Descendants, self.root.CreatePropertyCondition(self.api.UIA_ControlTypePropertyId, DOCUMENT))
        best, size = None, 0
        for i in range(min(found.Length, 12)):
            box = found.GetElement(i).CurrentBoundingRectangle
            if (box.right - box.left) * (box.bottom - box.top) > size:
                best, size = found.GetElement(i), (box.right - box.left) * (box.bottom - box.top)
        return best or window

    def things(self) -> list[tuple]:
        """(name, kind, box, element) for everything on show."""
        for _ in range(4):
            try:
                return self._things()
            except COMError:        # the page changed while it was being read
                time.sleep(0.25)
        return self._things()

    def _things(self) -> list[tuple]:
        found, out = self._top().FindAllBuildCache(self.api.TreeScope_Descendants, self.root.ControlViewCondition, self.wanted), []
        for i in range(found.Length):
            element = found.GetElement(i)
            box = element.CachedBoundingRectangle
            if not element.CachedIsOffscreen and box.right - box.left > 2 and box.bottom - box.top > 2 and (element.CachedName or element.CachedControlType in BOXES):
                out.append((element.CachedName or "", element.CachedControlType, (box.left, box.top, box.right, box.bottom), element))
        return out

    def message_box(self, things=None):
        """Where a message is typed: the lowest box that isn't for searching."""
        boxes = [t for t in things or self.things() if t[1] == EDIT and not SEARCH_BOX.search(t[0])]
        named = [t for t in boxes if MESSAGE_BOX.search(t[0])]
        return max(named or [], key=lambda t: t[2][3], default=None)

    def search_spot(self, things):
        """Where to look for people: a box, or else a button that opens one."""
        return (next((t for t in things if t[1] in BOXES and SEARCH_BOX.search(t[0])), None)
                or next((t for t in things if t[1] == BUTTON and SEARCH_BOX.search(t[0])), None))

    def whose(self, person: str, sure: int = SURE, things=None) -> str | None:
        """The name of the chat that is open, if it is this person's: from the message box, or the top of the conversation."""
        things = things or self.things()
        box = self.message_box(things)
        if not box:
            return None
        if label := GENERIC.sub("", box[0]).strip(" .…"):       # "Message @Faaiz". "Message #general" is a room full of people
            return clean(label) if not label.startswith("#") and same_person(person, label) >= sure else None
        left, top, right, bottom = box[2]
        height = max((t[2][3] for t in things), default=bottom) - min((t[2][1] for t in things), default=top)
        above = min((t[2][1] for t in things), default=top) + height * 0.16
        heads = [(same_person(person, t[0]), clean(t[0])) for t in things if t[1] != EDIT and t[2][3] <= above and t[2][2] > left and t[2][0] >= left - 120 and len(t[0]) < 60]
        best = max(heads, default=(0, ""))
        return best[1] if best[0] >= sure else None

    def find(self, person: str, exactly: str = "") -> tuple[str, object, tuple] | None:
        """Somebody in a list of chats or search results. Raises Problem if two fit equally well."""
        fits: dict[str, tuple] = {}
        for name, kind, box, element in self.things():
            if kind not in CAN_BE_A_PERSON or len(name) > 160:
                continue
            label = clean(name)
            if any(w.lower() not in _words(f"{person} {exactly}") for w in DOES_SOMETHING.findall(label)):
                continue
            score = same_person(exactly, label) if exactly else alike(person, label)
            if exactly and score < SURE:
                continue
            score += {LIST_ITEM: 2, LINK: 2, TREE_ITEM: 2, DATA_ITEM: 2, BUTTON: 1}.get(kind, 0) if score else 0
            if score >= 62 and score > fits.get(label.lower(), (0,))[0]:
                fits[label.lower()] = (score, label, element, box)
        ranked = sorted(fits.values(), key=lambda f: -f[0])
        if not ranked:
            return None
        rivals = [f for f in ranked[1:] if f[0] > ranked[0][0] - 4 and not f[1].lower().startswith(ranked[0][1].lower())]
        if rivals and ranked[0][0] < 99:
            raise Problem(f"More than one person fits {person}: {', '.join(f[1] for f in [ranked[0], *rivals][:4])}. Ask which one, then use that name.")
        return ranked[0][1:]

    def focused(self):
        try:
            element = self.root.GetFocusedElement()
            return element if element and element.CurrentControlType in BOXES else None
        except Exception:
            return None

    def text_in(self, element) -> str:
        for kind, face, read in ((self.api.UIA_ValuePatternId, self.api.IUIAutomationValuePattern, lambda p: p.CurrentValue),
                                 (self.api.UIA_TextPatternId, self.api.IUIAutomationTextPattern, lambda p: p.DocumentRange.GetText(5000))):
            try:
                if (pattern := element.GetCurrentPattern(kind)) and (text := read(pattern.QueryInterface(face))):
                    return text.replace("\ufffc", "").replace("\ufeff", "").replace("\u200b", "")
            except Exception:
                pass
        return ""

    def press_on(self, element, box):
        """Choose something without the mouse if the app allows it, so it doesn't matter where the user's is."""
        walker, one = self.root.ControlViewWalker, element
        for _ in range(4):
            if one is None:
                break
            for kind, face, act in ((self.api.UIA_InvokePatternId, self.api.IUIAutomationInvokePattern, lambda p: p.Invoke()),
                                    (self.api.UIA_SelectionItemPatternId, self.api.IUIAutomationSelectionItemPattern, lambda p: p.Select())):
                try:
                    if pattern := one.GetCurrentPattern(kind):
                        act(pattern.QueryInterface(face))
                        return
                except Exception:
                    pass
            one = walker.GetParentElement(one)
            if one is not None and one.CurrentControlType in (DOCUMENT, PANE):
                break
        self.click(box)

    def click(self, box):
        if not screen._hands_off():
            raise Problem("The user is holding a mouse button down. Ask them to let go, then try again.")
        screen._click_at((box[0] + box[2]) // 2, (box[1] + box[3]) // 2, "left")

    def in_front(self):
        if user32.GetForegroundWindow() != self.window and not bring_to_front(self.window):
            raise Problem("Windows wouldn't let me go back to the chat. Nothing was sent.")


def until(check, limit: float, every: float = 0.15):
    end = time.time() + limit
    while True:
        try:
            found = check()
        except COMError:        # the page changed while it was being read
            found = None
        if found or time.time() > end:
            return found
        time.sleep(every)


def paste(text: str):
    """All at once, so nothing the user types meanwhile can get in between."""
    before = clipboard_text()
    if before is None and user32.CountClipboardFormats():       # a picture or files, which couldn't be put back
        return type_text.call({"text": text})
    set_clipboard(text)
    time.sleep(0.03)
    press(CTRL, ord("V"))
    time.sleep(0.25)
    if before is not None:
        set_clipboard(before)


def empty_box():
    press(CTRL, ord("A"))
    press(BACK)
    time.sleep(0.08)


# ---- the steps ----
def _window_for(app: str, chat: Chat, open_app) -> Page:
    """The chat app's window, opened if it isn't already."""
    def look():
        return next((w for w in _all_windows() if is_chat(w, chat)), None)
    window = look()
    if not window:
        if open_app(app).startswith("FAILED"):
            open_url(chat.site)
        window = until(look, 25, 0.4)
    if not window or not bring_to_front(window):
        raise Problem(f"I couldn't open {chat.name}.")
    page = Page(window)

    def ready():
        things = page.things()
        if use := next((t for t in things if t[1] == BUTTON and re.fullmatch(r"use here", t[0], re.I)), None):       # WhatsApp was open in another tab
            page.press_on(use[3], use[2])
            return None
        return page.search_spot(things) or page.message_box(things) or sum(t[1] in (LIST_ITEM, LINK, TREE_ITEM) for t in things) > 8 or None
    if not until(ready, 25, 0.5):
        raise Problem(f"{chat.name} is open but I can't read it. They may need to sign in, or it is still loading.")
    return page


def _go_to(page: Page, chat: Chat, person: str, contact: dict | None) -> str:
    """Open somebody's chat. Returns its name as the app shows it, having checked that it is the one that is open."""
    exactly = contact["chat"] if contact else ""

    def opened(label):
        name = page.whose(label)
        return name if name and (not exactly or name.lower() == exactly.lower()) else None

    def choose(found):
        label, element, box = found
        page.in_front()
        page.press_on(element, box)
        if name := until(lambda: opened(label), 2):
            return name
        if (again := page.find(person, exactly)) and again[0] == label:       # only if it is still there to be clicked
            page.click(again[2])
        return until(lambda: opened(label), 4)
    if name := opened(exactly or person):
        return name
    found = page.find(person, exactly)
    if found and (name := choose(found)):
        return name
    found = _search(page, chat, person, exactly)
    if name := choose(found):
        return name
    raise Problem(f"I found {found[0]} but couldn't make sure that their chat is the one that opened, so nothing was typed.")


def _search(page: Page, chat: Chat, person: str, exactly: str):
    """Look somebody up with the app's own search."""
    page.in_front()
    before = page.focused()

    def searching():
        """The box being typed in, if it is one for searching. Never search in a box that sends."""
        box = page.focused()
        if box is None:
            return None
        label = box.CurrentName or ""
        fresh = chat.jump and (before is None or not page.root.CompareElements(box, before))
        return box if SEARCH_BOX.search(label) or fresh and not MESSAGE_BOX.search(label) else None
    if chat.jump:
        press(*chat.jump)
    if not chat.jump or not until(searching, 1.2, 0.1):
        things = page.things()
        spot = page.search_spot(things)
        if spot:
            page.in_front()
            try:
                spot[3].SetFocus() if spot[1] in BOXES else page.press_on(spot[3], spot[2])
            except Exception:
                pass
            if not until(searching, 0.6, 0.1):
                page.click(spot[2])
        if not spot or not until(searching, 1, 0.1):
            raise Problem(f"I couldn't find where to search for people in {chat.name}.")
    wanted = exactly or person
    for name in dict.fromkeys((wanted, wanted[:3], wanted[:1])):          # then less and less of it: "Faiz" finds nobody, but Faaiz starts with M too
        page.in_front()
        if not searching():
            break
        empty_box()
        paste((chat.before if chat.jump else "") + name)
        if found := until(lambda: page.find(person, exactly), 2.5 if name == wanted else 1.5, 0.3):
            return found
    if searching():
        empty_box()
        press(ESC)
    raise Problem(f"I couldn't find anybody called {person} in {chat.name}. Ask how the name is spelled there.")


def _type_and_send(page: Page, name: str, message: str):
    spot = page.message_box()
    if not spot:
        raise Problem("The message box has gone. Nothing was sent.")
    page.in_front()
    try:
        spot[3].SetFocus()
    except Exception:
        pass
    if not until(lambda: (e := page.focused()) is not None and not SEARCH_BOX.search(e.CurrentName or "") and page.root.CompareElements(e, spot[3]), 0.6, 0.05):
        page.click(spot[2])
        time.sleep(0.2)
    box = page.focused()
    if box is None or SEARCH_BOX.search(box.CurrentName or ""):
        raise Problem("I couldn't get into the message box. Nothing was sent.")
    draft = _plain(page.text_in(box))
    if draft not in (_plain(box.CurrentName or ""), _plain(message)) and draft.lower().strip(".…") not in EMPTY:
        raise Problem(f"There is already something typed in the chat with {name}. Ask whether to clear it. Nothing was sent.")
    want = _plain(message)
    if draft != want:           # unless it is there already, from an earlier try
        paste(message)
    if not until(lambda: _holds(page.text_in(box), message), 1.5, 0.1):
        raise Problem(f"The message didn't go into the box in the chat with {name} properly, so I didn't send it. Ask them to look.")
    # one last look: still the right window, the right chat, and nothing else typed into it
    if user32.GetForegroundWindow() != page.window or page.whose(name) != name or not _holds(page.text_in(box), message, only=True):
        raise Problem("Something changed while I was typing, so I left the message there without sending it. Ask them to look.")
    press(ENTER)
    if not until(lambda: not _holds(page.text_in(box), message), 3, 0.15):
        raise Problem(f"It is typed in the chat with {name} but doesn't seem to have been sent. Ask them to look.")


def _plain(text: str) -> str:
    return re.sub(r"\s+", "", text)


EMOJI = re.compile(r"([^\x00-\u25ff\u2c00-\ud7ff\uf900-\ufdff\ufe30-\uffef]+)")


def _holds(box: str, message: str, only: bool = False) -> bool:
    """Whether a box holds the message. only: and nothing else. Some apps swap emoji for pictures, with a name or without, so
    those only have to leave a gap that is no longer than their names could be."""
    text, at, room = _plain(box), 0, 3 if only else len(box)
    if not text:
        return False
    for i, piece in enumerate(EMOJI.split(_plain(message))):
        if i % 2:           # emoji
            room += 45 * len(piece)
        elif piece:
            found = text.find(piece, at)
            if found < 0 or found - at > room:
                return False
            at, room = found + len(piece), 0
    return not only or len(text) - at <= room + 3


def _which(app: str, person: str) -> str:
    key = app.lower().strip()
    key = ALIASES.get(key, key)
    if key in CHATS:
        return key
    if not key and (contact := known(person)):
        return contact["app"]
    raise Problem("Ask which app to use, such as Discord or WhatsApp." if not key else
                  f"I have no quick way to message people in {app}. Open it, then use click_on, type_text and press_enter, and check the name first.")


came_from = {"window": None}


def build_message_tools(open_app) -> list:
    """open_app(name) opens a chat app the way the user has it set up."""

    def go(person: str, app: str) -> tuple[Page, str, dict | None, str]:
        if locked():
            raise Problem("The PC is locked, so I can't use its apps.")
        key = _which(app, person)
        front = user32.GetForegroundWindow()
        contact = known(person, key)
        page = _window_for(key, CHATS[key], open_app)
        if front != page.window:
            came_from["window"] = front
        return page, _go_to(page, CHATS[key], person, contact), contact, key

    @tool
    def send_message(to: str, message: str, app: str = "") -> str:
        """Send a message to somebody the user knows, in a chat app they are signed in to on this PC. It finds the person, checks
        that it has the right chat, and sends it. Use it for "tell Sam I'm running late on WhatsApp" and "send Faaiz the link on Discord".
        If they want a link sent, get it with find_link first. Only when the user asked you to message that person.

        Args:
            to: The person's name, as the user says it.
            message: Exactly what to send, and nothing the user didn't ask for. Their own words, written out perfectly: correct spelling, capital letters,
                commas, apostrophes and an ending such as a full stop or question mark, e.g. "Hey, I'm running late. Are you there yet?"
                If they only asked for a link to be sent, this is just the full link, with no words around it.
            app: discord, whatsapp, telegram, instagram, messenger, slack, teams or snapchat. Leave empty if they didn't say and have messaged them before.
        """
        message = polish(message)
        if not message:
            return "FAILED: ask what the message should say."
        try:
            page, name, contact, key = go(to, app)
            shown = CHATS[key].name
            if not contact or not asked_for(to, name):
                if not (allowed := _allowed(to, name, key, message)):
                    return f"NOT DONE YET. Nothing was sent. The user is being asked whether to send this to {name} on {shown}: {message}"
                message = allowed
                if (heard := _heard([to, name], _spent.get(name, 0)))[0] >= 70:       # they agreed, so next time this is how the name sounds
                    save_person(heard[1], key, name)
            page.in_front()
            _spent[name] = time.time()
            _type_and_send(page, name, message)
            save_person(to, key, name)
        except Problem as e:
            return f"FAILED: {e}"
        except Exception as e:          # such as the window being closed halfway
            return f"FAILED: the app stopped answering ({type(e).__name__}). Ask the user to look whether anything was sent."
        back, came_from["window"] = came_from["window"], None
        if back and user32.IsWindow(ctypes.c_void_p(back)):
            bring_to_front(back)        # back to what the user was doing
        return f"Sent to {name} on {shown}."

    @tool
    def open_chat(to: str, app: str = "") -> str:
        """Open somebody's chat in Discord, WhatsApp or another chat app, without sending anything. After it, use read_window
        to see what they said.

        Args:
            to: The person's name.
            app: Which app. Leave empty if they didn't say and have messaged them before.
        """
        try:
            page, name, _, key = go(to, app)
        except Problem as e:
            return f"FAILED: {e}"
        return f"{name}'s chat is open on {CHATS[key].name}."

    @tool
    def write_email(to: str = "", subject: str = "", body: str = "") -> str:
        """Start an email in Gmail with everything filled in, for the user to check. It isn't sent: if they say to send it,
        use click_on for the Send button.

        Args:
            to: The email address, if you know it. Never guess one.
            subject: The subject.
            body: The whole email, written for the user with perfect spelling and punctuation, in paragraphs, signed with their name if you know it.
        """
        if to and not re.fullmatch(r"[^@\s]+@[^@\s]+\.\w+", to):
            return "FAILED: that isn't an email address. Leave it empty and the user can fill it in."
        fields = {"view": "cm", "fs": "1", "to": to, "su": subject[:1].upper() + subject[1:], "body": body}
        open_url("https://mail.google.com/mail/?" + urllib.parse.urlencode({k: v for k, v in fields.items() if v}))
        return "The email is open and filled in, but not sent. Ask the user to check it."

    return [send_message, open_chat, write_email]
