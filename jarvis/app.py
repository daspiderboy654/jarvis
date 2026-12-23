"""The loop: wait for "Hey Jarvis", listen, answer, allow a follow-up."""
import math
import queue
import re
import threading
import time
import traceback
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from openwakeword.vad import VAD

from . import config, hub
from .audio import FRAME_SECONDS, DeviceLost, chime, current_devices, level, open_devices
from .brain import FILLERS, explain
from .instant import Instant
from .speech import TTS_RATE, clean_for_speech, split_sentences
from .wake import WakeWord

# Only used once the wake word detector has fired, so it can allow for near misses.
WAKE_PHRASE = re.compile(r"\b(?:(?:hey|hay|hi|he|a|ok|okay)\W+)?(?:jarvis|jarvins?|jervis|jarvi|javis|travis)\b\W*", re.I)
STOP_WORDS = {"stop", "cancel", "never mind", "nevermind", "be quiet", "quiet", "shut up", "that's all",
              "thats all", "thank you", "thanks", "thank you jarvis", "thanks jarvis"}


class Turn:
    """One reply: text comes in from Gemini, sentences go out to the speaker."""

    def __init__(self, app, asked_at):
        self.app, self.asked_at = app, asked_at
        self.cancel = threading.Event()
        self.done = threading.Event()
        self.buffer, self.spoke = "", False
        self.last_sentence, self.failed = "", False

    def feed(self, text: str):
        self.buffer += text
        sentences, self.buffer = split_sentences(self.buffer, first=not self.spoke)
        for s in sentences:
            self.spoke, self.last_sentence = True, s
            self.app.speech_queue.put((self, s))

    @property
    def wants_answer(self) -> bool:
        """Whether to keep listening without the wake word. Otherwise nearby talk gets taken as a request."""
        if self.failed or config.FOLLOW_UP == "never":
            return False
        return config.FOLLOW_UP == "always" or self.last_sentence.endswith("?")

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
        self.pool.submit(lambda: [voice.speak(text) for text in FILLERS])
        self.recent = deque(maxlen=round(1.5 / FRAME_SECONDS))      # audio just before now
        self.last_delay = None
        self.instant = Instant(self.brain.tools, self.brain.apps)
        self.user_level = 0.0               # how loud the user's "Hey Jarvis" was
        self.poke = threading.Event()       # set to start listening without the wake word
        self.paused = False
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
            reply = self.instant.answer(text) if config.INSTANT_COMMANDS else None
            if reply:
                self.brain.mention(text, reply)
                turn.feed(reply)
            else:
                self.brain.reply(text, turn.feed, turn.cancel)
        except Exception as e:
            print(f"   [problem: {type(e).__name__}: {e}]")
            turn.failed = True
            if not turn.cancel.is_set():
                turn.feed(" " + explain(e))
        finally:
            turn.finish()

    def start_turn(self, text: str, asked_at=None) -> Turn:
        turn = Turn(self, asked_at)
        threading.Thread(target=self._think, args=(text, turn), daemon=True).start()
        return turn

    # ---- listening ----
    def _frame(self) -> np.ndarray:
        frame = self.mic.read()
        self.recent.append(frame)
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
        self.user_level = math.sqrt(sum(sorted((level(f) ** 2 for f in self.recent), reverse=True)[:6]) / 6)
        return True

    def _transcribe(self, frames, woken: bool) -> str:
        audio = np.concatenate(frames).astype(np.float32) / 32768
        text = self.ears.transcribe(audio)
        if woken and (match := WAKE_PHRASE.search(text)):
            text = text[match.end():]       # also drops anything said before the wake word
        return text if re.search(r"\w", text) else ""

    def _listen(self, woken: bool, patience: float) -> tuple[str, float] | None:
        """Record until the user stops talking. Returns (text, when they stopped)."""
        self.vad.reset_states()
        frames = list(self.recent) if woken else []
        need_quiet = max(2, round(config.END_SILENCE / FRAME_SECONDS))
        speech = quiet = 0
        waited, guess = 0.0, None
        lead_in = deque(maxlen=5)
        # Someone further away, or a TV, is quieter than the person who just said "Hey Jarvis".
        too_quiet, loudness = self.user_level * 10 ** (-config.IGNORE_QUIETER_BY / 20), deque(maxlen=3)
        while True:
            frame = self._frame()
            loudness.append(level(frame))
            talking = self.vad.predict(frame, 640) > config.SPEECH_THRESHOLD and max(loudness) > too_quiet
            if not speech and not woken:        # keep just a little audio from before the first word
                lead_in.append(frame)
                if talking:
                    frames = list(lead_in)
            else:
                frames.append(frame)
            if talking:
                speech, quiet, guess = speech + 1, 0, None
            else:
                quiet += 1
                waited += FRAME_SECONDS
            if speech and quiet == need_quiet // 2:
                guess = self.pool.submit(self._transcribe, list(frames), woken)     # get a head start
            if speech and quiet >= need_quiet:
                stopped = time.perf_counter() - quiet * FRAME_SECONDS
                text = (guess or self.pool.submit(self._transcribe, list(frames), woken)).result()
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

    def converse(self):
        """Everything after the wake word, until the user goes quiet."""
        woken = True
        while True:
            self.state, self.heard, self.captions = "listening", "", []
            if woken:
                self.speaker.play(chime(660, 990))
                self.pool.submit(self._warm_up)
            heard = self._listen(woken, 6.0 if woken else config.FOLLOW_UP_WINDOW)
            if heard is None:
                break
            text, stopped = heard
            print(f"\nYou: {text}", flush=True)
            self.state, self.heard = "thinking", text
            hub.asked += 1
            if re.sub(r"[^\w' ]", "", text).strip().lower() in STOP_WORDS:
                break
            turn = self.start_turn(text, stopped)
            woken = self._wait_for(turn)
            if not woken:
                if not turn.wants_answer:
                    break
                for _ in range(4):          # skip the echo of Jarvis's last word
                    self._frame()
                self.speaker.play(chime(990))
        self.speaker.play(chime(660, 440))
        self.wake.forget()
        self.state = "idle"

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
        self.wake.forget()
        print(f"Microphone: {self.mic.name}. Speaker: {self.speaker.name}.", flush=True)

    def run(self, keep_going=lambda: True):
        while keep_going():
            try:
                if self._called():
                    self.converse()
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
