"""The loop: wait for "Hey Jarvis", listen, answer, allow a follow-up."""
import math
import queue
import re
import threading
import time
import traceback
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime

import numpy as np
from openwakeword.vad import VAD

from . import config, hub, lookup, phrases
from .audio import FRAME_SECONDS, DeviceLost, chime, current_devices, level, open_devices
from .brain import FILLERS, LOOKING, explain
from .instant import Instant
from .speech import TTS_RATE, clean_for_speech, split_sentences
from .wake import WakeWord

# Only used once the wake word detector has fired, so it can allow for near misses.
WAKE_PHRASE = re.compile(r"\b(?:(?:hey|hay|hi|he|a|ok|okay)\W+)?(?:jarvis|jarvins?|jervis|jarvi|javis|travis)\b\W*", re.I)
GOODBYE = {"stop listening", "that's all", "thats all", "that will be all", "that'll be all", "that is all", "goodbye", "bye", "goodbye jarvis",
           "bye jarvis", "that's all jarvis", "that's all for now", "we're done", "end conversation", "stop talking"}
STOP_WORDS = GOODBYE | {"stop", "cancel", "never mind", "nevermind", "be quiet", "quiet", "shut up", 
              "thank you", "thanks", "thank you jarvis", "thanks jarvis"}


# A sentence that ends like this has more to come.
UNFINISHED = re.compile(r"(?:\b(?:and|but|or|so|because|if|when|then|to|the|a|an|my|your|of|for|with|in|on|at|from|by|about|is|are|was|"
                        r"called|say|says|like|um|uh|er|erm|also|please can you|can you|could you|i want|i need)|,|\.\.\.|…|-)[\s.]*$", re.I)


def plain(text: str) -> str:
    return re.sub(r"[^\w' ]", "", text).strip().lower()


class Turn:
    """One reply: text comes in from Gemini, sentences go out to the speaker."""

    def __init__(self, app, asked_at, text="", go=True):
        self.app, self.asked_at, self.text = app, asked_at, text
        self.about = ""                     # something the AI should know about this turn
        self.go = threading.Event()         # until this is set he only thinks: nothing is said or done
        if go:
            self.go.set()
        self.cancel = threading.Event()
        self.done = threading.Event()
        self.buffer, self.spoke = "", False
        self.last_sentence, self.failed = "", False
        self.chatting = False               # he has greeted the user and wants to hear back

    def feed(self, text: str):
        self.buffer += text
        sentences, self.buffer = split_sentences(self.buffer, first=not self.spoke)
        for s in sentences:
            self.spoke, self.last_sentence = True, s
            self.app.speech_queue.put((self, s))

    @property
    def wants_answer(self) -> bool:
        """Whether to keep listening without the wake word. Otherwise nearby talk gets taken as a request."""
        if self.failed:
            return False
        if hub.hands_free:
            return True
        return config.FOLLOW_UP != "never" and (config.FOLLOW_UP == "always" or self.chatting or self.last_sentence.endswith("?"))

    def finish(self):
        if self.buffer.strip():
            self.last_sentence = self.buffer.strip()
            self.app.speech_queue.put((self, self.buffer))
        self.buffer = ""
        self.app.speech_queue.put((self, None))


class Jarvis:
    def __init__(self, mic, speaker, ears, voice, brain_factory):
        self.mic, self.speaker, self.ears, self.voice = mic, speaker, ears, voice
        self.speech_queue: queue.Queue = queue.Queue()
        self.announcements: queue.Queue = queue.Queue()
        self.brain = brain_factory(self.remind)
        self.wake = WakeWord()
        self.vad = VAD()
        self.pool = ThreadPoolExecutor(2)
        self.pool.submit(lambda: [voice.speak(text) for text in FILLERS + LOOKING + [line for part in {phrases.period(), "morning"} for line in phrases.HELLOS[part]]])
        self.recent = deque(maxlen=round(2.5 / FRAME_SECONDS))      # audio just before now
        self.past = deque(maxlen=round(4.5 / FRAME_SECONDS))        # more of it, for the user's own phrases
        self.last_delay = None
        self.early: Turn | None = None      # an answer begun before the user had certainly finished
        self.instant = Instant(self.brain.tools, self.brain.apps)
        self.user_level = 0.0               # how loud the user's "Hey Jarvis" was
        self.poke = threading.Event()       # set to start listening without the wake word
        self.paused = False
        self.checking: Future | None = None     # whether that was one of the user's own phrases
        self.since_name = 0                 # frames since something like his name was heard, or 0
        self.gone_quiet = 0
        self.due: deque[str] = deque()      # phrases whose time has come
        self.chat_left = 0                  # answers left in the quick chat after a phrase
        self.next_due_check = 0.0
        self.devices = None                 # Windows' default mic and speaker when they were opened
        self.next_device_check = 0.0
        # For the window to show
        self.state = "idle"                 # idle, listening, thinking, speaking or no_mic
        self.heard = ""
        self.captions: list[tuple[float, str]] = []     # (when it is spoken, sentence)
        self.talking_until = 0.0
        threading.Thread(target=self._speech_worker, daemon=True).start()

    def remind(self, text: str):
        """A timer or reminder is due: say it here, and send it to the phone if one is connected."""
        self.announcements.put(text)
        if hub.phone:
            hub.phone.remind(text, config.PHONE_REMINDERS_IN_HIS_VOICE)

    # ---- speaking ----
    def _speech_worker(self):
        while True:
            turn, text = self.speech_queue.get()
            try:
                if text is None:
                    turn.done.set()
                elif not turn.cancel.is_set() and (text := clean_for_speech(text)):
                    audio = self.voice.speak(text)
                    while not turn.go.wait(0.02) and not turn.cancel.is_set():
                        pass
                    if turn.cancel.is_set():
                        continue
                    starts = max(time.perf_counter(), self.talking_until)
                    self.talking_until = starts + len(audio) / TTS_RATE
                    self.captions.append((starts, text))
                    self.speaker.play(audio)
                    self.state = "speaking"
                    delay = ""
                    if turn.asked_at:
                        self.last_delay, turn.asked_at = time.perf_counter() - turn.asked_at, None
                        delay = f"   ({self.last_delay:.2f}s after you stopped talking)"
                    print(f"Jarvis: {text}{delay}", flush=True)
            except Exception:
                traceback.print_exc()       # one bad sentence must not silence Jarvis for good

    def _think(self, text: str, turn: Turn):
        try:
            reply = self.instant.answer(text) if config.INSTANT_COMMANDS and turn.go.is_set() else None
            if reply:
                self.brain.mention(text, reply)
                turn.feed(reply)
            else:
                self.brain.reply(text, turn.feed, turn.cancel, turn.about, go=turn.go)
        except Exception as e:
            if not turn.cancel.is_set():
                print(f"   [problem: {type(e).__name__}: {e}]")
            turn.failed = True
            if not turn.cancel.is_set():
                turn.feed(" " + explain(e))
        finally:
            turn.finish()

    def carry_out(self, entry: dict, say, cancel: threading.Event, about: str = "") -> bool:
        """One of the user's phrases: open its apps, and greet them if they like a chat. Returns whether a chat has begun."""
        first = phrases.first_words(entry)
        say(first + "\n")
        opened, failed = phrases.open_all(entry, self.brain.tools)
        print(f"   [phrase {entry['say']!r}: opened {opened}{f', could not open {failed}' if failed else ''}]", flush=True)
        problem = f"I couldn't find {' or '.join(failed)}, though." if failed else ""
        empty = not entry["open"] and not entry["also"]
        if not entry["chat"] and not entry["also"] and not empty:
            say(problem)
            self.brain.mention(entry["say"], f"{first} {problem}")
            return False
        facts = [about, f'"{entry["say"]}" is a phrase of the user\'s own. You have already said "{first}"',
                 f"and this PC has just opened {', '.join(opened)}, so do neither again." if opened else "so don't greet them again."]
        if problem:
            facts.append(f"Tell them this: {problem}")
        if entry["also"]:
            facts.append(f"Now do this for them with your tools: {entry['also']}.")
        if empty:
            problem = f"I don't know what to open for that yet. Say: make the words {entry['say']} open the apps, and then their names."
            facts.append("They haven't chosen what it opens yet. Say one short, warm line that suits the phrase and the time of day, then ask which "
                         "apps or websites it should open. When they tell you, save them with save_phrase, open them, and say it is ready.")
        elif entry["chat"]:
            facts += [self._today(), "Say one short, warm, dryly witty line that suits the phrase and the time of day, then ask how they are. "
                      "Mention the weather or a plan only if it is worth it. Two short sentences in all, ending with that question."]
        said = []
        try:
            self.brain.reply(entry["say"], lambda text: (said.append(text), say(text)), cancel, " ".join(filter(None, facts)),
                             names=None if entry["also"] else {"save_phrase", "open_app"} if empty else set())
        except Exception as e:
            print(f"   [problem: {type(e).__name__}: {e}]", flush=True)
        if not "".join(said).strip() and not cancel.is_set():       # no internet, or no requests left: he can still say hello
            now = datetime.now()
            say(f"{problem} It's {now:%I:%M %p}".replace(" 0", " ").strip() + f" on {now:%A}. " + ("How are you today?" if entry["chat"] and not empty else ""))
        return entry["chat"] or empty

    def _today(self) -> str:
        """The weather and plans, if they can be had at once."""
        facts = [hub.planner.describe(datetime.now())]
        try:
            if sky := self.pool.submit(lookup.home_weather).result(timeout=1.0):
                facts.append(f"At home it is {sky['temperature']} degrees and {sky['sky']}, with a high of {sky['high']}.")
        except Exception:
            pass
        return " ".join(facts)

    def _think_phrase(self, entry: dict, turn: Turn):
        try:
            turn.chatting = self.carry_out(entry, turn.feed, turn.cancel)
            self.chat_left = 2 if turn.chatting and entry["open"] else 0
        except Exception:
            traceback.print_exc()
            turn.failed = True
        finally:
            turn.finish()

    def _about_chat(self) -> str:
        """Keeps the chat after a phrase to a few lines."""
        if not self.chat_left:
            return ""
        self.chat_left -= 1
        return ("This is a quick chat after their phrase. If they ask for something, just do it. Otherwise react to what they said in one or two short sentences, "
                + ("and you may ask one more thing." if self.chat_left else "then leave them to it: no question this time."))

    def start_turn(self, text: str, asked_at=None, go=True) -> Turn:
        turn = Turn(self, asked_at, text, go)
        if entry := phrases.pick(text):
            threading.Thread(target=self._think_phrase, args=(entry, turn), daemon=True).start()
            return turn
        turn.about = self._about_chat()
        threading.Thread(target=self._think, args=(text, turn), daemon=True).start()
        return turn

    def _begin_early(self, text: str):
        """Get a head start on what the user seems to have said, unless it is quicker done on this PC or has more to come."""
        if (config.HEAD_START and text and len(plain(text).split()) > 1 and not UNFINISHED.search(text) and plain(text) not in STOP_WORDS
                and not phrases.half_taught(text)
                and not self.chat_left and not phrases.find(text)
                and not (config.INSTANT_COMMANDS and self.instant.might_answer(text))):
            self.early = self.start_turn(text, go=False)

    def _withdraw_early(self):
        if self.early:
            self.early.cancel.set()
            self.early = None

    def _answer(self, text: str, stopped: float) -> Turn:
        turn, self.early = self.early, None
        if turn and plain(turn.text) == plain(text):     # the head start was right
            turn.asked_at = stopped
            turn.go.set()
            return turn
        if turn:
            turn.cancel.set()
        return self.start_turn(text, stopped)

    # ---- listening ----
    def _frame(self) -> np.ndarray:
        frame = self.mic.read()
        self.recent.append(frame)
        self.past.append(frame)
        return frame

    def _called(self) -> bool:
        """Whether the user just said the wake word, or clicked the icon."""
        frame = self._frame()
        if self.poke.is_set():
            self.poke.clear()
            self.user_level = 0.0       # nothing to compare voices with yet
            return True
        if self.paused or not self.wake.heard(frame):
            return False
        self.user_level = self._loudness()
        return True

    def _transcribe(self, frames, woken: bool, hint: Future | None = None) -> str:
        """What was said. If hint is given, a rough version goes there first."""
        audio = np.concatenate(frames).astype(np.float32) / 32768
        if hint:
            try:
                hint.set_result(self._request_in(self.ears.glance(audio), woken))
            except Exception:
                hint.set_result("")
        return self._request_in(self.ears.transcribe(audio), woken)

    @staticmethod
    def _request_in(text: str, woken: bool) -> str:
        if woken:
            phrase, more = phrases.called(text)
            if phrase:
                return f"{phrase}, {more}" if re.search(r"\w", more) else phrase
        elif phrase := phrases.find(text):
            return phrase
        if woken and (match := WAKE_PHRASE.search(text)):
            text = text[match.end():]       # also drops anything said before the wake word
        return text if re.search(r"\w", text) else ""

    def _phrase_in(self, frames) -> str | None:
        """The user's own phrase, if they just said one with his name."""
        try:
            phrase, more = phrases.called(self.ears.transcribe(np.concatenate(frames).astype(np.float32) / 32768))
        except Exception:
            traceback.print_exc()
            return None
        return phrase if phrase and not more else None

    def _phrase_called(self) -> str | None:
        """Notices "Wakey wakey, Jarvis" without "Hey Jarvis". The wake word model stirs a little at his name; only then is it looked into."""
        if self.paused:
            self.since_name = 0
        elif self.checking:
            if self.checking.done():
                checked, self.checking = self.checking, None
                return checked.result()
        elif self.since_name:           # let them finish: it may be "Jarvis, wakey wakey"
            self.since_name += 1
            self.gone_quiet = 0 if self.vad.predict(self.past[-1], 640) > config.SPEECH_THRESHOLD else self.gone_quiet + 1
            if self.gone_quiet >= 4 or self.since_name > 25:
                self.since_name = 0
                self.checking = self.pool.submit(self._phrase_in, list(self.past))
        elif self.wake.score > config.PHRASE_THRESHOLD and phrases.names():
            self.vad.reset_states()
            self.user_level = self._loudness()
            self.since_name, self.gone_quiet = 1, 0
        return None

    def _loudness(self) -> float:
        """How loud the user just was."""
        return math.sqrt(sum(sorted((level(f) ** 2 for f in self.recent), reverse=True)[:6]) / 6)

    def _listen(self, woken: bool, patience: float) -> tuple[str, float] | None:
        """Record until the user stops talking. Returns (text, when they stopped)."""
        self.vad.reset_states()
        frames = list(self.recent) if woken else []
        need_quiet = max(2, round(config.END_SILENCE / FRAME_SECONDS))
        guess_after = min(3, need_quiet // 2) if self.ears.quick else need_quiet // 2
        speech = quiet = started = 0
        waited, guess, hint = 0.0, None, None
        lead_in = deque(maxlen=5)
        phrase, spoken, since = None, 0, 0          # was it "Wakey wakey, Jarvis", rather than "Hey Jarvis"?
        # Someone further away, or a TV, is quieter than the person who just said "Hey Jarvis".
        too_quiet, loudness = self.user_level * 10 ** (-config.IGNORE_QUIETER_BY / 20), deque(maxlen=3)
        while True:
            frame = self._frame()
            since += 1
            if woken and not phrase and since > 2 and quiet > 1 and speech < 7 and phrases.names():     # they stopped at his name
                phrase, spoken = self.pool.submit(self._phrase_in, list(self.past)), speech
            if phrase and phrase.done() and speech == spoken and (name := phrase.result()):
                return name, time.perf_counter() - quiet * FRAME_SECONDS
            loudness.append(level(frame))
            talking = self.vad.predict(frame, 640) > config.SPEECH_THRESHOLD and max(loudness) > too_quiet
            if not speech and not woken:        # keep just a little audio from before the first word
                lead_in.append(frame)
                if talking:
                    frames = list(lead_in)
            else:
                frames.append(frame)
            if talking:
                speech, quiet, guess, hint = speech + 1, 0, None, None
                self._withdraw_early()          # he hadn't finished after all
            else:
                quiet += 1
                waited += FRAME_SECONDS
            if speech and quiet == guess_after:
                hint = Future() if self.ears.quick else None
                guess = self.pool.submit(self._transcribe, list(frames), woken, hint)     # get a head start
                hint = hint or guess
            if hint and hint.done() and started < 3:
                started, words, hint = started + 1, hint.result(), None
                self._begin_early(words)
            if speech and quiet >= need_quiet:
                stopped = time.perf_counter() - quiet * FRAME_SECONDS
                guess = guess or self.pool.submit(self._transcribe, list(frames), woken)
                text = guess.result()
                if text and (UNFINISHED.search(text) or phrases.half_taught(text)) and quiet < config.UNFINISHED_SILENCE / FRAME_SECONDS:
                    continue
                if text:
                    return text, stopped
                speech = quiet = 0              # only a noise, or just "Hey Jarvis" so far
                if not woken:
                    frames = []
            if speech and len(frames) * FRAME_SECONDS > config.LONGEST_REQUEST:
                text = self.pool.submit(self._transcribe, list(frames), woken).result()
                return (text, time.perf_counter()) if text else None
            if not speech and waited > patience:
                return None

    def _wait_for(self, turn: Turn) -> bool:
        """Let Jarvis talk. True if the user cut in with the wake word."""
        self.wake.forget()
        while not turn.done.is_set() or self.speaker.busy:
            if self._called():
                turn.cancel.set()
                self.speaker.stop()
                self.captions, self.talking_until = [], 0.0
                return True
        return False

    def _announce(self, text: str) -> bool:
        turn = Turn(self, None)
        self.captions = []
        self.speaker.play(chime(880, 660, 880))
        turn.feed(text)
        turn.finish()
        return self._wait_for(turn)

    def _warm_up(self):
        """Reopen the connection while the user is still talking."""
        try:
            self.brain.check()
        except Exception:
            pass    # the real request will report the problem

    def converse(self, phrase: str | None = None):
        """Everything after the wake word, until the user goes quiet. phrase: something already said, instead of the wake word."""
        hub.hands_free, self.chat_left, self.checking, self.since_name = False, 0, None, 0
        try:
            self._converse(phrase)
        finally:
            hub.hands_free, self.chat_left = False, 0
            self._withdraw_early()          # or it would wait for ever, for instance if the microphone was unplugged
        self.speaker.play(chime(660, 440))
        self.wake.forget()
        self.state = "idle"

    def _converse(self, phrase: str | None):
        woken = not phrase
        while True:
            self.state, self.heard, self.captions = "listening", "", []
            if phrase:
                self.pool.submit(self._warm_up)
            elif woken:
                self.speaker.play(chime(660, 990))
                self.pool.submit(self._warm_up)
            if phrase:
                heard, phrase = (phrase, None), None
            else:
                heard = self._listen(woken, 6.0 if woken else config.HANDS_FREE_WINDOW if hub.hands_free else config.FOLLOW_UP_WINDOW)
            if heard is None:
                break
            text, stopped = heard
            print(f"\nYou: {text}", flush=True)
            self.state, self.heard = "thinking", text
            hub.asked += 1
            if plain(text) in (GOODBYE if hub.hands_free else STOP_WORDS) and not phrases.pick(text):
                break
            turn = self._answer(text, stopped)
            woken = self._wait_for(turn)
            if not woken:
                if not turn.wants_answer:
                    break
                for _ in range(4):          # skip the echo of Jarvis's last word
                    self._frame()
                self.speaker.play(chime(990))

    def _phrase_due(self) -> str | None:
        """A phrase the user wants carried out by itself at this time."""
        if not self.paused and time.time() > self.next_due_check:
            self.next_due_check = time.time() + 15
            self.due.extend(entry["say"] for entry in phrases.due(datetime.now()))
        return self.due.popleft() if self.due else None

    def _check_devices(self):
        """Switch over when headphones or a different mic are plugged in."""
        if self.devices and time.time() > self.next_device_check:
            self.next_device_check = time.time() + 3
            if current_devices() != self.devices:
                raise DeviceLost("the default microphone or speaker changed")

    def _reconnect(self):
        self.state = "no_mic"
        while True:
            try:
                self.mic, self.speaker = open_devices((self.mic, self.speaker))
                self.devices = current_devices()
                break
            except (DeviceLost, OSError):
                time.sleep(2)
        self.state = "idle"
        self.recent.clear()
        self.past.clear()
        self.wake.forget()
        print(f"Microphone: {self.mic.name}. Speaker: {self.speaker.name}.", flush=True)

    def run(self, keep_going=lambda: True):
        while keep_going():
            try:
                if self._called():
                    self.converse()
                elif phrase := self._phrase_called() or self._phrase_due():
                    self.converse(phrase)
                self._check_devices()
                try:
                    text = self.announcements.get_nowait()
                except queue.Empty:
                    continue
                self.heard = ""
                cut_in = self._announce(text)
                self.state = "idle"
                if cut_in:
                    self.converse()
            except DeviceLost as e:
                print(f"   [{e}; reconnecting]", flush=True)
                self._reconnect()
            except Exception:
                traceback.print_exc()       # keep going: he is meant to be always there
                self.state = "idle"
                time.sleep(0.5)
