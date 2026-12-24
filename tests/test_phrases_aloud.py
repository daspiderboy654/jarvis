"""The user's own phrases and conversation mode, out loud and in real time."""
from rig import *

time.sleep(1)
# The user's own phrases: taught out loud, then said without "Hey Jarvis"
n = len(R); say("Hey Jarvis, make the words movie time open the apps YouTube and Instagram.")
until("a phrase is taught out loud, without Gemini", lambda: any(e["say"] == "movie time" and e["open"] == ["youtube", "instagram"] for e in phrases.load()) and len(R) == n, 12)
until("and he confirms", lambda: jarvis.state == "idle" and not speaker.busy, 14); time.sleep(1)
say("Movie time, Jarvis."); until("saying it opens the apps, with no Hey Jarvis", lambda: launched == ["youtube", "instagram"] and len(R) == n, 7)
until("he goes quiet again", lambda: jarvis.state == "idle" and not speaker.busy, 9); time.sleep(1)
launched.clear(); phrases.put({"say": "wakey wakey", "open": ["Brave", "Discord"], "chat": True})
started = time.perf_counter(); say("Wakey wakey, Jarvis.", "bm_daniel"); length = len(mic.todo) * 0.08
until("wakey wakey opens the apps", lambda: launched == ["Brave", "Discord"], 7); print("   ", round(time.perf_counter() - started - length, 2), "s after the last word")
until("he greets the user and starts a chat", lambda: any(s in sum(phrases.HELLOS.values(), ()) for s in spoken) and len(R) == n + 1 and "wakey wakey" in last_user() and "already said" in last_user(), 7)
until("then he listens", lambda: not speaker.busy and jarvis.state == "listening", 14); time.sleep(0.5)
say("I slept really well last night."); until("the answer needs no wake word", lambda: "slept" in last_user() and "quick chat" in last_user(), 9)
until("and he listens once more", lambda: not speaker.busy and jarvis.state == "listening", 14); time.sleep(0.5)
say("That's all."); until("until they are done", lambda: jarvis.state == "idle", 9); time.sleep(1)
n = len(launched); say("We watched a movie last time and it was terrible."); time.sleep(4); ok = len(launched) == n and jarvis.state == "idle"
passed("similar words in ordinary talk do nothing", ok)
say("Hey Jarvis, let's talk.")
until("conversation mode starts by voice", lambda: hub.hands_free and speaker.busy, 9)
until("and he listens", lambda: not speaker.busy and jarvis.state == "listening", 9); time.sleep(0.5)
say("I am thinking about"); mic.todo += [np.zeros(1280)] * 11; say("the capital of Australia.")
until("a pause in the middle of a sentence is waited out", lambda: "about" in jarvis.heard.lower() and "capital of australia" in jarvis.heard.lower(), 12)
until("the answer comes without the wake word", lambda: "Canberra" in last_user() or "thinking about" in last_user(), 6)
until("he finishes and keeps listening", lambda: not speaker.busy and jarvis.state == "listening", 12); time.sleep(0.5)
say("That's all."); until("that's all ends it", lambda: jarvis.state == "idle" and not hub.hands_free, 8); time.sleep(1)
stopped.set()
quiet = [jarvis.ears.transcribe(np.random.default_rng(i).normal(0, a, 32000).astype(np.float32)) for i, a in enumerate((.001, .01, .05))]
passed("noise is not turned into words", not any(quiet), quiet)
finish()
