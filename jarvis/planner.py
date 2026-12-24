"""Calendar and lists. They are kept in a file on this PC, so they survive a restart."""
import difflib
import json
import os
import re
import threading
import time
import traceback
from datetime import datetime, timedelta

from . import config, hub, lookup, phrases
from .toolkit import tool

FILE = config.HOME / "planner.json"


def clock(when: datetime) -> str:
    return f"{when:%I:%M %p}".lstrip("0").replace(":00 ", " ")


def day(when: datetime, now: datetime | None = None) -> str:
    days = (when.date() - (now or datetime.now()).date()).days
    if 1 < days < 7:
        return f"{when:%A}"
    return {0: "today", 1: "tomorrow", -1: "yesterday"}.get(days) or f"{when:%A} {when.day} {when:%B}"


def join(parts: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(parts[:-1]), *parts[-1:]]))


def list_name(name: str) -> str:
    name = re.sub(r"^(?:the|my) | list$", "", name.lower().replace("-", " ").strip()).strip()
    return "to-do" if name in ("", "to do", "todo", "task", "tasks", "list") else name


def closest(wanted: str, names: list[str]) -> str | None:
    wanted, lower = wanted.lower().strip(), {n.lower(): n for n in names}
    if not wanted:
        return None
    if wanted in lower:
        return lower[wanted]
    inside = [n for n in lower if re.search(rf"\b{re.escape(wanted)}\b", n)]
    close = inside if len(inside) == 1 else [] if inside else difflib.get_close_matches(wanted, lower, 1, 0.75)
    return lower[close[0]] if close else None


REPEATS = ("daily", "weekdays", "weekly", "yearly")


def following(when: datetime, repeat: str) -> datetime:
    """The next time something repeating happens."""
    if repeat == "yearly":
        try:
            return when.replace(year=when.year + 1)
        except ValueError:      # 29 February
            return when.replace(year=when.year + 1, day=28)
    when += timedelta(days=7 if repeat == "weekly" else 1)
    while repeat == "weekdays" and when.weekday() > 4:
        when += timedelta(days=1)
    return when


class Planner:
    def __init__(self, announce):
        self.announce, self.lock = announce, threading.RLock()
        self.events: list[dict] = []        # title, when (ISO), before (minutes), told, repeat
        self.lists: dict[str, list[str]] = {}
        self.routines: dict[str, list[str]] = {}        # name: what to do, in plain words
        try:
            data = json.loads(FILE.read_text(encoding="utf-8"))
            self.events, self.lists = data["events"], data["lists"]
            self.routines = data.get("routines", {})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError):     # keep the damaged file rather than writing over it
            traceback.print_exc()
            if FILE.exists():
                os.replace(FILE, FILE.with_suffix(".damaged.json"))
        threading.Thread(target=self._watch, daemon=True).start()

    def save(self):
        old = (datetime.now() - timedelta(days=30)).isoformat()
        self.events = sorted((e for e in self.events if e["when"] > old), key=lambda e: e["when"])
        new = FILE.with_suffix(".new")
        new.write_text(json.dumps({"events": self.events, "lists": self.lists, "routines": self.routines}, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(new, FILE)

    # ---- calendar ----
    def between(self, start: datetime, end: datetime) -> list[tuple[datetime, str]]:
        found = []
        with self.lock:
            for event in self.events:
                when = datetime.fromisoformat(event["when"])
                for _ in range(400):
                    if when >= end:
                        break
                    if when >= start:
                        found.append((when, event["title"]))
                    if not event.get("repeat"):
                        break
                    when = following(when, event["repeat"])
        return sorted(found)

    def describe(self, date: datetime) -> str:
        """One day's plans, ready to be spoken."""
        start = date.replace(hour=0, minute=0, second=0, microsecond=0)
        plans = self.between(max(start, datetime.now()), start + timedelta(days=1))
        name = day(date)
        if not plans:
            return f"Nothing {'else ' if name == 'today' else ''}in your calendar {name}, sir."
        return f"{name.capitalize()} you have {join([f'{title} at {clock(when)}' for when, title in plans])}."

    def due(self, now: datetime) -> list[str]:
        """Reminders to speak now. Each is given once."""
        say, changed = [], False
        with self.lock:
            for event in self.events:
                when = datetime.fromisoformat(event["when"])
                if event.get("repeat") and now >= when:
                    told = event["told"]
                    while (later := following(when, event["repeat"])) <= now:       # he was off for a while
                        when, told = later, False
                    if told:
                        when, told = later, False
                    changed = changed or when.isoformat(timespec="minutes") != event["when"]
                    event.update(when=when.isoformat(timespec="minutes"), told=told)
                if event["told"] or now < when - timedelta(minutes=event["before"]):
                    continue
                event["told"] = True
                minutes = round((when - now).total_seconds() / 60)
                if minutes >= 1:
                    away = f"{minutes} minute{'' if minutes == 1 else 's'}" if minutes < 90 else f"about {round(minutes / 60)} hours"
                    say.append(f"Sir, a reminder: {event['title']} is in {away}, at {clock(when)}.")
                elif minutes > -5:
                    say.append(f"Sir, it's time for {event['title']}.")
                elif minutes > -24 * 60:
                    say.append(f"Sir, while I was away you had {event['title']} at {clock(when)} {day(when, now)}.")
                changed = True
            if changed:
                self.save()
        return say

    def _watch(self):
        time.sleep(5)
        while True:
            try:
                for text in self.due(datetime.now()):
                    self.announce(text)
            except Exception:
                traceback.print_exc()
            time.sleep(5)


def greeting() -> str:
    part = phrases.period()
    return f"Good {'evening' if part == 'night' else part}, sir."


def briefing() -> str:
    """The day at a glance."""
    now = datetime.now()
    parts = [greeting(), f"It's {clock(now)} on {now:%A}."]
    try:
        if sky := lookup.home_weather():
            parts.append(f"In {sky['place']} it's {sky['temperature']} degrees and {sky['sky']}, with a high of {sky['high']}.")
    except (OSError, ValueError, KeyError):
        pass        # the rest is still worth hearing
    parts.append(hub.planner.describe(now))
    if jobs := hub.planner.lists.get("to-do"):
        more = f", and {len(jobs) - 3} more" if len(jobs) > 3 else ""
        parts.append(f"On your to-do list: {', '.join(jobs[:3]) + more if more else join(jobs)}.")
    return " ".join(parts)


def build_planner_tools(announce):
    planner = hub.planner = Planner(announce)

    @tool
    def add_to_calendar(title: str, when: str, remind_minutes_before: int = 15, repeat: str = "") -> str:
        """Save an appointment, plan or reminder that has a date or clock time. It is kept after a restart and spoken
        aloud when due. Work out the date from the context tag. Ask for the time if the user gave none.

        Args:
            title: Short and natural when read after "you have", e.g. "a dentist appointment".
            when: Local date and time as YYYY-MM-DDTHH:MM, e.g. "2027-01-05T08:30".
            remind_minutes_before: How early to remind. Use 0 for "remind me at five to...".
            repeat: Leave empty for once, or one of daily, weekdays, weekly, yearly. For several days a week, add one weekly entry per day.
        """
        try:
            start = datetime.fromisoformat(when)
        except ValueError:
            return "FAILED: when must look like 2027-01-05T08:30."
        if start.tzinfo:
            start = start.astimezone().replace(tzinfo=None)
        now = datetime.now()
        if repeat and repeat not in REPEATS:
            return f"FAILED: repeat must be one of {', '.join(REPEATS)}."
        if start < now:
            return f"FAILED: {when} is in the past. It is now {now:%Y-%m-%dT%H:%M}."
        if repeat == "weekdays" and start.weekday() > 4:
            start = following(start, repeat)
        before = max(0, remind_minutes_before)
        if now > start - timedelta(minutes=before):     # too late for an early reminder
            before = 0
        clash = [title_ for when_, title_ in planner.between(start - timedelta(minutes=29), start + timedelta(minutes=30))]
        with planner.lock:
            planner.events.append({"title": title, "when": start.isoformat(timespec="minutes"), "before": remind_minutes_before if repeat else before, "told": False,
                                   "repeat": repeat})
            planner.save()
        return f"Saved: {title}, {day(start)} at {clock(start)}{repeat and f", {repeat}"}." + (f" Close to: {join(clash)}." if clash else "")

    @tool
    def check_calendar(days: int = 7) -> str:
        """Read what is coming up in the user's calendar. It is your own calendar on this PC. You can't see Google Calendar,
        Outlook or any other: if they ask about one of those, say so first.

        Args:
            days: How many days ahead to look, counting today as 1.
        """
        now = datetime.now()
        end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=max(1, min(days, 3650)))
        return "\n".join(f"{when:%A %d %B %Y}, {clock(when)}: {title}" for when, title in planner.between(now, end)) or "Nothing planned."

    @tool
    def remove_from_calendar(title: str) -> str:
        """Cancel something coming up in the calendar. To move something, cancel it and add it again.

        Args:
            title: What to cancel, as it is named in the calendar.
        """
        now = datetime.now().isoformat()
        with planner.lock:
            coming = [e for e in planner.events if e["when"] > now]
            match = closest(re.sub(r"^(?:a|an|the|my) ", "", title.lower()), [e["title"] for e in coming])
            if not match:
                return f"FAILED: nothing matches {title!r}. Coming up: {', '.join(e['title'] for e in coming) or 'nothing'}."
            gone = next(e for e in coming if e["title"] == match)
            planner.events.remove(gone)
            planner.save()
        return f"Cancelled {match} on {gone['when']}."

    @tool
    def add_to_list(items: str, name: str = "to-do") -> str:
        """Add to one of the user's lists, starting the list if it is new.

        Args:
            items: What to add, separated by semicolons.
            name: Which list, e.g. "shopping". Leave out for the to-do list.
        """
        name, new = list_name(name), [i.strip()[:1].upper() + i.strip()[1:] for i in items.split(";") if i.strip()]
        if not new:
            return "FAILED: there was nothing to add."
        with planner.lock:
            have = planner.lists.setdefault(name, [])
            for item in new:
                if item.lower() not in (h.lower() for h in have):
                    have.append(item)
            planner.save()
        return f"The {name} list now has {len(have)}: {'; '.join(have)}."

    @tool
    def read_list(name: str = "to-do") -> str:
        """Read one of the user's lists.

        Args:
            name: Which list. Leave out for the to-do list.
        """
        match = closest(list_name(name), list(planner.lists))
        if not match:
            return f"FAILED: no {list_name(name)} list. Lists: {', '.join(planner.lists) or 'none'}."
        return f"{match}: {'; '.join(planner.lists[match])}."

    @tool
    def tick_off(item: str, name: str = "to-do") -> str:
        """Remove something from a list because it is done or not wanted.

        Args:
            item: What to remove, or "everything" to empty the list.
            name: Which list. Leave out for the to-do list.
        """
        with planner.lock:
            match = closest(list_name(name), list(planner.lists))
            if not match:
                return f"FAILED: no {list_name(name)} list. Lists: {', '.join(planner.lists) or 'none'}."
            if item.lower().strip() == "everything":
                del planner.lists[match]
                planner.save()
                return f"The {match} list is empty."
            done = closest(item, planner.lists[match])
            if not done:
                return f"FAILED: {item!r} isn't on it. The {match} list has: {'; '.join(planner.lists[match])}."
            planner.lists[match].remove(done)
            left = len(planner.lists[match])
            if not left:
                del planner.lists[match]
            planner.save()
        return f"Ticked off {done}. {left} left."

    @tool
    def save_routine(name: str, steps: str) -> str:
        """Save several actions under one name, so the user can say the name to do them all, e.g. "movie time". If it is
        mostly opening apps, or should start a chat, use save_phrase.

        Args:
            name: What the user will say, without "routine".
            steps: What to do, in order, separated by semicolons, e.g. "open Netflix; set the volume to 60; dim the screen to 30".
        """
        name, parts = name.lower().strip(" ."), [s.strip() for s in steps.split(";") if s.strip()]
        if not name or not parts:
            return "FAILED: a routine needs a name and at least one step."
        with planner.lock:
            planner.routines[name] = parts[:12]
            planner.save()
        return f"Saved. Saying {name!r} will: {'; '.join(parts[:12])}."

    @tool
    def remove_routine(name: str) -> str:
        """Delete a routine.

        Args:
            name: The routine's name.
        """
        with planner.lock:
            match = closest(name, list(planner.routines))
            if not match:
                return f"FAILED: no routine called {name!r}. Routines: {', '.join(planner.routines) or 'none'}."
            del planner.routines[match]
            planner.save()
        return f"Removed {match}."

    @tool
    def daily_briefing() -> str:
        """The day at a glance: time, weather at home, calendar and to-do list. Read it out much as it is."""
        return briefing()

    @tool
    def command_centre(show: bool) -> str:
        """Open or close the command centre, a full screen display of the clock, PC, weather, calendar and lists.

        Args:
            show: true to open, false to close.
        """
        if not hub.show_dashboard:
            return "FAILED: there is no window in text mode."
        hub.show_dashboard(show)
        return "Opened." if show else "Closed."

    return [add_to_calendar, check_calendar, remove_from_calendar, add_to_list, read_list, tick_off, save_routine, remove_routine, daily_briefing, command_centre]
