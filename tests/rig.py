"""A Jarvis to talk to with a synthetic voice, in real time: everything except the real mic, speaker and Gemini. Used by the *_aloud tests and test_loop."""
import os, sys, threading, time
from pathlib import Path
sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
import numpy as np
from scipy.signal import resample_poly
import fake_gemini
os.environ["GOOGLE_GEMINI_BASE_URL"] = fake_gemini.start()
import tempfile
from jarvis import config, hub, phrases, planner, startup
planner.FILE, startup.FILE, phrases.FILE = (Path(tempfile.mkdtemp(), n) for n in ("planner.json", "menu.json", "phrases.json"))     # never the user's own
opened = []; hub.show_dashboard = opened.append
config.FOLLOW_UP_WINDOW = 3.0
from jarvis.app import Jarvis
from jarvis.brain import Brain
from jarvis.speech import Ears, Voice

class FakeMic:
    def __init__(self): self.todo, self.next, self.rng = [], time.perf_counter(), np.random.default_rng(0)
    def read(self):
        self.next = max(self.next + 0.08, time.perf_counter() - 0.5); time.sleep(max(0, self.next - time.perf_counter()))
        noise = self.rng.normal(0, 30, 1280)
        return (noise + (self.todo.pop(0) if self.todo else 0)).clip(-32768, 32767).astype(np.int16)
class FakeSpeaker:
    until = 0.0
    def play(self, a): self.until = max(self.until, time.perf_counter()) + len(a) / 24000
    def stop(self): self.until = 0.0
    @property
    def busy(self): return time.perf_counter() < self.until

voice, mic, speaker = Voice(), FakeMic(), FakeSpeaker()
jarvis = Jarvis(mic, speaker, Ears(), voice, lambda announce: Brain(announce, "test"))
launched = []
jarvis.brain.tools["open_app"].run = lambda name: (launched.append(name), "Opened.")[1]         # nothing is really opened
stopped = threading.Event()
spoken, real = [], voice.speak
voice.speak = lambda text: (spoken.append(text), real(text))[1]
threading.Thread(target=jarvis.run, args=(lambda: not stopped.is_set(),), daemon=True).start()

def say(text, speaker_name="am_michael", loud=1.0):
    a, _ = voice.kokoro.create(text, voice=speaker_name, speed=1.0, lang="en-us")
    a = resample_poly(a, 2, 3) * 20000 * loud
    a = np.pad(a, (0, -len(a) % 1280)); mic.todo += list(a.reshape(-1, 1280))
problems = []
def passed(what, ok, *more):
    print("PASS" if ok else "FAIL", what, *more, flush=True)
    if not ok: problems.append(what)
def until(what, check, limit):
    end = time.time() + limit
    while time.time() < end:
        if check(): print(f"PASS {what}"); return
        time.sleep(0.02)
    passed(what, False)
R = fake_gemini.requests
def last_user(): return fake_gemini.last_text(R[-1]) if R else ""

def finish(): sys.stdout.flush(); os._exit(bool(problems))
