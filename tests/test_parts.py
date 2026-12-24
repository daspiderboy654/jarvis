"""Quick checks of the text handling and PC tools. Opens and closes Character Map."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
from jarvis.speech import clean_for_speech, split_sentences
from jarvis.tools import Apps, _volume, _windows_of, build_tools
import tempfile
from jarvis import hub, names, planner, startup
planner.FILE, startup.FILE, names.FILE = (Path(tempfile.mkdtemp(), n) for n in ("planner.json", "menu.json", "keywords.txt"))     # never the user's own
from jarvis import phrases; phrases.FILE = planner.FILE.with_name("phrases.json")

assert split_sentences("Hello there. How are") == (["Hello there."], " How are")
assert split_sentences("Dr. Smith is in. Yes")[0] == ["Dr. Smith is in."]
assert split_sentences("It costs 3.5 pounds")[0] == []
assert split_sentences("Well, as it happens there are a few of those around here, and more of them", first=True)[0] == ["Well, as it happens there are a few of those around here,"]
assert clean_for_speech("**Bold** [site](https://x.y) https://a.b/c") == "Bold site the link"

said = []
apps = Apps()
t = {x.name: x for x in build_tools(apps, said.append, lambda q: "deep", lambda q: "screen", lambda what, picture: "{}", lambda q: "web")}
for name in ("spotify", "file explorer", "chrome", "discord", "note pad", "calculator", "settings", "visual studio code", "zorblax studio"):
    print(f"{name:20} -> {apps.find(name)}")
before = round(_volume().GetMasterVolumeLevelScalar() * 100)
print(t["set_volume"].call({})); assert str(before) in t["set_volume"].call({"level": before})
assert "FAILED" in t["set_volume"].call({"level": "loud"}) and "FAILED" in t["open_app"].call({})
assert t["set_volume"].spec["parameters"]["properties"]["level"] == {"type": "integer", "description": "Exact volume from 0 to 100."}
assert t["open_app"].spec["parameters"]["required"] == ["name"]
for name, arguments in (("get_weather", {"place": "London"}), ("get_news", {"topic": "football"}), ("get_news", {}), ("look_up", {"subject": "current prime minister of Japan"})):
    out = t[name].call(arguments); print(f"{name}: {out[:260]!r}"); assert not out.startswith("FAILED")
assert "FAILED" in t["open_website"].call({"url": "file:///C:/Windows"})
assert "FAILED" in t["close_app"].call({"name": "zorblax"})
print(t["pc_status"].call({}))
t["set_timer"].call({"seconds": 1, "label": "tea timer"}); t["set_timer"].call({"seconds": 60, "label": "call Mum"})
print(t["check_timers"].call({})); t["check_timers"].call({"cancel": "call Mum"}); time.sleep(1.3)
assert said == ["Sir, your tea timer is up."], said
if not _windows_of("Character Map"):
    print(t["open_app"].call({"name": "character map"})); time.sleep(3)
    print(t["close_app"].call({"name": "character map"})); time.sleep(1)
    assert not _windows_of("Character Map")

# Simple commands, with pretend tools so nothing really happens
from jarvis import desktop
from jarvis.instant import Instant
from jarvis.web import browser_path, youtube_url
done = []
apps.by_name = {n: n for n in ("Spotify", "Discord", "Google Chrome", "Roblox", "Roblox Player", "Roblox Studio", "Brave", "CapCut", "TikTok", "Node.js",
                               "OBS Studio", "File Explorer", "Blender 5.3", "Grand Theft Auto V Enhanced", "VLC media player - reset cache files")}
class Pretend:
    def __init__(self, name): self.name = name
    def call(self, arguments): done.append((self.name, arguments)); return "ok"
from jarvis import instant as instant_module
instant_module.browser_path = lambda name: "brave.exe"
instant = Instant({name: Pretend(name) for name in t}, apps)
for said_, expect in {
    "Open Spotify.": [("open_app", {"name": "Spotify"})],
    "Can you open Discord and Spotify please?": [("open_app", {"name": "Discord"}), ("open_app", {"name": "Spotify"})],
    "Open WhatsApp Web on Brave.": [("open_website", {"url": "https://web.whatsapp.com", "browser": "brave"})],
    "Open WhatsApp Web on braid.": [("open_website", {"url": "https://web.whatsapp.com", "browser": "braid"})],
    "Open YouTube": [("open_website", {"url": "https://www.youtube.com"})], "Open YT": [("open_website", {"url": "https://www.youtube.com"})],
    "Open Roblox.": [("open_app", {"name": "Roblox Player"})], "open studio": [("open_app", {"name": "Roblox Studio"})],
    "Open G.T.A.": [("open_app", {"name": "Grand Theft Auto V Enhanced"})], "Open WhatsApp": [("open_website", {"url": "https://web.whatsapp.com"})],
    "Open insta and Chrome": [("open_website", {"url": "https://www.instagram.com"}), ("open_app", {"name": "Google Chrome"})],
    "Open TikTok on Brave": [("open_website", {"url": "https://www.tiktok.com", "browser": "brave"})],
    "Open Google": [("open_website", {"url": "https://www.google.com"})], "open files": [("open_app", {"name": "File Explorer"})],
    "When I say homework, open Google Docs.": [("save_phrase", {"phrase": "homework", "open": "google docs", "add": False})],
    "Turn the volume down to twenty.": [("set_volume", {"level": 20})], "Set the volume to 45%": [("set_volume", {"level": 45})],
    "Turn it up a bit": [("set_volume", {"change": 12})], "Turn down the music": [("set_volume", {"change": -12})], "Mute.": [("set_volume", {"mute": True})],
    "Set a timer for five minutes": [("set_timer", {"seconds": 300, "label": "5 minute timer"})],
    "Pause the music.": [("control_media", {"action": "play_pause"})], "Skip this song": [("control_media", {"action": "next"})],
    "Play Blinding Lights on YouTube.": [("play_on_youtube", {"query": "blinding lights"})],
    "Open the command center.": [("command_centre", {"show": True})], "Close the dashboard": [("command_centre", {"show": False})],
    "Hide the command centre please": [("command_centre", {"show": False})],
    "Add finish maths to my to-do list.": [("add_to_list", {"items": "finish maths", "name": "to-do"})],
    "Put milk on the shopping list": [("add_to_list", {"items": "milk", "name": "shopping"})],
    "Close Google Chrome": [("close_app", {"name": "google chrome"})], "Lock my PC": [("lock_pc", {})]}.items():
    done.clear(); reply = instant.answer(said_); assert reply and done == expect, (said_, reply, done)
print(instant.answer("What's the date today?"), "|", instant.answer("what time is it"))
for unclear in ("Open the thing I was using yesterday", "What's the weather like?", "Tell me about volume", "Open zorblax", "Remind me in ten minutes to call Ahmed",
                "Play something relaxing", "Turn the volume to a sensible level", "Don't open Spotify", "Close the deal",
                "Add milk and eggs to my shopping list", "What's on my calendar next month", "Add it to my list"):
    done.clear(); reply = instant.answer(unclear)
    assert reply is None or unclear == "Close the deal", (unclear, reply, done)
assert browser_path("edge").endswith("msedge.exe") and browser_path("spoon") is None
print(youtube_url("Blinding Lights The Weeknd")); assert "watch?v=" in youtube_url("Blinding Lights The Weeknd")

# Keywords, in a throwaway file
import tempfile
from jarvis import names
names.FILE = Path(tempfile.mkdtemp(), "keywords.txt")
assert names.resolve("blender", apps)[2] == "Blender 5.3"
for keyword, opens, expect in (("homework", "https://classroom.google.com", "https://classroom.google.com"), ("edit", "cap cut", "CapCut"),
                               ("Roblox", "roblox studio", "Roblox Studio"), ("school", "bbc.co.uk", "https://bbc.co.uk")):
    assert "Saved" in t["add_keyword"].call({"keyword": keyword, "opens": opens}); assert names.resolve(keyword, apps)[2] == expect, names.resolve(keyword, apps)
assert "FAILED" in t["add_keyword"].call({"keyword": "x", "opens": "zorblax"}) and len(names.mine()) == 4
t["add_keyword"].call({"keyword": "edit", "opens": "spotify"}); assert names.resolve("edit", apps)[2] == "Spotify" and len(names.mine()) == 4
assert "Removed" in t["remove_keyword"].call({"keyword": "roblox"}) and names.resolve("roblox", apps)[2] == "Roblox Player"
assert "FAILED" in t["remove_keyword"].call({"keyword": "nope"}) and names.resolve("Node.js", apps)[1] == "app"

# Memory, in a throwaway file
desktop.MEMORY = Path(tempfile.mkdtemp(), "memory.json")
t["remember"].call({"fact": "The user lives in Leeds."}); assert desktop.memories() == ["The user lives in Leeds."]
assert "FAILED" in t["forget"].call({"about": "Paris"}); t["forget"].call({"about": "leeds"}); assert desktop.memories() == []
assert "FAILED" in t["press_shortcut"].call({"name": "format_disk"}) and "FAILED" in t["open_file"].call({"name": "zz qq no such file"})
import ctypes; assert ctypes.sizeof(desktop._Input) == 40      # Windows ignores key presses if this is wrong
assert len(desktop.screen_jpeg()) > 20000

# Calendar and lists
from datetime import datetime, timedelta
from jarvis.planner import Planner, clock, greeting
soon, tomorrow = datetime.now().replace(second=0, microsecond=0) + timedelta(minutes=40), (datetime.now() + timedelta(days=1)).replace(hour=8, minute=30, second=0)
iso = lambda when: when.isoformat(timespec="minutes")
assert "Saved" in t["add_to_calendar"].call({"title": "football practice", "when": iso(soon)})
assert "tomorrow at 8:30 AM" in t["add_to_calendar"].call({"title": "a dentist appointment", "when": iso(tomorrow)})
assert "Close to: a dentist" in t["add_to_calendar"].call({"title": "breakfast with Sam", "when": iso(tomorrow)})
assert "FAILED" in t["add_to_calendar"].call({"title": "x", "when": "2020-01-01T10:00"}) and "FAILED" in t["add_to_calendar"].call({"title": "x", "when": "Friday"})
print(t["check_calendar"].call({}), "|", instant.answer("What's on my calendar tomorrow?"))
assert "dentist appointment at 8:30 AM and breakfast" in instant.answer("What's on my calendar tomorrow?")
p = hub.planner
assert p.due(soon - timedelta(minutes=16)) == [] and "is in 15 minutes" in p.due(soon - timedelta(minutes=15))[0] and p.due(soon) == []
assert "Cancelled" in t["remove_from_calendar"].call({"title": "the dentist"}) and "FAILED" in t["remove_from_calendar"].call({"title": "the dentist"})
missed = Planner(said.append); assert len(missed.events) == 2       # read back from the file, as after a restart
assert "while I was away you had breakfast with Sam" in missed.due(tomorrow + timedelta(hours=3))[0]
t["add_to_list"].call({"items": "finish maths; call Mum; Call mum"}); t["add_to_list"].call({"items": "milk", "name": "Shopping list"})
assert p.lists == {"to-do": ["Finish maths", "Call Mum"], "shopping": ["Milk"]}, p.lists
real = Instant(t, apps)
assert real.answer("What's on my to do list?") == "You have Finish maths and Call Mum." and "nothing" in real.answer("read my grocery list")
assert "Ticked off Finish maths" in t["tick_off"].call({"item": "maths"}) and "FAILED" in t["tick_off"].call({"item": "zebra"})
t["tick_off"].call({"item": "everything", "name": "shopping"}); assert list(p.lists) == ["to-do"]
assert "FAILED" in t["get_weather"].call({}) and "Home is" in t["set_home_town"].call({"town": "Leeds"}) and "Leeds" in t["get_weather"].call({})
assert "FAILED" in t["command_centre"].call({"show": True})
hub.show_dashboard = done.append; done.clear(); real.answer("open the command centre"); assert done == [True]
print(real.answer("Good morning, Jarvis")); assert greeting() in real.answer("brief me") and "Call Mum" in real.answer("brief me")
assert clock(datetime(2027, 1, 1, 12, 0)) == "12 PM" and clock(datetime(2027, 1, 1, 0, 5)) == "12:05 AM"
planner.FILE.write_text("{broken"); assert Planner(said.append).events == [] and planner.FILE.with_suffix(".damaged.json").exists()

# The command centre, drawn off screen and never shown
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from jarvis.dashboard import Dashboard
from jarvis.window import COLOURS, Orb
qt = QApplication([]); orb = Orb(); orb.timer.stop(); board = Dashboard(orb); board.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
board.resize(1920, 1080); board.show()
for state in COLOURS:
    orb.state = state; assert not board.grab().isNull()
start = time.perf_counter()
for _ in range(20): board.core.grab()
print(f"command centre: {(time.perf_counter() - start) * 50:.0f} ms a frame"); board.close(); assert not board.stats.on.is_set()
print("ALL PASSED", flush=True)
import os; os._exit(0)      # skip the windows library's tidying up
