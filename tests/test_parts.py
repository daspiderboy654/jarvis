"""Quick checks of the text handling and PC tools. Opens and closes Character Map."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
from jarvis.speech import clean_for_speech, split_sentences
from jarvis.tools import Apps, _volume, _windows_of, build_tools

assert split_sentences("Hello there. How are") == (["Hello there."], " How are")
assert split_sentences("Dr. Smith is in. Yes")[0] == ["Dr. Smith is in."]
assert split_sentences("It costs 3.5 pounds")[0] == []
assert split_sentences("Well, as it happens there are a few of those around here, and", first=True)[0] == ["Well, as it happens there are a few of those around here,"]
assert clean_for_speech("**Bold** [site](https://x.y) https://a.b/c") == "Bold site the link"

said = []
apps = Apps()
t = {x.name: x for x in build_tools(apps, said.append, lambda q: "deep", lambda q: "screen")}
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
    "When I say homework, open Google Docs.": [("add_keyword", {"keyword": "homework", "opens": "google docs"})],
    "Turn the volume down to twenty.": [("set_volume", {"level": 20})], "Set the volume to 45%": [("set_volume", {"level": 45})],
    "Turn it up a bit": [("set_volume", {"change": 12})], "Turn down the music": [("set_volume", {"change": -12})], "Mute.": [("set_volume", {"mute": True})],
    "Set a timer for five minutes": [("set_timer", {"seconds": 300, "label": "5 minute timer"})],
    "Pause the music.": [("control_media", {"action": "play_pause"})], "Skip this song": [("control_media", {"action": "next"})],
    "Play Blinding Lights on YouTube.": [("play_on_youtube", {"query": "blinding lights"})],
    "Close Google Chrome": [("close_app", {"name": "google chrome"})], "Lock my PC": [("lock_pc", {})]}.items():
    done.clear(); reply = instant.answer(said_); assert reply and done == expect, (said_, reply, done)
print(instant.answer("What's the date today?"), "|", instant.answer("what time is it"))
for unclear in ("Open the thing I was using yesterday", "What's the weather like?", "Tell me about volume", "Open zorblax", "Remind me in ten minutes to call Ahmed",
                "Play something relaxing", "Turn the volume to a sensible level", "Don't open Spotify", "Close the deal"):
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
print("ALL PASSED")
