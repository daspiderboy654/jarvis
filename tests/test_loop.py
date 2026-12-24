"""A simulated conversation with Jarvis, out loud and in real time."""
from rig import *

from jarvis.instant import Instant
assert isinstance(jarvis.instant, Instant)
time.sleep(1); say("What's the capital of Australia?"); time.sleep(4)
passed("ignores speech without the wake word", not R)
say("Hey Jarvis, what's the capital of Australia?")
until("one-breath question reaches Gemini", lambda: "capital of Australia" in last_user(), 8)
passed("the wake phrase is left out of the question", "jarvis" not in str(last_user()).lower())
until("reply is spoken", lambda: speaker.busy and jarvis.last_delay, 5); print("   delay", round(jarvis.last_delay or -1, 2), "s with a 0.4 s pretend Gemini")
until("reply finishes", lambda: not speaker.busy, 12); time.sleep(0.7)
say("Set a timer for my tea.")
until("follow-up to his question needs no wake word, and tool result is sent back",
      lambda: "functionResponse" in R[-1]["contents"][-1]["parts"][0]       # a head start that was dropped can add a request, but not a message
      and R[-1]["contents"][-2]["parts"][0]["thoughtSignature"] == "YWJjZA==" and "Canberra" in str(R[-1]["contents"][1]) and len(R[-1]["contents"]) == 5, 10)
until("timer is announced aloud", lambda: "tea timer" in " ".join(spoken), 12); time.sleep(2.5)
n = len(R); say("He was being really aggressive, who me?"); time.sleep(4)
passed("background talk after a finished answer is ignored", len(R) == n)
say("Hey Jarvis, what time is it?"); say("Are you a spider by any chance? And he said no, what does that mean?", "af_heart", 0.2)
until("someone quieter in the background is left out", lambda: jarvis.heard.lower().strip(" ?.") == "what time is it", 9)
until("simple command is answered without Gemini", lambda: spoken[-1].startswith("It's ") and len(R) == n, 4); time.sleep(6)
say("Hey Jarvis, open the command center.")
until("command centre opens by voice, without Gemini", lambda: opened == [True] and len(R) == n, 9); time.sleep(4)
say("Hey Jarvis, add finish my homework to my to do list.")
until("a job goes on the to-do list by voice", lambda: hub.planner.lists.get("to-do") == ["Finish my homework"] and len(R) == n, 10); time.sleep(5)
say("Hey Jarvis."); time.sleep(2.2); say("Tell me a long story.")
until("pause after the wake word is fine", lambda: "story" in str(last_user()), 9)
until("story starts", lambda: speaker.until - time.perf_counter() > 3, 6)
say("Hey Jarvis, are you busy?")
until("interrupting goes quiet", lambda: speaker.until - time.perf_counter() < 1, 4)
until("backup model takes over when requests run out", lambda: "backup" in " ".join(spoken).lower(), 9)
last = R[-1]
ok = "interrupted" in fake_gemini.last_text(last) and "patient butler" not in str(last["contents"][:-1]) and last["model"] != R[-2]["model"]
passed("Gemini is told about the interruption", ok)
say("Hey Jarvis, why so sluggish?")
until("backup answers when the main model is slow", lambda: "quick as ever" in " ".join(spoken).lower(), 12)
print("   delay", round(jarvis.last_delay, 2), "s when the main model takes 8 s")
stopped.set()
finish()
