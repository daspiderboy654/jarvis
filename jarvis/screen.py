"""Working in the window the user has in front: click things by name, scroll, press Enter and read the text."""
import ctypes
import difflib
import io
import json
import os
import re
import threading
import time
from ctypes import wintypes

from . import hub
from .desktop import click_at, press
from .toolkit import tool

user32 = ctypes.windll.user32
for name in ("GetForegroundWindow", "GetWindow", "GetAncestor", "WindowFromPoint"):
    getattr(user32, name).restype = ctypes.c_void_p
user32.WindowFromPoint.argtypes = [wintypes.POINT]

BUTTON, CHECK_BOX, COMBO_BOX, EDIT, LINK, LIST_ITEM, MENU_ITEM, RADIO, TAB, TEXT, TREE_ITEM, DOCUMENT, SPLIT = (
    50000, 50002, 50003, 50004, 50005, 50007, 50011, 50013, 50019, 50020, 50024, 50030, 50031)
MADE_TO_CLICK = {BUTTON, CHECK_BOX, COMBO_BOX, EDIT, LINK, LIST_ITEM, MENU_ITEM, RADIO, TAB, TREE_ITEM, SPLIT}
KINDS = {"button": {BUTTON, SPLIT}, "link": {LINK}, "tab": {TAB}, "box": {EDIT, CHECK_BOX, COMBO_BOX}, "bar": {EDIT, COMBO_BOX},
         "field": {EDIT, COMBO_BOX}, "checkbox": {CHECK_BOX}, "menu": {MENU_ITEM, BUTTON}, "icon": MADE_TO_CLICK, "option": MADE_TO_CLICK}


# ---- asking first ----
# These can't be taken back, so the user has to have asked for exactly that ("click send", "delete it"), or say yes when asked.
# Spending money always needs a yes.
MONEY = re.compile(r"\b(?:buy|pay|purchase|order|check ?out|donate|bid)\b", re.I)
RISKY = re.compile(r"\b(?:send|post|publish|share|tweet|delete|remove|erase|uninstall|format|reset|submit|confirm|accept|agree|allow|"
                   r"transfer|unsubscribe|unfriend|block|leave|(?:sign|log) ?out|book|discard|enter)\b", re.I)
YES = re.compile(r"\b(?:yes|yeah|yep|yup|sure|do it|go ahead|go for it|please do|confirm|okay|ok)\b", re.I)
NO = re.compile(r"\b(?:no|nope|don'?t|do not|not|never|stop|cancel|wait)\b", re.I)
# An answer that is nothing but a yes: "sure", "yeah send it", "go on then". "Send it to Sam instead" is not one.
AGREEING = set("yes yeah yea yep yup ya aye sure okay ok alright send share go do confirm confirmed correct right exactly absolutely definitely course perfect fine good great please".split())
BESIDES = set("it that this to him her them the a link message now then thanks thank you sir jarvis hey just on ahead for of all sounds i said mate bro man and thats id like".split())
_waiting = {"for": None, "since": 0.0}


def _asked_outright(word: str) -> bool:
    word = re.escape(word)
    return bool(re.search(rf"\b(?:click|press|hit|tap|push|select|choose)\b.*\b{word}|\b{word} (?:it|that|this|them)\b", hub.said, re.I))


def needs_yes(what: str) -> str | None:
    """None if this may go ahead, otherwise what to tell the model. It can't be talked round: only the user's own words count."""
    money, risky = MONEY.search(what), RISKY.findall(what)
    if not money and (not risky or all(map(_asked_outright, risky))):
        return None
    return confirm(what)


def agreed(said: str, also: str = "") -> bool:
    """Whether that is a plain yes. also: words that may be in it, such as the name of the person asked about."""
    words = re.findall(r"[^\W_]+", re.sub(r"['’]", "", said.lower()))
    return not NO.search(said) and any(w in AGREEING for w in words) and all(w in AGREEING | BESIDES or w in also.lower().split() for w in words)


def confirm(what: str) -> str | None:
    """The same, for things that always need a yes."""
    if _waiting["for"] == what.lower() and _waiting["since"] < hub.said_at and time.time() - _waiting["since"] < 120 and (YES.search(hub.said) or agreed(hub.said)) and not NO.search(hub.said):
        _waiting["for"] = None
        return None
    _waiting.update({"for": what.lower(), "since": time.time()})
    hub.question = f"Shall I go ahead with \"{what}\", sir?"
    return f'NOT DONE YET. Ask the user whether to go ahead with "{what}". If they say yes, call this again in exactly the same way.'


def address(window: int) -> str:
    """The address of the page a browser window shows, or "" if it isn't showing one."""
    root, api, _ = _automation()
    boxes = root.ElementFromHandle(window).FindAll(api.TreeScope_Descendants, root.CreatePropertyCondition(api.UIA_ControlTypePropertyId, EDIT))
    top = min((boxes.GetElement(i) for i in range(min(boxes.Length, 30))), key=lambda b: (b.CurrentBoundingRectangle.bottom <= 0, b.CurrentBoundingRectangle.top), default=None)
    pattern = top and top.GetCurrentPattern(api.UIA_ValuePatternId)       # the address bar is above the page
    value = (pattern.QueryInterface(api.IUIAutomationValuePattern).CurrentValue or "").strip() if pattern else ""
    if not re.fullmatch(r"(?:https?://)?(?:[\w-]+(?:\.[\w-]+)+|localhost)(?::\d+)?(?:/\S*)?", value):
        return ""
    return value if value.startswith("http") else f"https://{value}"


# ---- finding things ----
_local, _making = threading.local(), threading.Lock()


def _automation():
    """Windows' accessibility service, which knows the name and place of every button."""
    if not hasattr(_local, "found"):
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        with _making:
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as api
        root = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=api.IUIAutomation)
        wanted = root.CreateCacheRequest()
        for name in ("Name", "ControlType", "BoundingRectangle", "IsOffscreen"):
            wanted.AddProperty(getattr(api, f"UIA_{name}PropertyId"))
        _local.found = root, api, wanted
    return _local.found


def front_window() -> int | None:
    """The window the user is working in, never one of Jarvis's own."""
    window, pid = user32.GetForegroundWindow(), wintypes.DWORD()
    while window:
        handle = ctypes.c_void_p(window)
        user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if pid.value != os.getpid() and user32.IsWindowVisible(handle) and not user32.IsIconic(handle) and user32.GetWindowTextLengthW(handle):
            return window
        window = user32.GetWindow(handle, 2)        # the next one behind it
    return None


def _elements(window: int):
    """(name, kind, (left, top, right, bottom), element) for everything on show in a window."""
    root, api, wanted = _automation()
    found = root.ElementFromHandle(window).FindAllBuildCache(api.TreeScope_Descendants, root.ControlViewCondition, wanted)
    for i in range(found.Length):
        element = found.GetElement(i)
        box = element.CachedBoundingRectangle
        if element.CachedName and not element.CachedIsOffscreen and box.right - box.left > 2 and box.bottom - box.top > 2:
            yield element.CachedName, element.CachedControlType, (box.left, box.top, box.right, box.bottom), element


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.lower()))


def match(name: str, kind: int, wanted: str) -> float:
    """How well something on screen fits what the user called it, from 0 to about 120."""
    words = wanted.split()
    kinds = KINDS.get(words[-1]) if len(words) > 1 else None
    best = 0.0
    for want in {wanted, " ".join(words[:-1]) if kinds else wanted}:
        if name == want:
            score = 100
        elif name.startswith(want + " "):
            score = 85
        elif all(w in name.split() for w in want.split()):
            score = 70
        elif len(want) > 3 and difflib.SequenceMatcher(None, name, want).ratio() > 0.82:
            score = 60
        else:
            continue
        best = max(best, score - min(20, abs(len(name) - len(want)) / 8))
    return best and best + (10 if kind in MADE_TO_CLICK else 0) + (10 if kinds and kind in kinds else 0)


def find(window: int, what: str):
    wanted = re.sub(r"^(?:the|a|an|on|my) ", "", _plain(what))
    if not wanted:
        return None
    scored = [(match(_plain(name), kind, wanted), -box[1], name, box) for name, kind, box, _ in _elements(window)]
    best = max(scored, default=(0, 0, "", None))
    return (best[2], best[3]) if best[0] > 0 else None


def picture_of(window: int) -> tuple[bytes, tuple[int, int, int, int]]:
    from PIL import ImageGrab
    box = wintypes.RECT()
    user32.GetWindowRect(ctypes.c_void_p(window), ctypes.byref(box))
    area = (box.left, box.top, box.right, box.bottom)
    picture = ImageGrab.grab(area, all_screens=True).convert("RGB")
    picture.thumbnail((1600, 1600))
    data = io.BytesIO()
    picture.save(data, "JPEG", quality=85)
    return data.getvalue(), area


def read_spot(answer: str, area) -> tuple[str, tuple[int, int, int, int]] | None:
    """The AI's answer about where something is, turned into a place on the screen."""
    try:
        found = json.loads(re.search(r"\{.*\}", answer, re.S).group())
        top, left, bottom, right = (min(1000, max(0, float(n))) / 1000 for n in found["box_2d"])
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    wide, high = area[2] - area[0], area[3] - area[1]
    return str(found.get("label") or ""), (round(area[0] + left * wide), round(area[1] + top * high),
                                          round(area[0] + right * wide), round(area[1] + bottom * high))


# ---- the mouse ----
def _hands_off(patience: float = 2.0) -> bool:
    """Wait for the user to let go of the mouse buttons: Windows drops a click made while one is already held down."""
    end = time.time() + patience
    while any(user32.GetAsyncKeyState(button) & 0x8000 for button in (1, 2)):
        if time.time() > end:
            return False
        time.sleep(0.01)
    return True


def _click_at(x: int, y: int, how: str):
    was = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(was))
    click_at(x, y, how)
    time.sleep(0.08)
    if how != "right":          # a right-click menu can depend on where the mouse is
        user32.SetCursorPos(was.x, was.y)


def build_screen_tools(point_at):
    """point_at(what, picture) asks the AI where something is in a picture."""

    @tool
    def click_on(what: str, how: str = "left") -> str:
        """Click something in the window in front: a button, link, tab, menu, box or picture. Waits a moment for it to appear.
        Only when the user asked for something that needs it. Click a text box before typing in it.

        Args:
            what: The words on it, e.g. "Subscribe", or what it looks like if it has none, e.g. "first video" or "gear icon".
            how: left, double or right.
        """
        if how not in ("left", "double", "right"):
            return "FAILED: how must be left, double or right."
        window, spot, give_up = None, None, time.time() + 2.5
        while not spot and time.time() < give_up:
            window = front_window()
            spot = window and find(window, what)
            if not spot:
                time.sleep(0.3)
        if not window:
            return "FAILED: no window is open."
        if not spot:            # no name to go by, so look at it instead
            picture, area = picture_of(window)
            spot = read_spot(point_at(what, picture), area)
        if not spot:
            return f"FAILED: there's no {what!r} in the window in front."
        label, box = spot
        label = " ".join(label.split())[:80] or what
        if question := needs_yes(label if label.lower() == what.lower() else f"{label} ({what})" if RISKY.search(what) or MONEY.search(what) else label):
            return question
        x, y = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
        on_top = user32.GetAncestor(ctypes.c_void_p(user32.WindowFromPoint(wintypes.POINT(x, y))), 2)
        if on_top != user32.GetAncestor(ctypes.c_void_p(window), 2) and not _same_program(on_top, window):
            return f"FAILED: another window is covering {label!r}."
        if not _hands_off():
            return "FAILED: the user is holding a mouse button down. Ask them to let go, then try again."
        _click_at(x, y, how)
        return f"Clicked {label!r}."

    @tool
    def scroll(direction: str, amount: int = 1) -> str:
        """Scroll the window in front.

        Args:
            direction: up, down, top or bottom.
            amount: How many screens, from 1 to 10.
        """
        if direction in ("top", "bottom"):
            press(0x11, 0x24 if direction == "top" else 0x23)
            return "Done."
        window = front_window()
        if direction not in ("up", "down") or not window:
            return "FAILED: direction must be up, down, top or bottom." if window else "FAILED: no window is open."
        box, was = wintypes.RECT(), wintypes.POINT()
        user32.GetWindowRect(ctypes.c_void_p(window), ctypes.byref(box))
        user32.GetCursorPos(ctypes.byref(was))
        user32.SetCursorPos((box.left + box.right) // 2, (box.top + box.bottom) // 2)
        for _ in range(6 * max(1, min(10, amount))):
            user32.mouse_event(0x0800, 0, 0, ctypes.c_ulong(120 if direction == "up" else -120), 0)
            time.sleep(0.015)
        user32.SetCursorPos(was.x, was.y)
        return "Done."

    @tool
    def press_enter() -> str:
        """Press Enter in the window in front, to search, send or submit what was typed."""
        if not re.search(r"\b(?:enter|search|go to|look up|google|(?:send|submit|post) (?:it|that|this))\b", hub.said, re.I):
            if question := needs_yes("press enter"):
                return question
        press(0x0D)
        return "Done."

    @tool
    def read_window() -> str:
        """Read all the text in the window in front, such as an article, email, document or chat, including parts that
        are scrolled out of view. Use it to summarise, explain or answer questions about "this page" or "this". For
        pictures, videos and layout use look_at_screen."""
        window = front_window()
        if not window:
            return "FAILED: no window is open."
        for attempt in range(3):        # browsers only start describing a page once somebody asks
            text = window_text(window)
            if len(text) > 200 or attempt == 2:
                break
            time.sleep(0.4)
        title = ctypes.create_unicode_buffer(300)
        user32.GetWindowTextW(ctypes.c_void_p(window), title, 300)
        return f"{title.value}\n\n{text[:14000]}" if text else "FAILED: this window has no readable text. Try look_at_screen."

    return [click_on, scroll, press_enter, read_window]


def _same_program(one: int | None, other: int) -> bool:
    """Menus and pop-ups are often windows of their own."""
    pids = [wintypes.DWORD(), wintypes.DWORD()]
    for window, pid in zip((one, other), pids):
        user32.GetWindowThreadProcessId(ctypes.c_void_p(window), ctypes.byref(pid))
    return bool(one) and pids[0].value == pids[1].value


def window_text(window: int) -> str:
    root, api, _ = _automation()
    top = root.ElementFromHandle(window)
    longest = ""
    for kind in (api.UIA_DocumentControlTypeId, api.UIA_EditControlTypeId):
        found = top.FindAll(api.TreeScope_Descendants, root.CreatePropertyCondition(api.UIA_ControlTypePropertyId, kind))
        for i in range(min(found.Length, 12)):
            element = found.GetElement(i)
            if element.CurrentIsPassword:
                continue
            if pattern := element.GetCurrentPattern(api.UIA_TextPatternId):
                text = pattern.QueryInterface(api.IUIAutomationTextPattern).DocumentRange.GetText(20000)
                longest = max(longest, re.sub(r"\s*\n\s*", "\n", text.replace("\ufffc", " ")).strip(), key=len)
        if len(longest) > 200:
            return longest
    names = dict.fromkeys(name for name, kind, _, _ in _elements(window) if kind == TEXT)
    return max(longest, "\n".join(names), key=len)
