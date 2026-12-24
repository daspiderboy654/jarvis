"""Checks the user's own phrases, such as "wakey wakey": teaching, recognising, times of day, and the chat. Nothing is really opened."""
import json, os, sys, tempfile, threading
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
from jarvis import choose_tools, hub, names, phrases, planner
folder = Path(tempfile.mkdtemp())
phrases.FILE, names.FILE, planner.FILE = (folder / n for n in ("phrases.json", "keywords.txt", "planner.json"))     # never the user's own
from jarvis.app import Jarvis, Turn
from jarvis.instant import Instant
from jarvis.tools import Apps, build_tools

apps = Apps(); apps.ready.wait(30)
apps.by_name = {n: n for n in ("Spotify", "Discord", "Google Chrome", "Roblox Player", "Roblox Studio", "Brave", "Steam", "Visual Studio Code", "Command and Conquer",
                               "Claude", "Blender 5.3", "Epic Games Launcher")}
t = {x.name: x for x in build_tools(apps, print, None, None, None, None)}
opened = []
class Pretend:
    def call(self, arguments): opened.append(arguments["name"]); return "FAILED: no such app" if arguments["name"] == "gone" else "Opened."
t["open_app"] = Pretend()
instant = Instant(t, apps)
def saved(say, when=phrases.ANY): return next((e for e in phrases.load() if (e["say"], e["when"]) == (say, when)), None)

# There from the start, waiting to be told what it opens
assert phrases.names() == ["wakey wakey"] and saved("wakey wakey")["open"] == []

# Teaching any words out loud, without the AI
for said, say, opens in (
    ("Make the words movie time open the apps Netflix and Spotify.", "movie time", ["netflix", "Spotify"]),
    ("make the words wakey wakey open the apps Discord, Spotify and Brave", "wakey wakey", ["Discord", "Spotify", "Brave"]),
    ("Make the words wakey wakey, Jarvis open the apps Claude and Brave.", "wakey wakey", ["Claude", "Brave"]),
    ("Make the word gaming open the app Steam.", "gaming", ["Steam"]),
    ('Make the phrase "let\'s cook" open Roblox Studio, Visual Studio Code, and Discord please.', "let's cook", ["Roblox Studio", "Visual Studio Code", "Discord"]),
    ("Can you make the words lock in open the apps Discord Spotify Brave?", "lock in", ["Discord", "Spotify", "Brave"]),
    ("Set the words boom boom to open YouTube and Chrome", "boom boom", ["youtube", "Google Chrome"]),
    ("When I say daddy's home, open Spotify, Discord and Steam.", "daddy's home", ["Spotify", "Discord", "Steam"]),
    ("Whenever I say the words study mode, you should open Google Docs.", "study mode", ["google docs"]),
    ("Open Steam and Discord when I say game night.", "game night", ["Steam", "Discord"]),
    ("Jarvis, make the words open sesame open the apps Command and Conquer and Steam", "open sesame", ["Command and Conquer", "Steam"]),
    ("Add a phrase called homework that opens classroom.google.com/u/1 and Google Docs", "homework", ["https://classroom.google.com/u/1", "google docs"]),
    ("make the words blender time open the apps blender", "blender time", ["Blender 5.3"]),
    ("When I say rise up, it means open Roblox Studio.", "rise up", ["Roblox Studio"]), ("If I say code red that means you should launch Steam", "code red", ["Steam"]),
    ("Make it that when I say lights on, open up Roblox Studio, Blender, and Brave.", "lights on", ["Roblox Studio", "Blender 5.3", "Brave"]),
    ("Make it so whenever I say chill time you have to open Spotify", "chill time", ["Spotify"]), ("From now on, when I say lab day, I want you to open Claude", "lab day", ["Claude"]),
    ("make the phrase big day so that it opens Brave", "big day", ["Brave"]), ("When I say bye now it opens Brave", "bye now", ["Brave"]),
    ("Make the words let's do it open Spotify", "let's do it", ["Spotify"]), ("When I say thank you kindly, please open Brave", "thank you kindly", ["Brave"]),
    ("make the words here we go open Steam", "here we go", ["Steam"])):
    reply = instant.answer(said); entry = saved(say)
    assert reply and "Understood" in reply and entry and entry["open"] == opens, (said, reply, entry)
    assert instant.might_answer(said) and not opened, said
print(instant.answer("Make the words movie time also open Discord")); assert saved("movie time")["open"] == ["netflix", "Spotify", "Discord"]
print(instant.answer("What are my phrases?")); assert "Movie time opens Netflix, Spotify and Discord" in instant.answer("What are my phrases?")
assert "Forgotten" in instant.answer("Forget the words boom boom.") and not saved("boom boom")
print("PASS any words can be taught by voice")

# A greeting gets a chat, the rest just gets done
assert saved("wakey wakey")["chat"] and saved("daddy's home")["chat"] and not saved("gaming")["chat"] and not saved("homework")["chat"]
t["save_phrase"].call({"phrase": "gaming", "chat": "yes"}); assert saved("gaming")["chat"] and saved("gaming")["open"] == ["Steam"]
t["save_phrase"].call({"phrase": "gaming", "chat": "no"}); assert not saved("gaming")["chat"]

# Left to the AI, and nothing saved: unknown apps, more to it than apps, or not teaching at all
before = phrases.load()
for said in ("Make the words party open the apps zorblax and Spotify", "Make the words sunrise open Spotify in the morning and set the volume to thirty",
             "What do the words carpe diem mean?", "When I say something, do you listen?", "If I say it nicely will you start being kinder?"):
    assert phrases.load() == before and (instant.answer(said) is None), said
assert "FAILED" in t["save_phrase"].call({"phrase": "party", "open": "zorblax"}) and "FAILED" in t["save_phrase"].call({"phrase": "Jarvis"})
assert "FAILED" in t["save_phrase"].call({"phrase": "yes", "open": "Spotify"}) and "FAILED" in t["save_phrase"].call({"phrase": "x y", "at": "8am"})
assert phrases.load() == before
for said in ("Make the words movie time", "When I say wakey wakey", "Make it so when I say rise up", "Make the phrase wakey wakey Jarvis"):
    assert phrases.half_taught(said), said
assert not phrases.half_taught("Make the words movie time open Spotify") and not phrases.half_taught("Make me a sandwich")
import time
for said in ("when i say " + "you should make it that you want to go and do it " * 40, "make the words " + "it means you have to " * 60 + "party", "open " + "steam and " * 80,
             "make the words " + "open and then you should " * 60, "please " * 200, "when i say x open " + "you should " * 100):
    started = time.perf_counter(); phrases.lesson(said); phrases.half_taught(said); phrases.called(said); taken = time.perf_counter() - started
    assert taken < 0.3, (said[:40], taken)          # it must never get stuck on a long sentence
print("PASS anything unclear is left to the AI")

# Recognising them: with his name, before or after, and a little misheard
for said, expect in (("Wakey wakey, Jarvis.", ("wakey wakey", "")), ("Wiki wiki Jarvis", ("wakey wakey", "")), ("Hey Jarvis, wakey wakey!", ("wakey wakey", "")),
                     ("Jarvis, wakey-wakey", ("wakey wakey", "")), ("so I told him. Daddy's home, Jarvis", ("daddy's home", "")), ("Daddys home Jarvis", ("daddy's home", "")),
                     ("Movietime, Jarvis", ("movie time", "")), ("Hey Jarvis, open homework.", ("homework", "")), ("Hey Jarvis, open sesame", ("open sesame", "")),
                     ("Wakey wakey Jarvis, and turn the volume up", ("wakey wakey", "and turn the volume up")),
                     ("Hey Jarvis, make the words wakey wakey Jarvis open the apps Discord", (None, "")), ("Hey Jarvis, what does wakey wakey Jarvis do?", (None, "")),
                     ("Hey Jarvis, open Spotify", (None, "")), ("Wakey wakey", (None, "")), ("I love movies, Jarvis", (None, "")), ("Hey Jarvis, add homework to my list", (None, ""))):
    assert phrases.called(said) == expect, (said, phrases.called(said))
assert Jarvis._request_in("Hey Jarvis, make the words wakey wakey, Jarvis open Discord", True) == "make the words wakey wakey, Jarvis open Discord"
assert Jarvis._request_in("Wiki wiki, Jarvis.", True) == "wakey wakey" and Jarvis._request_in("movie time", False) == "movie time"
print("PASS phrases are recognised, and talk about them isn't")

# The time of day
at = lambda hour, minute=0, day=23: datetime(2026, 12, day, hour, minute)           # the 23rd is a Wednesday
assert [phrases.period(at(h)) for h in (0, 3, 4, 11, 12, 17, 18, 22, 23)] == ["night"] * 2 + ["morning"] * 2 + ["afternoon"] * 2 + ["evening"] * 2 + ["night"]
assert all(phrases.hello(at(hour)) in phrases.HELLOS[period] for hour, period in ((8, "morning"), (14, "afternoon"), (20, "evening"), (2, "night")) for _ in range(20))
assert "Saved" in t["save_phrase"].call({"phrase": "wakey wakey", "open": "Steam", "when": "evening"})
assert phrases.pick("wakey wakey", at(20))["open"] == ["Steam"] and phrases.pick("wakey wakey", at(9))["open"] == ["Claude", "Brave"]
print(t["save_phrase"].call({"phrase": "wakey wakey", "at": "08:00", "days": "weekdays"})); assert saved("wakey wakey")["open"] == ["Claude", "Brave"]
assert not phrases.due(at(7, 59)) and not phrases.due(at(8, 11)) and not phrases.due(at(8, 1, day=26))      # early, too late, a Saturday
assert [e["say"] for e in phrases.due(at(8, 1))] == ["wakey wakey"] and not phrases.due(at(8, 2)) and phrases.due(at(8, 1, day=24))      # once a day
t["save_phrase"].call({"phrase": "movie time", "at": "20:00", "days": "weekends"}); assert not phrases.due(at(20)) and phrases.due(at(20, day=26))
print("PASS different times of day, and running by itself")

# Carrying them out, with a pretend AI
class Brain:
    tools = t; asked = []; mentioned = []; down = False
    def reply(self, text, on_text, cancel, about="", go=None, names=None):
        if self.down: raise ConnectionError("offline")
        self.asked.append((text, about, names)); on_text("Lovely day for it, sir. How are you?")
    def mention(self, *a): self.mentioned.append(a)
jarvis = Jarvis.__new__(Jarvis); jarvis.brain = Brain(); jarvis._today = lambda: "Nothing planned."
def do(entry):
    opened.clear(); Brain.asked.clear(); said = []
    chatting = jarvis.carry_out(entry, said.append, threading.Event()); return "".join(said), chatting
words, chatting = do(saved("wakey wakey")); print(words.replace("\n", " "))
assert chatting and opened == ["Claude", "Brave"] and words.split("\n")[0] in sum(phrases.HELLOS.values(), ()) and "Claude, Brave" in Brain.asked[0][1] and Brain.asked[0][2] == set()
words, chatting = do(saved("gaming")); assert not chatting and opened == ["Steam"] and not Brain.asked and words.startswith("Right away"), words
words, chatting = do({**saved("wakey wakey"), "open": []}); assert chatting and "save_phrase" in Brain.asked[0][2] and "haven't chosen" in Brain.asked[0][1]
words, chatting = do({**saved("gaming"), "open": ["Steam", "gone"]}); assert "couldn't find gone" in words and opened == ["Steam", "gone"]
Brain.down = True; words, chatting = do(saved("wakey wakey")); print(words.replace("\n", " ")); assert chatting and "How are you today?" in words and opened == ["Claude", "Brave"]
words, chatting = do({**saved("wakey wakey"), "open": []}); assert "make the words wakey wakey open" in words
jarvis.chat_left = 2; one, two, none = (jarvis._about_chat() for _ in range(3)); assert "one more thing" in one and "no question" in two and none == ""
print("PASS he opens the apps, says hello and has a short chat, even offline")

# The file: edited by hand, damaged, and old names
phrases.FILE.write_text(json.dumps([{"say": "Hi There", "open": ["Steam"]}, {"say": ""}, "junk", {"say": "ok then", "when": "never", "at": "99:99", "open": "x"}]), encoding="utf-8")
assert [(e["say"], e["when"], e["at"], e["open"]) for e in phrases.load()] == [("hi there", phrases.ANY, "", ["Steam"]), ("ok then", phrases.ANY, "", [])]
phrases.FILE.write_text("[{", encoding="utf-8"); assert len(phrases.load()) == 2
names.FILE.write_text("discord = https://discord.com/channels/@me\n", encoding="utf-8")
assert names.several("discord and spotify", apps) == ["discord", "Spotify"]      # the user's own keyword still decides where "discord" goes
for said in ("make the words party time do something", "teach yourself a new phrase", "when I say hello open Discord"):
    assert "save_phrase" in choose_tools.wanted(said), said
print("ALL PASSED"); sys.stdout.flush(); os._exit(0)
