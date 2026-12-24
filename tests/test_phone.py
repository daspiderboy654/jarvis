"""The phone link against a stand-in for Telegram on localhost, with the real speech models and pretend Gemini."""
import json, os, re, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty, Queue
sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
import fake_gemini
os.environ["GOOGLE_GEMINI_BASE_URL"] = fake_gemini.start()
import keyring
from jarvis import config, hub, phone, planner, startup
planner.FILE, startup.FILE = (Path(tempfile.mkdtemp(), n) for n in ("planner.json", "menu.json"))     # never the user's own
from jarvis import phrases; phrases.FILE = planner.FILE.with_name("phrases.json")
kept = {}       # nor their real token
keyring.get_password = lambda *place: kept.get(place)
keyring.set_password = lambda service, name, value: kept.__setitem__((service, name), value)
keyring.delete_password = lambda *place: kept.pop(place, None)

inbox, sent, files, TOKEN = Queue(), [], {}, "123:SECRET"
class Telegram(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def date_time_string(self, timestamp=None): return super().date_time_string(time.time() - 2400)     # this PC's clock is 40 minutes fast
    def reply(self, code, data, raw=False):
        data = data if raw else json.dumps(data).encode()
        self.send_response(code); self.send_header("content-length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self): self.reply(200, files[self.path.rsplit("/", 1)[1]], raw=True)
    def do_POST(self):
        token, method = re.match(r"/bot([^/]*)/(\w+)", self.path).groups()
        body = self.rfile.read(int(self.headers["content-length"]))
        if token != TOKEN: return self.reply(401, {"ok": False, "description": "Unauthorized"})
        result = True
        if method == "getMe": result = {"username": "my_jarvis_bot"}
        elif method == "getFile": result = {"file_path": "voice/" + json.loads(body)["file_id"]}
        elif method == "getUpdates":
            try: result = [inbox.get(timeout=0.3)]
            except Empty: result = []
        elif method.startswith("send") and method != "sendChatAction": sent.append((method, body))
        self.reply(200, {"ok": True, "result": result})
server = ThreadingHTTPServer(("127.0.0.1", 0), Telegram); server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
phone.API = f"http://127.0.0.1:{server.server_port}"

ME, STRANGER, count = 1001, 6666, iter(range(1, 999))
def text_from(sender, text="", ago=0, kind="private", **more):
    inbox.put({"update_id": next(count), "message": {"date": int(time.time() - 2400 - ago), "from": {"id": sender}, "chat": {"id": sender, "type": kind},
                                                     **({"text": text} if text else {}), **more}})
def wait(n, limit=15):
    end = time.time() + limit
    while len(sent) < n and time.time() < end: time.sleep(0.02)
    time.sleep(0.4); assert len(sent) == n, (n, sent); return sent[-1]
def said(item): return json.loads(item[1])["text"]

from jarvis.app import Jarvis
from jarvis.brain import Brain
from jarvis.speech import Ears, Voice
voice = Voice(); aloud = []
class Quiet: busy = False; name = "none"
jarvis = Jarvis(Quiet(), Quiet(), Ears(), voice, lambda announce: Brain(announce, "test"))
link = hub.phone = phone.Phone(jarvis); T = jarvis.brain.tools
assert "FAILED" in T["message_phone"].call({"text": "hi"}) and not link.linked
for bad in ("nonsense", "bad token\nwith lines"):
    try: link.begin(bad); assert False
    except phone.TelegramError as e: assert bad not in str(e)
assert not kept
bot, code = link.begin(TOKEN); assert bot == "my_jarvis_bot" and len(code) == 8
text_from(STRANGER, "/start"); text_from(STRANGER, "open calculator"); text_from(STRANGER, code, kind="group"); time.sleep(1.5)
assert not sent and not link.linked
text_from(ME, f"/start {code}"); assert "At your service" in said(wait(1)) and link.linked and startup.load("telegram_owner", 0) == ME
print("PASS only the right code connects a phone")
text_from(STRANGER, code); text_from(STRANGER, "what time is it"); time.sleep(1.2); assert len(sent) == 1 and link.owner == ME
print("PASS strangers are ignored afterwards")
text_from(ME, "what time is it?"); assert said(wait(2)).startswith("It's "); assert not fake_gemini.requests
text_from(ME, "What's the capital of Australia?"); assert "Canberra" in said(wait(3)) and "from the user's phone" in fake_gemini.last_text(fake_gemini.requests[-1])
print("PASS texts are answered")
text_from(ME, "lock my pc", ago=3600); assert "haven't acted on it" in said(wait(4)) and "lock my pc" in said(sent[-1])
print("PASS old commands are reported, not run")
heard, _ = voice.kokoro.create("What's the capital of Australia?", voice="am_michael", speed=1.0, lang="en-us")
files["note1"] = phone.to_voice_message(heard, 24000); assert files["note1"][:4] == b"OggS" and b"OpusHead" in files["note1"][:200]
text_from(ME, voice={"file_id": "note1", "duration": 2}); wait(6, 30)
assert "capital of Australia" in said(sent[4]), sent[4]
method, body = sent[5]; assert method == "sendVoice" and b"Canberra" in body and b"OggS" in body
back = jarvis.ears.transcribe(phone.from_voice_message(body[body.index(b"OggS"):body.rindex(b"\r\n--")])); assert "Canberra" in back, back
print("PASS a voice message is heard, and answered in his voice:", back)
text_from(ME, "set a timer for my tea"); assert said(wait(7)) == "Your timer is running, sir."
method, body = wait(8); assert method == "sendVoice" and b"tea timer is up" in body and "tea timer" in jarvis.announcements.get_nowait()
print("PASS reminders are said aloud and sent to the phone")
assert "Sent" in T["message_phone"].call({"text": "Dinner, sir."}) and said(wait(9)) == "Dinner, sir."
from jarvis import desktop
desktop.screen_jpeg = lambda: b"PICTURE"       # not the user's real screen
assert "Sent" in T["send_screenshot_to_phone"].call({}) and wait(10)[0] == "sendPhoto"
text_from(ME, photo=[{"file_id": "x"}]); assert "only take texts" in said(wait(11))
files["bad"] = b"not sound"; text_from(ME, voice={"file_id": "bad", "duration": 2}); assert "went wrong" in said(wait(12))
again = phone.Phone(jarvis); assert again.linked; again.session += 1
link.disconnect(); assert not link.linked and not kept and not startup.load("telegram_owner", None)
time.sleep(1)       # the old listeners finish their last look, which would take messages meant for the new one
bot, code = link.begin(TOKEN)
for guess in range(5): text_from(STRANGER, f"{guess:08x}")
text_from(STRANGER, code); time.sleep(3); assert not link.linked and len(sent) == 12
print("PASS five wrong guesses cancel the code")
import urllib.error
real_open, tries = phone.urllib.request.urlopen, []
def shaky(asked, timeout):
    if "sendMessage" in asked.full_url:
        tries.append(asked)
        if len(tries) < 3: raise urllib.error.URLError(ConnectionResetError("dropped"))
    return real_open(asked, timeout=timeout)
phone.urllib.request.urlopen = shaky; phone.request(TOKEN, "sendMessage", chat_id=ME, text="Still here, sir.")
assert len(tries) == 3 and len(sent) == 13 and "Still here" in said(sent[-1]); tries.clear()
def dead(asked, timeout): tries.append(asked); raise urllib.error.URLError("no internet")
phone.urllib.request.urlopen = dead
try: phone.request(TOKEN, "sendMessage", chat_id=ME, text="x"); assert False
except OSError as e: assert "sendMessage" in tries[-1].full_url and "SECRET" not in str(e)
print("PASS a dropped connection doesn't lose his reply")
print("ALL PASSED", flush=True); os._exit(0)
