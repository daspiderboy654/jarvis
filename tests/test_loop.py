"""Talks to Jarvis with a synthetic voice, in real time, through everything except the real mic, speaker and Gemini."""
import os, sys, threading, time
from pathlib import Path
sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
import numpy as np
from scipy.signal import resample_poly
import fake_gemini
os.environ["GOOGLE_GEMINI_BASE_URL"] = fake_gemini.start()
from jarvis import config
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
running = True
spoken, real = [], voice.speak
voice.speak = lambda text: (spoken.append(text), real(text))[1]
threading.Thread(target=jarvis.run, args=(lambda: running,), daemon=True).start()

def say(text, speaker_name="am_michael", loud=1.0):
    a, _ = voice.kokoro.create(text, voice=speaker_name, speed=1.0, lang="en-us")
    a = resample_poly(a, 2, 3) * 20000 * loud
    a = np.pad(a, (0, -len(a) % 1280)); mic.todo += list(a.reshape(-1, 1280))
def until(what, check, limit):
    end = time.time() + limit
    while time.time() < end:
        if check(): print(f"PASS {what}"); return
        time.sleep(0.02)
    print(f"FAIL {what}"); global failed; failed = True
failed = False
R = fake_gemini.requests
def last_user(): return R[-1]["input"] if R else ""

from jarvis.instant import Instant
assert isinstance(jarvis.instant, Instant)
time.sleep(1); say("What's the capital of Australia?"); time.sleep(4)
print("PASS ignores speech without the wake word" if not R else "FAIL answered without wake word"); failed |= bool(R)
say("Hey Jarvis, what's the capital of Australia?")
until("one-breath question reaches Gemini", lambda: "capital of Australia" in last_user(), 8)
if "jarvis" in str(last_user()).lower(): print("FAIL wake phrase was left in the question"); failed = True
until("reply is spoken", lambda: speaker.busy and jarvis.last_delay, 5); print("   delay", round(jarvis.last_delay or -1, 2), "s with a 0.4 s pretend Gemini")
until("reply finishes", lambda: not speaker.busy, 12); time.sleep(0.7)
say("Set a timer for my tea.")
until("follow-up to his question needs no wake word, and tool result is sent back",
      lambda: len(R) == 3 and R[2]["input"][0]["type"] == "function_result" and R[2]["previous_interaction_id"] == "v1_2", 10)
until("timer is announced aloud", lambda: "tea timer" in " ".join(spoken), 12); time.sleep(2.5)
n = len(R); say("He was being really aggressive, who me?"); time.sleep(4)
print("PASS" if len(R) == n else "FAIL", "background talk after a finished answer is ignored"); failed |= len(R) != n
say("Hey Jarvis, what time is it?"); say("Are you a spider by any chance? And he said no, what does that mean?", "af_heart", 0.2)
until("someone quieter in the background is left out", lambda: jarvis.heard.lower().strip(" ?.") == "what time is it", 9)
until("simple command is answered without Gemini", lambda: spoken[-1].startswith("It's ") and len(R) == n, 4); time.sleep(6)
say("Hey Jarvis."); time.sleep(2.2); say("Tell me a long story.")
until("pause after the wake word is fine", lambda: "story" in str(last_user()), 9)
until("story starts", lambda: speaker.until - time.perf_counter() > 3, 6)
say("Hey Jarvis, are you busy?")
until("interrupting goes quiet", lambda: speaker.until - time.perf_counter() < 1, 4)
until("backup model takes over when requests run out", lambda: "backup" in " ".join(spoken).lower(), 9)
last = R[-1]
ok = "interrupted" in last["input"] and last["previous_interaction_id"] == "v1_4" and last["model"] != R[-2]["model"]
print("PASS" if ok else "FAIL", "Gemini is told about the interruption"); failed |= not ok
say("Hey Jarvis, why so sluggish?")
until("backup answers when the main model is slow", lambda: "quick as ever" in " ".join(spoken).lower(), 12)
print("   delay", round(jarvis.last_delay, 2), "s when the main model takes 8 s")
running = False
# Interrupted while Gemini is still writing: that reply never joins the conversation, so Gemini gets a summary of it.
brain, stop, heard = Brain(print, "test"), threading.Event(), []
brain.reply("Capital?", lambda t: None, threading.Event()); place = brain.previous
brain.reply("Tell me a story", lambda t: (heard.append(t), len(heard) > 20 and stop.set()), stop)
brain.reply("Never mind, the capital?", lambda t: None, threading.Event())
ok = R[-1]["previous_interaction_id"] == place and "patient butler" in R[-1]["input"] and "Tell me a story" in R[-1]["input"]
print("PASS" if ok else "FAIL", "interrupting mid-sentence keeps the conversation straight"); failed |= not ok
from jarvis.brain import TooSlow, explain
config.GIVE_UP_AFTER, config.ASK_BACKUP_AFTER = 2.0, 1.0
try: Brain(print, "test").reply("Are you stuck?", print, threading.Event()); ok = False
except TooSlow as e: ok = "too long" in explain(e)
print("PASS" if ok else "FAIL", "gives up on a request that never answers"); failed |= not ok
quiet = [jarvis.ears.transcribe(np.random.default_rng(i).normal(0, a, 32000).astype(np.float32)) for i, a in enumerate((.001, .01, .05))]
print("PASS" if not any(quiet) else "FAIL", "noise is not turned into words", quiet); failed |= any(map(bool, quiet))
sys.stdout.flush(); os._exit(failed)
