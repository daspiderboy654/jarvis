"""Clicking, reading, the "ask first" rule, picking tools and the head start. Shows a small practice window for a few seconds:
leave the mouse and keyboard alone until it closes. "--no-window" leaves that part out."""
import ctypes, os, subprocess, sys, tempfile, threading, time, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
from jarvis import choose_tools, desktop, hub, planner, providers, screen, startup
planner.FILE, startup.FILE, desktop.MEMORY = (Path(tempfile.mkdtemp(), n) for n in ("planner.json", "menu.json", "memory.json"))
from jarvis import phrases; phrases.FILE = planner.FILE.with_name("phrases.json")
def says(text): time.sleep(0.02); hub.said, hub.said_at = text, time.time(); time.sleep(0.02)

says("click the send button"); assert screen.needs_yes("Send") is None and screen.needs_yes("Settings") is None
says("delete it"); assert screen.needs_yes("Delete") is None
says("send a message to Sam saying hello"); assert "NOT DONE" in screen.needs_yes("Send"); assert "NOT DONE" in screen.needs_yes("Send")   # asking twice changes nothing
says("no don't do it"); assert "NOT DONE" in screen.needs_yes("Send")
says("yes go ahead"); assert "NOT DONE" in screen.needs_yes("Delete account"); assert "NOT DONE" in screen.needs_yes("Send")
says("yes"); assert screen.needs_yes("Send") is None and "NOT DONE" in screen.needs_yes("Send")     # one yes, one click
says("click buy now"); assert "NOT DONE" in screen.needs_yes("Buy now"); says("yes please"); assert screen.needs_yes("Buy now") is None
print("PASS risky buttons need the user's own word")

B, T, E = screen.BUTTON, screen.TEXT, screen.EDIT
best = lambda want, *things: max(things, key=lambda t: screen.match(screen._plain(t[0]), t[1], want))[0]
assert best("subscribe", ("Subscribe to our newsletter for more", T), ("Subscribe", B), ("Unsubscribe", B)) == "Subscribe"
assert best("search box", ("Search", B), ("Search", E), ("Box office", B)) == "Search" and screen.match("search", E, "search box") > screen.match("search", B, "search box")
assert screen.match("home", B, "settings") == 0 and screen.match("setings", B, "settings") > 0
assert screen.read_spot('```json\n{"box_2d": [100, 200, 300, 400], "label": "Play"}\n```', (1000, 500, 2000, 1500)) == ("Play", (1200, 600, 1400, 800))
assert screen.read_spot('{"box_2d": null}', (0, 0, 1, 1)) is None and screen.read_spot("no idea", (0, 0, 1, 1)) is None
print("PASS the right thing is picked")

for said, needs in {"remind me to call mum at five": "add_to_calendar", "close spotify": "close_app", "send that to my phone": "message_phone",
                    "what's my battery at": "pc_status", "summarise my history essay": "read_file", "what's in the news": "get_news",
                    "add eggs to the list": "add_to_list", "type hello and send it": "press_enter", "when I say yt open youtube": "add_keyword",
                    "put a ten minute timer on": "set_timer", "forget where I live": "forget", "make a routine called bed time": "save_routine",
                    "how are you": "more_abilities", "who won the match": "search_web", "I live in Leeds": "set_home_town"}.items():
    assert needs in choose_tools.wanted(said), said
assert len(choose_tools.wanted("how are you")) < 16 and choose_tools.wanted("start movie time", ["movie time"]) is None
print("PASS requests get the tools they need")

folder = Path(tempfile.mkdtemp()); desktop._folders = lambda: {"documents": folder}
with zipfile.ZipFile(folder / "History essay.docx", "w") as z: z.writestr("word/document.xml", "<w:p><w:t>The Tudors &amp; more</w:t></w:p><w:p><w:t>Henry</w:t></w:p>")
(folder / "broken essay notes.docx").write_text("not a zip")
assert "The Tudors & more\nHenry" in desktop.read_file.call({"name": "history essay"}) and "FAILED" in desktop.read_file.call({"name": "broken essay"}) and "FAILED" in desktop.read_file.call({"name": "nope"})
print("PASS documents are read")

# A head start that is withdrawn must leave no trace, and must not do anything.
from google.genai import types
from jarvis.brain import Brain
brain, used, asked = Brain(print, "x"), [], []
def stream(model, system, conversation, tools, thinking):
    asked.append((conversation[-1].parts[0], {t["name"] for t in tools}))
    last = conversation[-1].parts[0]
    if last.function_response: yield providers._chunk(types.Part(text="Done."), end=True)
    elif "odd" in last.text: yield providers._chunk(types.Part(function_call=types.FunctionCall(id="1", name="more_abilities" if len(tools) < 30 else "lock_pc", args={})), end=True)
    else: yield providers._chunk(types.Part(function_call=types.FunctionCall(id="1", name="open_app", args={"name": "x"})), end=True)
brain.service.stream = stream
for name in ("open_app", "lock_pc"): brain.tools[name].call = lambda a, name=name: (used.append(name), "Done.")[1]
def begin(text):
    go, cancel, out = threading.Event(), threading.Event(), []
    t = threading.Thread(target=brain.reply, args=(text, out.append, cancel, "", go)); t.start(); time.sleep(0.4)
    return go, cancel, out, t
go, cancel, out, t = begin("open x"); assert not used and len(asked) == 1
cancel.set(); t.join(2); assert not t.is_alive() and not used and brain.turns == [] and brain.note == "" and brain.offered == []
go, cancel, out, t = begin("open x and more"); assert not used; go.set(); t.join(2); assert used == ["open_app"] and len(brain.turns) == 1 and "Done." in "".join(out)
assert "interrupted" not in asked[1][0].text
go, cancel, out, t = begin("something odd"); go.set(); t.join(2); assert used == ["open_app", "lock_pc"] or len(asked[-1][1]) == len(brain.tools), (used, len(asked[-1][1]))
print("PASS thinking early does nothing until the user has finished")

held = []
class Mouse:        # a user who is holding the left button for a moment, then one who won't let go
    def __getattr__(self, name): return getattr(ctypes.windll.user32, name)
    def GetAsyncKeyState(self, key): held.append(key); return 0x8000 if key == 1 and (forever or len(held) < 20) else 0
real_user32, screen.user32 = screen.user32, Mouse()
forever = False; assert screen._hands_off(1) and len(held) >= 20
forever = True; began = time.time(); assert not screen._hands_off(0.3) and time.time() - began < 1
screen.user32 = real_user32
print("PASS he waits for the user to let go of the mouse")
if "--no-window" in sys.argv: print("ALL PASSED, without the window", flush=True); os._exit(0)

WINDOW = '''
import sys
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import *
app = QApplication([]); w = QWidget(None, Qt.WindowType.WindowStaysOnTopHint); w.setWindowTitle("Jarvis practice window"); box = QVBoxLayout(w)
def tell(what): print(what, flush=True)
for name in ("Start game", "Delete everything", "Send"):
    b = QPushButton(name); b.clicked.connect(lambda _=0, n=name: tell("clicked " + n)); box.addWidget(b)
line = QLineEdit(); line.setAccessibleName("Search"); line.returnPressed.connect(lambda: tell("entered " + line.text())); box.addWidget(line)
page = QPlainTextEdit(chr(10).join(f"Line {i} of a long story about owls." for i in range(300))); page.setReadOnly(True); page.setAccessibleName("Story"); box.addWidget(page)
page.verticalScrollBar().valueChanged.connect(lambda v: tell(f"scrolled {v}"))
w.resize(420, 420); w.show(); w.activateWindow(); QTimer.singleShot(25000, app.quit); app.exec()
'''
p = subprocess.Popen([sys.executable, "-c", WINDOW], stdout=subprocess.PIPE, text=True, env={**os.environ, "QT_ENABLE_HIGHDPI_SCALING": "1"})
lines = []; threading.Thread(target=lambda: [lines.append(l.strip()) for l in p.stdout], daemon=True).start()
u, handle = ctypes.windll.user32, None; u.FindWindowW.restype = ctypes.c_void_p
for _ in range(60):
    time.sleep(0.15); handle = u.FindWindowW(None, "Jarvis practice window")
    if handle: break
assert handle; time.sleep(0.6)
desktop.press(0x12); u.SetForegroundWindow(ctypes.c_void_p(handle)); time.sleep(0.3)
screen.front_window = lambda: handle        # whatever else happens, never the user's own windows
pointed = []
tools = {t.name: t for t in screen.build_screen_tools(lambda what, picture: (pointed.append((what, len(picture))), '{"box_2d": null}')[1])}
def until(check):
    end = time.time() + 3
    while time.time() < end and not check(): time.sleep(0.05)
    return check()
try:
    before = ctypes.wintypes.POINT(); u.GetCursorPos(ctypes.byref(before))
    says("click start game"); result = tools["click_on"].call({"what": "the start game button"})
    assert result == "Clicked 'Start game'." and until(lambda: "clicked Start game" in lines), (result, lines)
    stop = threading.Event()        # somebody moving the mouse about must not send clicks astray
    def fidget():
        step = 0
        while not stop.is_set():        # as a real mouse reports it: small moves, hundreds of times a second
            step += 1; u.mouse_event(1, 25 if step // 12 % 2 else -25, 15 if step // 7 % 2 else -15, 0, 0); time.sleep(0.002)
    threading.Thread(target=fidget, daemon=True).start()
    for n in range(2, 32):
        says("click start game"); assert "Clicked" in tools["click_on"].call({"what": "start game"}) and until(lambda: lines.count("clicked Start game") == n), (n, lines)
    stop.set(); time.sleep(0.05)
    print("PASS clicks land even while the mouse is being moved")
    says("tidy up"); assert "NOT DONE" in tools["click_on"].call({"what": "Delete everything"}); time.sleep(0.3); assert "clicked Delete everything" not in lines
    says("yes"); assert "Clicked" in tools["click_on"].call({"what": "Delete everything"}) and until(lambda: "clicked Delete everything" in lines)
    assert "FAILED" in tools["click_on"].call({"what": "purple elephant"}) and pointed[0][0] == "purple elephant" and pointed[0][1] > 3000
    print("PASS buttons are really clicked, risky ones only after a yes")
    text = tools["read_window"].call({}); assert "Line 0 of a long story" in text and "Line 299" in text and text.startswith("Jarvis practice window"), text[:300]
    print("PASS the window's text is read, even the part out of view")
    assert "Clicked" in tools["click_on"].call({"what": "search box"}); time.sleep(0.2)
    if u.GetForegroundWindow() == (handle & 0xffffffff) or ctypes.c_void_p(u.GetForegroundWindow()).value == handle:
        desktop.type_text.call({"text": "owls"}); says("search for owls"); assert tools["press_enter"].call({}) == "Done." and until(lambda: "entered owls" in lines), lines
        print("PASS typing and Enter")
        assert tools["scroll"].call({"direction": "down", "amount": 2}) == "Done." and until(lambda: any(l.startswith("scrolled") for l in lines)), lines
        print("PASS scrolling")
    else: print("SKIPPED typing and scrolling: the practice window wasn't in front")
finally:
    p.terminate()
print("ALL PASSED", flush=True); os._exit(0)
