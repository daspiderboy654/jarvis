"""The user's own phrases: say "Wakey wakey, Jarvis" and he opens some apps and has a quick chat.

They are kept in phrases.json as a list of {"say", "open", "when", "at", "days", "chat", "also", "ran"}."""
import difflib
import json
import os
import random
import re
import threading
import traceback
from datetime import datetime, timedelta

from . import config, hub
from .names import several, spoken
from .toolkit import tool

FILE = config.HOME / "phrases.json"
ANY = "any time"
WHEN = (ANY, "morning", "afternoon", "evening", "night")
DAYS = ("every day", "weekdays", "weekends")
START = [{"say": "wakey wakey", "open": [], "chat": True}]       # there from the start, waiting for its apps

HELLOS = {
    "morning": ("Good morning, sir.", "Rise and shine, sir.", "Morning, sir."),
    "afternoon": ("Good afternoon, sir.", "Afternoon, sir."),
    "evening": ("Good evening, sir.", "Evening, sir."),
    "night": ("Burning the midnight oil, sir.", "Up late, I see, sir."),
}
ON_IT = "Right away, sir."
lock = threading.RLock()
_read = {"stamp": None, "phrases": []}


def period(now: datetime | None = None) -> str:
    hour = (now or datetime.now()).hour
    return "night" if hour < 4 or hour >= 23 else "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"


def hello(now: datetime | None = None) -> str:
    return random.choice(HELLOS[period(now)])


# ---- the file ----
def _clean(entry) -> dict | None:
    """The file can be edited by hand, so take nothing for granted."""
    if not isinstance(entry, dict) or not _words(str(entry.get("say", ""))):
        return None
    apps = entry.get("open") if isinstance(entry.get("open"), list) else []
    at = str(entry.get("at") or "")
    return {"say": " ".join(str(entry["say"]).lower().split()), "open": [str(a) for a in apps if str(a).strip()][:12],
            "when": entry.get("when") if entry.get("when") in WHEN else ANY,
            "at": at if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at) else "",
            "days": entry.get("days") if entry.get("days") in DAYS else DAYS[0],
            "chat": bool(entry.get("chat", True)), "also": str(entry.get("also") or "")[:500], "ran": str(entry.get("ran") or "")}


def load() -> list[dict]:
    with lock:
        try:
            stamp = FILE.stat().st_mtime_ns
            if stamp != _read["stamp"]:
                saved = json.loads(FILE.read_text(encoding="utf-8-sig"))
                _read.update(stamp=stamp, phrases=[e for e in map(_clean, saved if isinstance(saved, list) else []) if e])
        except FileNotFoundError:
            _read.update(stamp=None, phrases=[_clean(e) for e in START])
        except (OSError, ValueError):       # half saved, or a slip while editing it: keep what we had
            pass
        return [dict(e) for e in _read["phrases"]]


def save(entries: list[dict]):
    with lock:
        new = FILE.with_suffix(".new")
        new.write_text(json.dumps([e for e in map(_clean, entries) if e], indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(new, FILE)
        _read["stamp"] = None


def put(entry: dict, instead_of: tuple[str, str] | None = None):
    """Add a phrase, or replace the one with the same words and time of day."""
    entry = _clean(entry)
    with lock:
        gone = {(entry["say"], entry["when"]), instead_of}
        save([e for e in load() if (e["say"], e["when"]) not in gone] + [entry])


# ---- recognising them ----
NAME = re.compile(r"\b(?:jarvis|jarvins?|jervis|jarvi|javis|travis|service)\b", re.I)
CANT_BE = {"yes", "no", "yeah", "yep", "nope", "ok", "okay", "stop", "cancel", "quiet", "be quiet", "never mind", "do it", "go ahead"}
# A greeting gets a chat. Anything else just gets done, unless the user wants a chat with it too.
GREETING = re.compile(r"\b(?:wak\w*|good (?:morning|afternoon|evening|day)|morning|hello|hi|hiya|hey|home|back|rise|shine|honey|arrived|what's up|sup)\b", re.I)
PARTING = re.compile(r"\b(?:good ?night|night night|bed ?time|sleep|bye|goodbye|see you|leaving|heading out|going out)\b", re.I)


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", re.sub(r"['’]", "", text.lower()))


def _bones(words: list[str]) -> str:
    """Just the consonants, roughly as they sound, so that "wiki wiki" is still "wakey wakey"."""
    text = " ".join(words)
    for was, now in (("ph", "f"), ("ck", "k"), ("wh", "w"), ("c", "k"), ("q", "k"), ("z", "s")):
        text = text.replace(was, now)
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouyh]", "", text))


def same(heard: list[str], phrase: list[str]) -> bool:
    if not heard or not phrase:
        return False
    if heard == phrase:
        return True
    bones = _bones(phrase)
    if len(heard) == len(phrase) and len(bones.replace(" ", "")) >= 4 and _bones(heard) == bones:
        return True
    one, other = "".join(heard), "".join(phrase)
    return one == other or len(other) > 4 and difflib.SequenceMatcher(None, one, other).ratio() >= 0.86


def names() -> list[str]:
    """Everything that works as a phrase, including the routines the user has taught him."""
    routines = list(hub.planner.routines) if hub.planner else []
    return list(dict.fromkeys([e["say"] for e in load()] + routines))


def find(text: str) -> str | None:
    """The phrase, if that is all the user said."""
    heard = _words(NAME.sub(" ", text))
    known = [(name, _words(name)) for name in names()]
    for exactly in (True, False):
        words = heard
        while words:
            for name, phrase in known:
                if words == phrase or not exactly and same(words, phrase):
                    return name
            if words[0] not in ("hey", "ok", "okay", "please", "open", "start", "run", "its"):      # "open homework" is as good as "homework"
                break
            words = words[1:]
            if not exactly:
                break
    return None


def called(text: str) -> tuple[str | None, str]:
    """Looks for a phrase said together with his name, as in "Wakey wakey, Jarvis". Returns it, and anything said after that."""
    found = list(NAME.finditer(text))
    for i, name in reversed(list(enumerate(found))):
        after = text[name.end():]
        before = _words(text[found[i - 1].end() if i else 0:name.start()])
        for phrase in names():
            words = _words(phrase)
            if i:       # "Hey Jarvis, what does wakey wakey, Jarvis, do?" is a question about it
                tails = [before]
            else:       # someone may have been talking just before
                tails = [before[-size:] for size in (len(words), len(words) + 1, len(words) - 1) if 0 < size <= len(before)]
            if any(same(tail, words) for tail in tails):
                return phrase, after.strip(" ,.!?")
        if phrase := find(after):
            return phrase, ""
    return None, ""


# ---- teaching them out loud ----
OPENS = r"(?P<verb>opens?|launch(?:es)?|starts?|loads?|brings? up|pulls? up|turns? on)(?: up)?"
WORDS = r"(?:words?|phrases?|code ?words?|key ?words?|sentence|saying|command)"
WHEN_I_SAY = r"(?:when|if|whenever|any ?time|every ?time)(?: that)? i (?:say|tell you|shout)"
MAKE_IT = r"(?:(?:make|set|have) it (?:so )?(?:that |where )?|i want (?:it )?(?:so )?(?:that )?|from now on,? |remember (?:that )?)?"
LESSONS = [re.compile(p) for p in (
    rf"(?:make|set|have|let|get|teach yourself)(?: it so)?(?: that)?(?: the| my| these| this)?(?: new)? {WORDS}:? (?P<say>.+?),? {OPENS} (?P<what>.+)",
    rf"{MAKE_IT}{WHEN_I_SAY}(?: to you)?(?: the)?(?: {WORDS})?:? (?P<say>.+?),? {OPENS} (?P<what>.+)",
    rf"{OPENS} (?P<what>.+?),? {WHEN_I_SAY}(?: the)?(?: {WORDS})?:? (?P<say>.+)",
    rf"(?:add|create|make|save)(?: me)? (?:a |the )?(?:new )?{WORDS}(?: called| named)?:? (?P<say>.+?),? {OPENS} (?P<what>.+)",
)]
# What people put between the phrase and "open": "it means open...", "you should open...", "I want you to open..."
MUST = r"(?:means?|should|shall|will|would|can|could|must|has to|have to|needs? to)"
JOINING = re.compile(rf"[, ]+(?:(?:it|that|this|they|you) {MUST}(?: that)?(?: you)?(?: to)?|{MUST}(?: you)?|i want (?:you|it) to|i'd like you to|"
                     r"so (?:that )?(?:it|you|they)|make it|then|please|just|also|to|and|that|which|(?<!thank )(?<!love )(?<!miss )(?<!see )you)$")
STARTED = re.compile(rf"^(?:(?:make|set|have|let)(?: it so)?(?: that)?(?: the| my| these| this)?(?: new)? {WORDS}|{MAKE_IT}{WHEN_I_SAY})\b")


def _request(text: str) -> str:
    text = re.sub(r"[\"“”«»*]", "", text.replace("’", "'").lower()).strip(" .!?,")
    return re.sub(rf"^(?:(?:hey|ok|okay|please|can you|could you|i want you to|now|and|so)\b[\s,]*|{NAME.pattern}[\s,.!]*)+", "", text).strip()


def lesson(text: str) -> tuple[str, str, bool] | None:
    """Understands "make the words movie time open the apps Netflix and Spotify". Returns (phrase, what to open, whether to
    add that to what it opens already)."""
    text = _request(text)
    for pattern in LESSONS:
        if match := pattern.fullmatch(text):
            say, add = match["say"], False
            if match.start("say") < match.start("what"):
                it = re.compile(r"[, ]+(?:it|that)$" if match["verb"].endswith("s") else r"$^")        # "it opens"
                while joining := JOINING.search(say) or it.search(say):
                    say, add = say[:joining.start()], add or "also" in joining[0]
            say = " ".join(NAME.sub(" ", say).replace(",", " ").split())
            if _words(say):
                return say, match["what"], add
    return None


def half_taught(text: str) -> bool:
    """Whether they have begun "make the words movie time..." and not yet said what it should open."""
    return bool(STARTED.search(_request(text))) and not lesson(text)


def pick(say: str, now: datetime | None = None) -> dict | None:
    """What a phrase does at this time of day."""
    entries = [e for e in load() if e["say"] == say]
    part = period(now)
    return next((e for e in entries if e["when"] == part), None) or next((e for e in entries if e["when"] == ANY), None)


def due(now: datetime) -> list[dict]:
    """Phrases that run by themselves at a set time. Up to ten minutes late, in case the PC was just starting."""
    found, entries, weekend = [], load(), now.weekday() > 4
    for entry in entries:
        today = entry["days"] == "every day" or (entry["days"] == "weekends") == weekend
        if not entry["at"] or not today or entry["ran"] == f"{now:%Y-%m-%d}":
            continue
        start = datetime.combine(now.date(), datetime.strptime(entry["at"], "%H:%M").time())
        if start <= now < start + timedelta(minutes=10):
            entry["ran"] = f"{now:%Y-%m-%d}"
            found.append(entry)
    if found:
        save(entries)
    return found


# ---- doing them ----
def first_words(entry: dict) -> str:
    """What he says at once, while the apps open."""
    if PARTING.search(entry["say"]):
        return "Good night, sir. Sleep well." if re.search("night|bed|sleep", entry["say"]) else "Until next time, sir."
    return hello() if entry["chat"] else ON_IT


def open_all(entry: dict, tools: dict) -> tuple[list[str], list[str]]:
    """Returns what was opened and what couldn't be."""
    done, failed = [], []
    for name in entry["open"]:
        try:
            (failed if tools["open_app"].call({"name": name}).startswith("FAILED") else done).append(name)
        except Exception:
            traceback.print_exc()
            failed.append(name)
    return done, failed


def build_phrase_tools(apps) -> list:

    @tool
    def save_phrase(phrase: str, open: str = "", also: str = "", when: str = ANY, at: str = "", days: str = "every day", chat: str = "",
                    add: bool = False) -> str:
        """Teach a phrase of the user's own, any words they like, such as "wakey wakey" or "game time". When they say it with
        your name, the apps open by themselves. Use this for "make the words ... open the apps ..." and "when I say ..., open ...".
        Also use it to change a phrase.

        Args:
            phrase: What the user will say, without "Jarvis".
            open: Apps and websites to open, separated by semicolons, e.g. "Brave; Spotify".
            also: Anything else to do, in plain words, e.g. "set the volume to 40".
            when: One of any time, morning, afternoon, evening, night. The same phrase can do different things at different times of day.
            at: Only if it should also run by itself, the time as HH:MM, e.g. "08:00".
            days: For at: every day, weekdays or weekends.
            chat: "yes" if you should also greet them and have a quick chat, "no" if not. Leave empty unless they said.
            add: true to keep what the phrase opens already and add these.
        """
        say = " ".join(re.sub(r"[^\w'& +-]", " ", NAME.sub(" ", phrase.replace("’", "'"))).lower().split())
        if not _words(say):
            return "FAILED: ask the user what they want to say."
        if say in CANT_BE:
            return f"FAILED: {say!r} already means something in a conversation. Ask for different words."
        opens = []
        for name in filter(str.strip, open.split(";")):
            if not (found := several(name, apps)):
                return f"FAILED: there is no app or website called {name.strip()}. Nothing was saved."
            opens += found
        if when not in WHEN or days not in DAYS or (at and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at)):
            return f"FAILED: when must be one of {', '.join(WHEN)}, days one of {', '.join(DAYS)}, and at like 08:00."
        with lock:
            known = find(say)
            say = known if any(e["say"] == known for e in load()) else say
            old = next((e for e in load() if (e["say"], e["when"]) == (say, when)), None)
            if old and (add or not opens and not also):         # adding to it, or only changing its time or chat
                opens = list(dict.fromkeys(old["open"] + opens))
                also, at = also or old["also"], at or old["at"]
                days = old["days"] if days == DAYS[0] else days
            talk = chat.lower().startswith(("y", "t")) if chat else old["chat"] if old else bool(GREETING.search(say))
            put({"say": say, "open": opens, "also": also, "when": when, "at": at, "days": days, "chat": talk})
        part = "" if when == ANY else " at night" if when == "night" else f" in the {when}"
        return (f"Saved. \"{say}, Jarvis\"{part} opens {', '.join(map(spoken, opens)) or 'nothing yet'}{f', and does: {also}' if also else ''}"
                f"{f'. It also runs by itself at {at}, {days}' if at else ''}{', and you have a quick chat' if talk else ''}.")

    @tool
    def remove_phrase(phrase: str) -> str:
        """Delete one of the user's own phrases.

        Args:
            phrase: The phrase.
        """
        say, entries = find(phrase), load()
        if not any(e["say"] == say for e in entries):
            return f"FAILED: no phrase {phrase!r}. Phrases: {', '.join(dict.fromkeys(e['say'] for e in entries)) or 'none'}."
        save([e for e in entries if e["say"] != say])
        return f"Removed {say}."

    return [save_phrase, remove_phrase]


def for_the_model() -> str:
    """The phrases in a few words, for the system prompt."""
    return "\n- ".join(f"{e['say']}{'' if e['when'] == ANY else ' (' + e['when'] + ')'}: opens {', '.join(map(spoken, e['open'])) or 'nothing yet'}"
                       f"{'; ' + e['also'] if e['also'] else ''}" for e in load())
