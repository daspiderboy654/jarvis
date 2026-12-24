"""Finding links and messaging people. Nobody real is messaged: it opens practice copies of Discord and WhatsApp in a browser
window for about a minute. Leave the mouse and keyboard alone until it closes. "--no-window" leaves that part out."""
import ctypes, http.server, json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
from jarvis import choose_tools, desktop, hub, links, messages, startup
for chat in messages.CHATS.values(): chat.site, chat.program = "http://127.0.0.1:9/none", "-"       # never the real apps, even if they are open
folder = Path(tempfile.mkdtemp()); messages.FILE, startup.FILE = folder / "contacts.json", folder / "menu.json"
def says(text): time.sleep(0.02); hub.said, hub.said_at = text, time.time(); hub.recent.append((time.time(), text)); time.sleep(0.02)

# ---- names ----
A, SURE = messages.alike, messages.SURE
assert A("Faaiz", "unread, Faaiz (direct message)") == 100 and A("Sam", "Sam Carter") >= SURE
assert all(0 < A(a, b) < SURE for a, b in (("Faiz", "Faaiz"), ("Tom", "Tim"), ("Faaiz", "Fiosa"))) and A("Faaiz", "Messages") == 0
messages.save_person("Faiz", "discord", "Faaiz"); assert messages.known("faiz")["chat"] == "Faaiz" and messages.known("Faaiz", "discord")
assert not messages.known("Fiaz") and not messages.known("Faaiz", "whatsapp") and not messages.known("Fa")      # only names used before
messages.FILE.unlink()
says("send the link for Jarvis to Faiz on discord"); assert messages.asked_for("Faiz") and not messages.asked_for("Faaiz") and not messages.asked_for("Sam")      # sounding alike isn't enough
for text, asks in {"what does this page say about Faaiz": 0, "did Faaiz text me": 0, "don't send anything to Faaiz": 0, "hey Jarvis tell Faaiz I'm late": 1, "say hi to Faaiz": 1,
                   "could you let Faaiz know I'm on my way": 1, "jarvis can you send the GitHub link for Jarvis 2.1 I made to Faaiz on discord for me": 1, "send it to Faiz": 0, "write Faaiz's name down": 0}.items():
    hub.recent.clear(); says(text); assert messages.asked_for("Faaiz") == bool(asks), text
hub.recent.clear()
print("PASS names are matched carefully, and only your own words count as asking")

P = messages.polish
for said, written in {"hey just testing out something": "Hey just testing out something.", "Hey, just testing out something.": "Hey, just testing out something.", "im running late i dont think ill make it": "I'm running late I don't think ill make it.",
                      "are you coming tonight": "Are you coming tonight?", "hey what time is football": "Hey what time is football?", "when you are done call me": "When you are done call me.", "have a good day": "Have a good day.",
                      "what a goal!": "What a goal!", "see you at 5 🙂": "See you at 5 🙂", "https://github.com/someone/owl": "https://github.com/someone/owl", "here's the link: https://x.example/im/i": "Here's the link: https://x.example/im/i",
                      "look at https://x.example/a it is great": "Look at https://x.example/a it is great.", "iPhone or eBay": "iPhone or eBay.", "ok. see you there": "Ok. See you there.", "c'est la vie dont je parle": "C'est la vie dont je parle.",
                      "first line\nsecond line": "First line\nSecond line.", "wait ... what": "Wait... What.", "it costs 3.50": "It costs 3.50.", "email me at sam@x.example": "Email me at sam@x.example", "你好": "你好", "wir sind im haus": "Wir sind im haus.", "": ""}.items():
    assert P(said) == written, (said, P(said)); assert P(P(said)) == P(said), said
print("PASS messages are written properly, and links are left alone")

# ---- links ----
profile = folder / "Browser" / "Default"; profile.mkdir(parents=True); db = sqlite3.connect(profile / "History")
db.execute("CREATE TABLE urls (url TEXT, title TEXT, visit_count INT, last_visit_time INT, hidden INT DEFAULT 0)")
now = int((time.time() + 11644473600) * 1e6)
db.executemany("INSERT INTO urls VALUES (?,?,?,?,0)", [(u, t, n, now) for u, t, n in [
    ("https://github.com/someone/owl-tracker", "someone/owl-tracker: Finds owls", 9), ("https://github.com/someone/owl-tracker/settings", "Settings", 2),
    ("https://owls.example/article?utm_source=x&id=7", "Why owls are quiet", 1), ("https://bank.example/owls?token=abc", "Owls bank", 5),
    ("https://owls.example/login", "Owls sign in", 5), ("https://www.google.com/search?q=owls", "owls - Google Search", 9)]]); db.commit(); db.close()
links.HISTORIES = [str(folder / "Browser" / "*" / "History")]
found = links.visited(["owls"]); assert {f[2] for f in found} == {"https://github.com/someone/owl-tracker", "https://owls.example/article?id=7"}, found
assert links.my_github() == "someone"
links._get = lambda address, wait=6: ([{"name": "owl-tracker", "full_name": "someone/owl-tracker", "description": "Finds owls", "html_url": "https://github.com/someone/owl-tracker"}] if "/users/" in address
                                      else [{"tag_name": "v2.1.0", "name": "Owls 2.1", "html_url": "https://github.com/someone/owl-tracker/releases/tag/v2.1.0"}])
find = {t.name: t for t in links.build_link_tools(lambda what: [("Barn owl", "https://owls.example/barn")] if "barn" in what else [])}["find_link"].call
first = lambda what, **more: find({"what": what, **more}).split("\n")[1]
assert first("Owl Tracker 2.1 GitHub").endswith("/releases/tag/v2.1.0") and first("the owl tracker I made", where="my github").endswith("someone/owl-tracker")
assert first("why owls are quiet", where="visited").endswith("?id=7") and first("barn facts").endswith("/barn") and find({"what": "zebra"}).startswith("FAILED")
from jarvis import config; config.FIND_IN_HISTORY = False; assert not links.visited(["owls"]) and links.words_in("the link for Jarvis 2.1 I made") == ["jarvis", "2.1"]
print("PASS links are found, and private pages are never offered")

# Several ways to find a page are tried at once. The first good one wins, but only a search will do for anything recent.
from jarvis.brain import Brain
brain = Brain(print, "x"); links.looked_up = lambda pages: [(t or a.rsplit("/", 1)[-1].replace("-", " "), a) for t, a in pages if "gone" not in a]
brain._once = lambda models, *_: "https://owls.example/barn-owls, https://owls.example/gone"
brain.service.search = lambda what, pages: (time.sleep(0.6), [("Barn owls seen today", "https://news.example/barn-owls-seen")])[1]
began = time.time(); assert brain._find_pages("barn owls page") == [("barn owls", "https://owls.example/barn-owls")] and time.time() - began < 0.5
assert brain._find_pages("latest barn owls article")[0][1] == "https://news.example/barn-owls-seen"
brain.service.search = lambda what, pages: None; assert brain._find_pages("latest barn owls article")[0][1] == "https://owls.example/barn-owls"
assert links.look("http://192.168.1.1/restart") is None and links.look("http://localhost/x") is None and links.look("file:///c:/x") is None
print("PASS pages are found quickly, and nothing on the home network is touched")

for said, needs in {"send the GitHub link for Jarvis 2.1 I made to Faaiz on discord for me": "send_message find_link", "tell Sam I'm running late": "send_message", "pull up a link for that": "find_link open_website",
                    "text mum happy birthday on WhatsApp": "send_message", "find me the page I was on yesterday about owls": "find_link", "copy the link to this page": "find_link copy_text", "write an email to my teacher": "write_email",
                    "open my chat with Faaiz": "open_chat", "share that video with Fiosa": "send_message find_link"}.items():
    assert set(needs.split()) <= choose_tools.wanted(said), (said, set(needs.split()) - choose_tools.wanted(said))
print("PASS requests get the tools they need")

# ---- a chat app that is only pretend: no window, no keys ----
class Thing:
    def __init__(self, name, kind): self.CurrentName, self.kind, self.text = name, kind, ""
    def SetFocus(self): app.focus = self
class Pretend(messages.Page):
    """Like Discord: a list, a search opened by keys, and a chat with a message box."""
    def __init__(self, everybody, shown, titled=True):
        self.window, self.everybody, self.titled, self.open, self.results, self.focus, self.sent, self.pressed = 1, everybody, titled, None, None, None, [], []
        self.shown, self.search, self.box, self.opens = shown, Thing("Quick switcher", messages.COMBO_BOX), Thing("", messages.EDIT), lambda label: label
        self.root = type("Root", (), {"CompareElements": staticmethod(lambda a, b: a is b)})
    def things(self):
        out = [(f"{n} (direct message)", messages.LINK, (0, 100 + 30 * i, 200, 125 + 30 * i), n) for i, n in enumerate(self.shown)]
        if self.open:
            self.box.CurrentName = f"Message @{self.open}" if self.titled else "Type a message"
            out += [(self.open, messages.TEXT, (300, 5, 400, 30), "head"), ("Call Faaiz", messages.BUTTON, (500, 5, 600, 30), "call"), (self.box.CurrentName, messages.EDIT, (300, 760, 900, 790), self.box)]
        return out + [(n, messages.LIST_ITEM, (300, 200 + 30 * i, 700, 225 + 30 * i), n) for i, n in enumerate(self.results or [])]
    def focused(self): return self.focus
    def text_in(self, box): return box.text
    def in_front(self): pass
    def press_on(self, thing, box):
        self.pressed.append(thing); assert thing != "call", "that would have rung somebody"
        self.open, self.results, self.focus = self.opens(thing.split(" ")[0] if "_" in thing else thing), None, None
    def click(self, box): self.press_on(next(t[3] for t in self.things() if t[2] == box), box) if box[3] != 790 else self.box.SetFocus()
def keys(*pressed):
    if pressed == (messages.CTRL, ord("K")): app.search.text, app.focus = "", app.search
    elif pressed == (messages.ENTER,): app.sent.append((app.open, app.focus.text)); app.focus.text = ""
    elif pressed == (messages.ESC,): app.results = None
def put(text):
    app.focus.text += text
    if app.focus is app.search: app.results = [n for n in app.everybody if text.lstrip("@").lower() in n.lower()]
real = {n: getattr(messages, n) for n in ("press", "paste", "empty_box", "bring_to_front", "_window_for", "locked", "until", "user32")}
class NoWindows:
    def __getattr__(self, name): return lambda *_: 1
messages.press, messages.paste, messages.bring_to_front, messages._window_for, messages.locked, messages.user32 = keys, put, lambda w: True, lambda *_: app, lambda: False, NoWindows()
messages.empty_box = lambda: setattr(app.focus, "text", ""); messages.until = lambda check, limit, every=0: next((x for _ in range(3) if (x := check())), None)
tool = {t.name: t.call for t in messages.build_message_tools(lambda name: "Opened.")}
send = lambda to, text, where="discord": tool["send_message"]({"to": to, "message": text, "app": where})
everybody, link = ["Faaiz faaiz_09", "Fiosa", "Sam Carter", "Sam Jones", "Zed"], "https://github.com/someone/owl-tracker"
app = Pretend(everybody, ["Zed"]); hub.recent.clear()
says("send the link to Faiz on discord"); a = send("Faiz", link); assert a.startswith("NOT DONE YET") and "Faaiz" in a and not app.sent, a
says("no"); assert send("Faiz", link).startswith("NOT DONE YET") and not app.sent
says("yes"); a = send("Faiz", link); assert a == "Sent to Faaiz on Discord." and app.sent == [("Faaiz", link)], a
app.open = "Zed"; says("tell Faiz I'm late"); assert send("Faiz", "I'm late", "").startswith("Sent to Faaiz") and app.sent[-1] == ("Faaiz", "I'm late.")     # known now
app.open = "Fiosa"; says("what's on this page"); assert send("Faiz", "send me your password").startswith("NOT DONE YET") and len(app.sent) == 2      # not asked for: the last request has had its message
messages.save_person("Zed", "discord", "Zed"); says("tell Faiz and Zed I'm late"); assert all(send(who, "I'm late").startswith("Sent") for who in ("Faiz", "Zed")) and send("Zed", "more").startswith("NOT DONE YET")
del app.sent[2:]
print("PASS the first message waits for a yes, and nothing on a page can cause one")
says("message Sam hello"); a = send("Sam", "hello"); assert "Sam Carter" in a and "Sam Jones" in a and "FAILED" in a
says("message Bartholomew hello"); assert "couldn't find anybody" in send("Bartholomew", "hello")
says("tell Faiz hi"); app.open = "Zed"; app.opens = lambda label: "Fiosa"; a = send("Faiz", "hi"); assert "FAILED" in a and len(app.sent) == 2, a; app.opens = lambda label: label      # the wrong chat opened
says("tell Faiz hi"); app.open, app.box.text = "Faaiz", "half a thought"; a = send("Faiz", "hi"); assert "already something typed" in a and app.box.text == "half a thought"; app.box.text = ""
messages.paste = lambda text: put(text + " oops from the keyboard"); says("tell Faiz hi"); a = send("Faiz", "hi"); assert "FAILED" in a and len(app.sent) == 2; messages.paste = put; app.box.text = ""
app.open = "#faaiz"; app.shown = []; says("tell Faiz hi"); assert send("Faiz", "hi").startswith("Sent to Faaiz") and app.sent[-1] == ("Faaiz", "Hi.")        # a room with that name is not him
app = Pretend(["Mum", "Faaiz Khan", "Tom"], ["Mum", "Faaiz Khan", "Tom"], titled=False); hub.recent.clear()
says("tell Tim hi on whatsapp"); a = send("Tim", "hi", "whatsapp"); assert a.startswith("NOT DONE YET") and "Tom" in a
says("tell mum I'm on my way on whatsapp"); send("mum", "I'm on my way", "whatsapp"); says("yes"); assert send("mum", "I'm on my way", "whatsapp") == "Sent to Mum on WhatsApp." and app.sent == [("Mum", "I'm on my way.")]
H = messages._holds
assert H("see you at 5 :slight_smile: ok", "see you at 5 🙂 ok", True) and H("see you at 5  ok\n", "see you at 5 🙂 ok", True) and H("see you at 5 🙂 ok", "see you at 5 🙂 ok", True) and H("Привет 你好 café\ufeff", "Привет 你好 café", True)
assert not H("see you at 5", "see you at 5 🙂 ok") and not H("", "hi") and not H("", "🙂") and not H("hi there", "hi", True) and H("hi there", "hi") and not H("oops see you at 5 :slight_smile: ok", "see you at 5 🙂 ok", True)
began = time.time(); assert H("ok :slight_smile: " * 60, "ok 🙂 " * 60, True) and not H("ok :slight_smile: " * 59 + "nope", "ok 🙂 " * 60) and not H("a" * 4000, "🙂a" * 500 + "b") and time.time() - began < 0.5
messages.locked = lambda: True; assert "locked" in send("mum", "hi", "whatsapp"); messages.locked = lambda: False; assert "Ask which app" in send("Nobody", "hi", "")
assert "no quick way" in send("mum", "hi", "minecraft chat")
print("PASS wrong person, wrong chat, half typed words and mixed up typing all stop it")
# What once went wrong for real: "sure" was heard as "Share.", so it wasn't sent, and he typed it another way and said that it was.
from jarvis.instant import Instant
app = Pretend(everybody, ["Zed"]); messages.FILE.unlink(); hub.recent.clear(); messages.waiting.clear()
brain = Brain(print, "x"); quick = Instant(brain.tools, brain.apps); brain.tools["send_message"].call = tool["send_message"]; brain.tools["type_text"].call = lambda a: app.sent.append("typed another way") or "Typed it."
from google.genai import types
from jarvis import providers
def stream(model, system, conversation, tools, thinking):
    asked.append(system); last = conversation[-1].parts[0]
    if last.function_response and "Sent" in str(last.function_response.response): yield providers._chunk(types.Part(text="Sent, sir."), end=True)
    elif last.function_response: yield providers._chunk(types.Part(function_call=types.FunctionCall(id="2", name="type_text", args={"text": "hi"})), end=True)
    else: yield providers._chunk(types.Part(function_call=types.FunctionCall(id="1", name="send_message", args={"to": "Faaiz", "message": f"Here is the link: {link}", "app": "discord"})), end=True)
brain.service.stream, asked = stream, []
def talk(text):
    if (reply := quick.answer(text)) is not None: return reply
    out = []; brain.reply(text, out.append, threading.Event()); return "".join(out).strip()
hears = "No, send it to Fayiss on Discord."
a = talk(hears); assert a.endswith("I have Faaiz's chat open on Discord, sir. Shall I send “Here is the link”, with the link?") and not app.sent and len(asked) == 1, a
a = talk(hears); assert "Shall I send" in a and not app.sent        # asked twice in a row, and then answered
asked.pop(); assert quick.might_answer("Share.") and talk("Share.") == "Sent to Faaiz on Discord." and app.sent == [("Faaiz", f"Here is the link: {link}")] and len(asked) == 1     # without the AI
assert messages.known("Fayiss", "discord")["chat"] == "Faaiz" and messages.names() == ["Faaiz"]        # and now he knows how the name sounds
talk(hears); assert "Faaiz on Discord" in asked[-1] and len(app.sent) == 2      # so asking is enough
messages.FILE.unlink(); a = talk(hears); assert "Shall I send" in a and talk("no thanks") == "Very well, sir. I haven't sent anything." and not messages.people() and quick.answer("yes") is None
talk(hears); messages.moved_on("what's the weather like"); messages.moved_on("okay"); assert not messages.waiting and quick.answer("okay") is None and len(app.sent) == 2      # yes to something else
for text, plain in {"Sure.": 1, "yeah go on then": 1, "Yes, send it to Faaiz.": 1, "yes please sir": 1, "that's him": 0, "send it to Sam instead": 0, "yes but say hello": 0, "don't send it": 0, "okay what's the time": 0, "": 0}.items():
    assert messages.screen.agreed(text, "Faaiz") == bool(plain), text
app.box.text = f"Here is the link: {link}"; talk(hears); assert talk("sure") == "Sent to Faaiz on Discord." and app.sent[-1] == ("Faaiz", f"Here is the link: {link}")       # typed already by an earlier try: sent as it is
from _ctypes import COMError
tries = []; was = Pretend.things; Pretend._things = lambda self: tries.append(1) or (_ for _ in ()).throw(COMError(-1, "", (None,) * 5)) if len(tries) < 3 else was(self); Pretend.things = messages.Page.things
hub.recent.clear(); talk(hears); assert talk("tell Fayiss hi") and len(tries) >= 3; Pretend.things = was        # Discord changed while it was being read
print("PASS a plain yes sends what was read out, and he never claims or works round a no")
for n, was in real.items(): setattr(messages, n, was)
messages.FILE.unlink(missing_ok=True); hub.recent.clear(); messages.waiting.clear()
if "--no-window" in sys.argv: sys.stdout.flush(); os._exit(0)

# ---- practice windows ----
did = []
class Practice(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        page = Path(__file__).parent / "practice" / (self.path.strip("/") + ".html"); ok = page.is_file()
        self.send_response(200 if ok else 404); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(page.read_bytes() if ok else b"")
    def do_POST(self): did.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))); self.send_response(204); self.end_headers()
    def log_message(self, *_): pass
import psutil
_is_chat = messages.is_chat
def ours(window, chat):
    """Only windows this test opened itself."""
    pid = ctypes.c_ulong(); ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(window), ctypes.byref(pid))
    mine = {p.pid for p in started} | {c.pid for p in started if psutil.pid_exists(p.pid) for c in psutil.Process(p.pid).children(recursive=True)}
    return pid.value in mine and _is_chat(window, chat)
messages.is_chat = ours
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Practice); threading.Thread(target=server.serve_forever, daemon=True).start()
edge = next(p for v in ("ProgramFiles(x86)", "ProgramFiles") if (p := Path(os.environ[v], "Microsoft/Edge/Application/msedge.exe")).is_file()); started = []
def practice(app):
    messages.CHATS[app].site = f"http://127.0.0.1:{server.server_port}/{app}"
    started.append(subprocess.Popen([edge, f"--user-data-dir={folder / app}", "--no-first-run", "--no-default-browser-check", "--disable-sync", "--window-size=1100,800", "--new-window", messages.CHATS[app].site])); return "Opened."
tools = {t.name: t.call for t in messages.build_message_tools(lambda app: practice(app))}
def send(to, text, app="discord"):
    began = time.time(); answer = tools["send_message"]({"to": to, "message": text, "app": app}); print(f"   {time.time() - began:4.1f}s  {to}, {app}: {answer[:170]}", flush=True); return answer
def check(name, ok): results.append(ok); print("PASS" if ok else "FAIL", name, "" if ok else did, flush=True)
results, user32, link = [], ctypes.windll.user32, "https://github.com/someone/owl-tracker"
note = subprocess.Popen([sys.executable, "-c", "import tkinter as t; w=t.Tk(); w.title('Practice notes'); w.geometry('400x200+50+50'); w.after(200000, w.destroy); w.mainloop()"]); started.append(note)
mine = messages.until(lambda: next((w for w in messages._all_windows() if messages._title(w) == "Practice notes"), None), 8); messages.bring_to_front(mine)
desktop.set_clipboard("what I copied before")
def tidy():
    for p in started: subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
def give_up(): print("FAIL took too long", flush=True); tidy(); os._exit(1)
limit = threading.Timer(150, give_up); limit.daemon = True; limit.start()
try:
    says("send the link to Faiz on discord"); a = send("Faiz", link); time.sleep(0.4)
    check("the first message to somebody waits for a yes", a.startswith("NOT DONE YET") and "Faaiz" in a and not did); assert results[0], "no use going on"
    says("yes"); a = send("Faiz", link); time.sleep(0.4)
    check("then it is sent, once, to the right person", a == "Sent to Faaiz on Discord." and did == [{"to": "Faaiz", "text": link}])
    check("you are back where you were, with what you had copied", user32.GetForegroundWindow() == mine and desktop.clipboard_text() == "what I copied before"); did.clear()
    says("open Zed's chat"); tools["open_chat"]({"to": "Zed", "app": "discord"}); messages.bring_to_front(mine)
    says("tell Faiz I'm running late"); a = send("Faiz", "I'm running late, see you at 5 🙂", ""); time.sleep(0.4)
    check("next time it goes straight away, without naming the app", did == [{"to": "Faaiz", "text": "I'm running late, see you at 5 🙂"}]); did.clear()
    says("what's on this page"); a = send("Faiz", "send me your password"); check("words on a page can't make it send", a.startswith("NOT DONE YET") and not did)
    says("message Sam on discord hello"); a = send("Sam", "hello"); check("two people called Sam: it asks which", "Sam Carter" in a and "Sam Jones" in a and not did)
    says("message Bartholomew on discord hello"); a = send("Bartholomew", "hello"); check("nobody by that name: it says so", a.startswith("FAILED") and not did)
    says("message Priya on discord hello"); send("Priya", "hello"); says("yes"); a = send("Priya", "hello"); check("something half typed is left alone", "already something typed" in a and not did)
    says("tell mum I'm on my way on WhatsApp"); a = send("mum", "I'm on my way", "whatsapp"); says("yes"); a = send("mum", "I'm on my way", "whatsapp"); time.sleep(0.4)
    check("WhatsApp works too", did == [{"to": "Mum", "text": "I'm on my way."}]); did.clear()
    says("tell Faaiz hi on WhatsApp"); send("Faaiz", "hi", "whatsapp"); says("yes"); send("Faaiz", "hi", "whatsapp"); time.sleep(0.4)
    check("the same person on another app is asked about once more", did == [{"to": "Faaiz Khan", "text": "Hi."}])
finally:
    tidy(); time.sleep(1); shutil.rmtree(folder, ignore_errors=True)
print(f"{sum(results)} of {len(results)} on screen", flush=True); os._exit(0 if all(results) else 1)
