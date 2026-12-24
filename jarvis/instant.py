"""Simple commands, understood and done on this PC in milliseconds without asking Gemini.

Anything not matched exactly here returns None and goes to Gemini.
"""
import random
import re
from datetime import datetime, timedelta

from . import hub, messages, phrases
from .names import resolve, several, spoken
from .planner import briefing, join
from .web import SITES, browser_path

ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                   "fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: i * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
UNITS = {"second": 1, "minute": 60, "hour": 3600}
POLITE = re.compile(r"^(?:(?:hey |ok )?jarvis |please |can you |could you |would you |will you |just |go ahead and |i want you to )+"
                    r"|(?: please| for me| jarvis| now| sir| thanks| thank you)+$")


def number(words: str) -> int | None:
    words = words.replace("-", " ").strip()
    if words.isdigit():
        return int(words)
    if words in ("a", "an"):
        return 1
    if words in ("a hundred", "one hundred", "hundred", "max", "maximum", "full"):
        return 100
    total = 0
    for word in words.split():
        if word not in ONES and word not in TENS:
            return None
        total += ONES.get(word, TENS.get(word, 0))
    return total if words else None


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _yes(what: str) -> str:
    return random.choice([f"{what}, sir.", f"{what}.", f"Right away, sir. {what}."])


class Instant:
    def __init__(self, tools: dict, apps):
        self.tools, self.apps = tools, apps

    def _do(self, reply: str, tool: str, **arguments) -> str:
        result = self.tools[tool].call(arguments)
        return f"That didn't work, sir. {result.removeprefix('FAILED: ')}" if result.startswith("FAILED") else reply

    def _tidy(self, said: str) -> str:
        text = re.sub(r"[^\w\s%:'&+-]", " ", said.lower().replace("%", " percent"))
        text = " ".join(text.split())
        while (shorter := POLITE.sub("", text).strip()) != text:
            text = shorter
        return text

    def might_answer(self, said: str) -> bool:
        """Whether a rule here fits, without doing anything."""
        text = self._tidy(said)
        return messages.answer(said) is not None or bool(phrases.lesson(said)) or any(pattern.fullmatch(text) for pattern, _ in self.RULES)

    def answer(self, said: str) -> str | None:
        if reply := messages.answer(said, self.tools["send_message"].call):
            return reply
        if lesson := phrases.lesson(said):
            return self._teach(*lesson)
        text = self._tidy(said)
        if hub.planner and text in hub.planner.routines:
            return None         # the user's own routines come before anything built in
        for pattern, handler in self.RULES:
            if (match := pattern.fullmatch(text)) and (reply := handler(self, *match.groups())):
                return reply
        return None

    # ---- opening and closing ----
    def _target(self, name: str, browser: str | None):
        """What "open <name>" means here, as (spoken name, tool, arguments), or None if unsure."""
        name = re.sub(r"^(?:up |the |my )+|(?: app| website| site)+$", "", name).strip()
        found = resolve(name, self.apps)
        if browser:         # an app such as TikTok can still be wanted as a website
            url = found[2] if found and found[1] == "site" else SITES.get(name)
            return (name, "open_website", {"url": url, "browser": browser}) if url and browser_path(browser) else None
        if not found:
            return None
        label, kind, target = found
        return (label, "open_app", {"name": target}) if kind == "app" else (label, "open_website", {"url": target})

    def _open(self, what: str):
        if on := re.fullmatch(r"(.+?) (?:on|in|with|using) (?:the |my )?([\w ]+)", what):
            targets = [self._target(on[1], on[2])]
        else:
            whole = self._target(what, None)
            targets = [whole] if whole else [self._target(part, None) for part in re.split(r" and (?:open )?", what)]
        if not all(targets):
            return None
        names = []
        for name, tool, arguments in targets:
            problem = self._do("", tool, **arguments)
            if problem:
                return problem
            names.append({"whatsapp": "WhatsApp", "youtube": "YouTube", "tiktok": "TikTok", "chatgpt": "ChatGPT"}.get(name, name.title())
                         if name.islower() and "." not in name else name)
        return _yes(f"Opening {' and '.join(names)}")

    def _close(self, name: str):
        result = self.tools["close_app"].call({"name": re.sub(r"^(?:the |my )", "", name)})
        return None if result.startswith("FAILED") else _yes(f"Closing {name}")

    def _switch(self, name: str | None, other: str | None):
        name = re.sub(r"^(?:the |my )", "", name or other)
        if re.search(r"\b(?:and|then)\b", name):        # "switch to Discord and say hi to Sam"
            return None
        result = self.tools["switch_to_app"].call({"name": name})
        return None if result.startswith("FAILED") else _yes(f"Switching to {name}")

    def _teach(self, phrase: str, what: str, add: bool):
        """"Make the words movie time open the apps Netflix and Spotify"."""
        opens = several(what, self.apps)
        if not opens or self.tools["save_phrase"].call({"phrase": phrase, "open": "; ".join(opens), "add": add}).startswith("FAILED"):
            return None         # perhaps there is more to it, such as "in the morning"
        return f"Understood, sir. Say {phrase}, Jarvis, and I'll {'also ' if add else ''}open {join([spoken(name) for name in opens])}."

    def _forget_phrase(self, phrase: str):
        return None if self.tools["remove_phrase"].call({"phrase": phrase}).startswith("FAILED") else f"Forgotten, sir. {phrase.capitalize()} does nothing now."

    def _phrases(self):
        mine = [f"{e['say']} opens {join([spoken(name) for name in e['open']])}" for e in phrases.load() if e["open"]]
        return f"{'. '.join(m[:1].upper() + m[1:] for m in mine)}." if mine else "You haven't taught me any yet, sir. Try: make the words game time open the apps, and then their names."

    def _talk(self):
        hub.hands_free = True
        return "I'm all ears, sir. Say that's all when we're done."

    # ---- the day ----
    def _dashboard(self, action: str):
        show = action not in ("close", "hide", "exit", "quit", "shut")
        return self._do(random.choice(("At your service, sir.", "Command centre online, sir.")) if show else "Closing it, sir.",
                        "command_centre", show=show)

    def _add_item(self, item: str, name: str | None):
        if " and " in item or item in ("this", "that", "it", "something"):
            return None         # Gemini can tell "milk and eggs" from "mac and cheese"
        name = (name or "to-do").strip().replace("to do", "to-do")
        return self._do(f"{item.capitalize()} is on your {name} list, sir.", "add_to_list", items=item, name=name)

    def _read_list(self, name: str):
        result = self.tools["read_list"].call({"name": name})
        if result.startswith("FAILED"):
            return f"There's nothing on your {name} list, sir."
        return f"You have {join(result.partition(': ')[2].rstrip('.').split('; '))}."

    # ---- sound ----
    def _volume_to(self, words: str):
        n = number(words)
        return None if n is None or n > 100 else self._do(f"Volume at {n} percent, sir.", "set_volume", level=n)

    def _volume_by(self, direction: str, amount: str | None):
        step = {"a lot": 30, "way": 30}.get((amount or "").strip()) or number((amount or "").removeprefix("by ").strip()) or 12
        return self._do(f"Turned {direction}.", "set_volume", change=step if direction == "up" else -step)

    def _date(self):
        now = datetime.now()
        return f"It's {now:%A}, the {ordinal(now.day)} of {now:%B %Y}, sir."

    def _time(self):
        return f"It's {datetime.now():%I:%M %p}, sir.".replace("It's 0", "It's ")

    def _timer(self, amount: str, unit: str):
        n = number(amount)
        if not n:
            return None
        spoken = f"{n} {unit}{'' if n == 1 else 's'}"
        return self._do(f"{spoken}, starting now.", "set_timer", seconds=n * UNITS[unit], label=f"{n} {unit} timer")

    def _media(action: str, reply: str):
        return lambda self, *_: self._do(reply, "control_media", action=action)

    def _shortcut(name: str, reply: str):
        return lambda self, *_: self._do(reply, "press_shortcut", name=name)

    RULES = [(re.compile(p), h) for p, h in [
        (r"(?:set |start |put on )?(?:a |an )?(?:timer (?:for|of) )([\w -]+?) (second|minute|hour)s?", _timer),
        (r"(?:set |start |put on )?(?:a |an )?([\w-]+(?: [\w-]+)?) (second|minute|hour)s? timer", _timer),
        (r"(?:what(?:'s| is) (?:the )?time(?: is it)?|what time is it|tell me the time)", _time),
        (r"(?:what(?:'s| is) (?:the |today's )?date(?: today)?|what(?:'s| is) today|what day is it(?: today)?)", _date),
        (r"(?:turn|set|put|change)? ?(?:the |my )?volume (?:down |up )?(?:to|at) ([\w -]+?)(?: percent)?", _volume_to),
        (r"turn (?:it|the volume|the sound|the music) (?:down |up )?to ([\w -]+?)(?: percent)?", _volume_to),
        (r"(?:turn |put )?(?:it |the volume |volume |the sound |the music )(up|down)( a bit| a little| a lot| by [\w -]+)?", _volume_by),
        (r"turn (up|down)(?: the volume| the music| the sound)( a bit| a little| a lot)?", _volume_by),
        (r"(?:mute|mute (?:it|the sound|the pc|the volume))", lambda self: self._do("Muted.", "set_volume", mute=True)),
        (r"(?:unmute|unmute (?:it|the sound|the pc|the volume))", lambda self: self._do("Sound's back, sir.", "set_volume", mute=False)),
        (r"(?:pause|play|resume|unpause)(?: (?:it|the music|the song|the video|music))?", _media("play_pause", "Done.")),
        (r"(?:next|skip)(?: (?:the |this )?(?:song|track|one|it))?|play the next (?:song|track)", _media("next", "Next one.")),
        (r"(?:previous|last)(?: (?:song|track|one))|go back a (?:song|track)", _media("previous", "Going back.")),
        (r"(?:take|grab) (?:a |me a )?screen ?shot", lambda self: self._do("Screenshot saved to your Pictures, sir.", "take_screenshot")),
        (r"lock (?:the |my )?(?:pc|computer|laptop|screen)", lambda self: self._do("Locked.", "lock_pc")),
        (r"(?:show|go to)(?: me)? (?:the |my )?desktop|minimi[sz]e everything", _shortcut("show_desktop", "There you are.")),
        (r"(?:forget|remove|delete|get rid of) (?:the |my )?(?:words?|phrase|code ?word) (.+)", _forget_phrase),
        (r"what(?:'s| is| are) my (?:phrases?|words|code ?words)|what (?:phrases|words) (?:do i have|do you know|have i taught you)", _phrases),
        (r"(open|show|show me|bring up|pull up|launch|start|close|hide|exit|quit|shut) (?:up |down )?(?:the |my |your )?"
         r"(?:command cent(?:re|er)|dash ?board|control (?:room|cent(?:re|er))|hud)", _dashboard),
        (r"good morning|(?:give me )?(?:my |the |a )?(?:daily |morning )?briefing|brief me|what(?:'s| is| does) my day look(?:ing)? like",
         lambda self: briefing()),
        (r"what(?:'s| is| do i have) (?:on |in )?(?:my |the )?(?:calendar|schedule|agenda)(?: for)?(?: today)?|what(?:'s| is) on today|what do i have (?:on )?today",
         lambda self: hub.planner.describe(datetime.now())),
        (r"what(?:'s| is| do i have) (?:on |in )?(?:my |the )?(?:calendar|schedule|agenda)(?: for)? tomorrow|what do i have (?:on )?tomorrow",
         lambda self: hub.planner.describe(datetime.now() + timedelta(days=1))),
        (r"(?:add|put) (.+?) (?:to|on|onto) (?:my |the )?(to[ -]do |shopping |grocery )?list", _add_item),
        (r"(?:what(?:'s| is) on|read(?: me| out)?) (?:my |the )?(to[ -]do|shopping|grocery) list", _read_list),
        (r"play (.+?) (?:on|in) youtube", lambda self, q: self._do(_yes(f"Playing {q}"), "play_on_youtube", query=q)),
        (r"(?:open|launch|start|load|bring up|pull up) (.+)", _open),
        (r"(?:switch|swap|go back) to (.+)|bring (.+?) (?:to the front|forward|up)", _switch),
        (r"(?:let's|can we|i want to|i wanna) (?:talk|chat|have a (?:chat|conversation|talk))|(?:start |turn on )?conversation mode(?: on)?|keep listening|stay with me", _talk),
        (r"scroll (up|down)(?: a bit| a little)?|scroll (?:to|back to) the (top|bottom)",
         lambda self, way, end: self._do("There you go.", "scroll", direction=way or end)),
        (r"(?:close|quit|exit) (.+)", _close),
    ]]
