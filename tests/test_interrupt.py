"""What happens when a reply is interrupted, or never comes. Uses a stand-in for Gemini and no speech models."""
import os, sys, tempfile, threading
from pathlib import Path
sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
import fake_gemini
os.environ["GOOGLE_GEMINI_BASE_URL"] = fake_gemini.start()
from jarvis import config, phrases, planner
planner.FILE, phrases.FILE = (Path(tempfile.mkdtemp(), n) for n in ("planner.json", "phrases.json"))     # never the user's own
from jarvis.brain import Brain
R, problems = fake_gemini.requests, []
def last_user(): return fake_gemini.last_text(R[-1]) if R else ""
def passed(what, ok): print("PASS" if ok else "FAIL", what, flush=True); ok or problems.append(what)

# Interrupted while Gemini is still writing: that reply never joins the conversation, so Gemini gets a summary of it.
brain, stop, heard = Brain(print, "test"), threading.Event(), []
brain.reply("Capital?", lambda t: None, threading.Event()); place = list(brain.turns)
brain.reply("Tell me a story", lambda t: (heard.append(t), len(heard) > 20 and stop.set()), stop)
brain.reply("Never mind, the capital?", lambda t: None, threading.Event())
ok = brain.turns[:-1] == place and len(R[-1]["contents"]) == 3 and "patient butler" in last_user() and "Tell me a story" in last_user()
passed("interrupting mid-sentence keeps the conversation straight", ok)
from jarvis.brain import TooSlow, explain
config.GIVE_UP_AFTER, config.ASK_BACKUP_AFTER = 2.0, 1.0
try: Brain(print, "test").reply("Are you stuck?", print, threading.Event()); ok = False
except TooSlow as e: ok = "too long" in explain(e)
passed("gives up on a request that never answers", ok)
sys.stdout.flush(); os._exit(bool(problems))
