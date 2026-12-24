"""Other AI services, the window for choosing one, routines, repeating plans, alerts and updates. Nothing real is touched."""
import json, os, sys, tempfile, threading, time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
import keyring
from jarvis import config, desktop, guard, hub, planner, providers, startup, update
planner.FILE, startup.FILE, desktop.MEMORY = (Path(tempfile.mkdtemp(), n) for n in ("planner.json", "menu.json", "memory.json"))
from jarvis import phrases; phrases.FILE = planner.FILE.with_name("phrases.json")
kept = {}
keyring.get_password = lambda *place: kept.get(place)
keyring.set_password = lambda service, name, value: kept.__setitem__((service, name), value)

asked = []
class Service(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def answer(self, code, data, kind="application/json"):
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code); self.send_header("content-type", kind); self.send_header("content-length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def allowed(self):
        if self.headers["Authorization"] == "Bearer good": return True
        self.answer(401, {"error": {"message": "Invalid API Key"}})
    def do_GET(self):
        if self.allowed(): self.answer(200, {"data": [{"id": "big-brain"}, {"id": "no-tools"}, {"id": "text-embedding-3"}, {"id": "small-brain"}]})
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"]))); asked.append(body)
        if not self.allowed(): return
        if body["model"] == "no-tools" and body.get("tools"): return self.answer(400, {"error": {"message": "no-tools does not support tools"}})
        last = body["messages"][-1]; text = last["content"] if isinstance(last["content"], str) else last["content"][0]["text"]
        def say(**delta): return {"choices": [{"index": 0, "delta": delta, "finish_reason": None}]}
        end = {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
        if last["role"] == "tool": events = [say(content="All "), say(content="done, sir."), end]
        elif "milk" in text:        # two calls at once, with the arguments in pieces, as real services send them
            events = [say(tool_calls=[{"index": 0, "id": "a1", "function": {"name": "add_to_list", "arguments": ""}}]),
                      say(tool_calls=[{"index": 0, "function": {"arguments": '{"items": "mi'}}]), say(tool_calls=[{"index": 0, "function": {"arguments": 'lk", "name": "shopping"}'}}]),
                      say(tool_calls=[{"index": 1, "id": "b2", "function": {"name": "check_timers", "arguments": "{oops"}}]), end]
        elif "ponder" in text: events = [say(content="<thi"), say(content="nk>hmm, secret"), say(content=" thoughts</think>\n\nForty"), say(content=" two."), end]
        elif "cut" in text: events = [say(content="I was saying")]
        else: events = [say(role="assistant", content=""), say(content="Hello, sir."), end]
        self.answer(200, b": waking up\n\n" + b"".join(f"data: {json.dumps(e)}\n\n".encode() for e in events) + b"data: [DONE]\n\n", "text/event-stream")
server = ThreadingHTTPServer(("127.0.0.1", 0), Service); server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
providers.PROVIDERS["Groq"] = (f"http://127.0.0.1:{server.server_port}", "https://example.com/key", "Pretend.")
providers.PROVIDERS["Ollama"] = ("http://127.0.0.1:9", "", "Not running.")

from jarvis.brain import Brain, bad_key, explain
def ask(brain, text):
    out = []; brain.reply(text, out.append, threading.Event()); return " ".join("".join(out).split())
brain = Brain(print, "good", "Groq", "big-brain"); brain.check()
assert ask(brain, "hello") == "Hello, sir."
assert asked[-1]["messages"][0]["role"] == "system" and "big-brain, from Groq" in asked[-1]["messages"][0]["content"] and 12 < len(asked[-1]["tools"]) < 20
assert ask(brain, "add milk to my shopping list").endswith("All done, sir.") and hub.planner.lists == {"shopping": ["Milk"]}
m = asked[-1]["messages"]; assert [x["role"] for x in m] == ["system", "user", "assistant", "user", "assistant", "tool", "tool"], m
assert [c["id"] for c in m[4]["tool_calls"]] == ["a1", "b2"] == [x["tool_call_id"] for x in m[5:]] and "FAILED" in m[6]["content"]
assert ask(brain, "ponder this") == "Forty two."
try: ask(brain, "cut off"); assert False
except RuntimeError as e: assert "cut short" in str(e)
desktop.screen_jpeg = lambda: b"PICTURE"
import jarvis.brain; jarvis.brain.screen_jpeg = desktop.screen_jpeg
assert brain._ask_about_screen("what is this?") == "Hello, sir." and asked[-1]["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
assert brain.models == ["big-brain"] and Brain(print, "x").models == config.GEMINI_MODELS and Brain(print, "x", providers.GEMINI, "gemini-9").models[0] == "gemini-9"
print("PASS another service holds a conversation, uses tools and sees pictures")
for service, key, words in (("Groq", "bad", "key"), ("Ollama", "none", "can't reach Ollama, sir")):
    try: ask(Brain(print, key, service, "big-brain"), "hello"); assert False
    except Exception as e: assert words in explain(e) and bad_key(e) == (service == "Groq"), explain(e)
print("PASS problems are explained")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from jarvis.model_window import ModelWindow
qt = QApplication([])
def until(check, limit=10):
    end = time.time() + limit
    while not check() and time.time() < end: qt.processEvents(); time.sleep(0.01)
    assert check()
w = ModelWindow(); w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen); w.show()
assert w.services.currentText() == providers.GEMINI and w.models.currentText() == providers.AUTOMATIC
w.try_it(); assert "key first" in w.status.text()
w.services.setCurrentText("Groq"); w.keys.setText("bad"); w.find_models(); until(lambda: "didn't accept" in w.status.text())
w.keys.setText("good"); w.find_models(); until(lambda: w.models.count() == 3); assert w.models.findText("text-embedding-3") < 0
w.models.setCurrentText("no-tools"); w.try_it(); until(lambda: "can't use tools" in w.status.text()); assert not kept and not startup.load("brain", None)
w.models.setCurrentText("small-brain")
if len(sys.argv) > 1: w.grab().save(sys.argv[1])
w.try_it(); until(lambda: not w.isVisible())
assert providers.chosen() == ("Groq", "small-brain") and kept == {("Jarvis", "groq-api-key"): "good"} and w.key == "good"
from jarvis.__main__ import connect
b = connect(print, None); assert b.service.name == "Groq" and ask(b, "hello") == "Hello, sir."
b.use("Groq", "big-brain", "good"); assert not b.turns and b.models == ["big-brain"]
startup.save("brain", {"service": "Nonsense"}); assert providers.chosen() == (providers.GEMINI, providers.AUTOMATIC)
print("PASS a model can be chosen, is tried first, and is remembered")

from types import SimpleNamespace as N
from google import genai
class Searcher:         # the first model is busy twice, then answers without searching, then properly; the second never gets through
    tries = 0
    def generate_content(self, model, contents, config):
        busy = genai.errors.ServerError(503, {"error": {"message": "busy"}})
        if model.endswith("two"): raise busy
        self.tries += 1
        if self.tries < 3: raise busy
        return N(candidates=[N(content=N(parts=[N(text="Verstappen won.", thought=None)]), grounding_metadata=N(web_search_queries=["f1"] if self.tries > 3 else None))])
config.SEARCH_MODELS, config.SEARCH_FOR = ["one", "two"], 6
g = providers.Gemini("x"); g.client = N(models=Searcher()); assert g.search("Who won?") == "Verstappen won." and g.client.models.tries == 4
config.SEARCH_MODELS, config.SEARCH_FOR = ["two"], 1.5
began = time.time(); assert g.search("Who won?") is None and time.time() - began < 3
jarvis.brain.get_news, jarvis.brain.look_up = N(call=lambda a: "Headline: " + a["topic"]), N(call=lambda a: "FAILED: nothing")
assert "Headline: Who won?" in b._ask_web("Who won?") and "wasn't available" in b._ask_web("Who won?")       # Groq was picked, so Google isn't asked
jarvis.brain.get_news = N(call=lambda a: 1 / 0); assert b._ask_web("Who won?").startswith("FAILED")
print("PASS web search keeps trying, and falls back")

T, P = brain.tools, hub.planner
P = b.tools and hub.planner; T = b.tools
assert "Saved" in T["save_routine"].call({"name": "Movie Time", "steps": "open netflix; set the volume to 60"}) and "FAILED" in T["save_routine"].call({"name": "", "steps": "x"})
ask(b, "movie time"); assert "movie time: open netflix; set the volume to 60" in asked[-1]["messages"][0]["content"]
from jarvis.instant import Instant
instant = Instant(T, b.apps); T["save_routine"].call({"name": "good morning", "steps": "open spotify"}); assert instant.answer("Good morning.") is None
assert planner.Planner(print).routines.keys() == {"movie time", "good morning"} and "Removed" in T["remove_routine"].call({"name": "good morning"})
assert instant.answer("Good morning.").startswith("Good ")
print("PASS routines")

F = planner.following; monday = datetime(2027, 1, 4, 8, 0)
assert F(monday, "daily").day == 5 and F(datetime(2027, 1, 8, 8), "weekdays") == datetime(2027, 1, 11, 8) and F(monday, "weekly").day == 11 and F(datetime(2028, 2, 29), "yearly") == datetime(2029, 2, 28)
soon = (datetime.now() + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
assert "daily" in T["add_to_calendar"].call({"title": "vitamins", "when": soon.isoformat(), "remind_minutes_before": 0, "repeat": "daily"}) and "FAILED" in T["add_to_calendar"].call({"title": "x", "when": soon.isoformat(), "repeat": "hourly"})
assert len(P.between(soon, soon + timedelta(days=7))) == 7 and T["check_calendar"].call({"days": 4}).count("vitamins") == 3
assert "time for vitamins" in P.due(soon)[0] and P.due(soon + timedelta(minutes=1)) == [] and "time for vitamins" in P.due(soon + timedelta(days=1))[0]
assert len(P.due(soon + timedelta(days=5, hours=2))) == 1       # off for days: one mention, not five
assert "Cancelled" in T["remove_from_calendar"].call({"title": "vitamins"}) and not P.events
saturday = next(d for i in range(1, 9) if (d := soon + timedelta(days=i)).weekday() == 5)
T["add_to_calendar"].call({"title": "bag", "when": saturday.isoformat(), "repeat": "weekdays"}); assert datetime.fromisoformat(P.events[0]["when"]).weekday() == 0
print("PASS repeating plans")

class Battery:
    def __init__(self, percent, plugged): self.percent, self.power_plugged = percent, plugged
said = []; g = guard.Guard(said.append)
for battery, disk, heat in ((Battery(50, False), 50, 70), (Battery(19, False), 50, 95), (Battery(18, False), 4, 95), (Battery(18, True), 4, 95), (Battery(17, False), 4, 95), (None, 50, None)): g.look(battery, disk, heat)
assert [w for s in said for w in ("battery", "disk", "graphics") if w in s] == ["battery", "disk", "graphics", "battery"], said
print("PASS alerts, once each")
assert update.number("v2.10.0") > update.number("2.9.9") and update.number("2.0.0") == update.number("v2.0.0")
from jarvis.speech import split_sentences, without_repeats
assert split_sentences("The capital of Australia is Canberra, sir", first=True)[0] == [] and split_sentences("The capital of Australia is Canberra, si", first=True)[0] == []
assert split_sentences("Milk and eggs are on your shopping list, and I have set a reminder", first=True)[0] == ["Milk and eggs are on your shopping list,"]
assert without_repeats("Open Spotify. Open Spotify. Open Spo") == "Open Spotify." and without_repeats("Yes, yes, yes") == "Yes," and without_repeats("Turn it up") == "Turn it up"
print("PASS sentences are split where a person would pause")
print("ALL PASSED", flush=True); os._exit(0)
