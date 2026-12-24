"""Jarvis on the user's phone, through a Telegram bot of their own: texts and voice messages both ways.

Only one Telegram account is ever answered: the one that sent the code shown on this PC."""
import http.client
import io
import json
import re
import secrets
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from email.utils import parsedate_to_datetime

import keyring
import numpy as np

from . import config, hub, phrases, startup
from .toolkit import tool

API = "https://api.telegram.org"
PLACE = ("Jarvis", "telegram-bot-token")
CODE_LASTS = 10 * 60        # seconds
TOO_OLD = 2 * 60            # a command sent while the PC was off must not suddenly run hours later
FROM_PHONE = ("This was sent from the user's phone over Telegram. They may not be near the PC, and will read your answer, "
              "not hear it.")
HELP = """Text and talk to Jarvis from your phone, using a free Telegram bot:

  1. In Telegram, search for @BotFather (with the blue tick) and press Start.
  2. Send /newbot, then choose a name, and a username that ends in "bot".
  3. BotFather replies with a token. Copy it and paste it here.

Keep the token private. It stays hidden here and is kept in Windows Credential Manager."""


clock_ahead = 0.0           # how far this PC's clock is ahead of Telegram's, in seconds


class TelegramError(RuntimeError):
    def __init__(self, status: int, text: str):
        super().__init__(f"Telegram said {status}: {text}")
        self.status = status


def _open(asked: urllib.request.Request, wait: float, tries: int):
    """Try again if the connection fails before Telegram has the whole message. Later than that, it could arrive twice."""
    for left in reversed(range(tries)):
        try:
            return urllib.request.urlopen(asked, timeout=wait)
        except urllib.error.URLError as e:
            if isinstance(e, urllib.error.HTTPError) or not left:
                raise
            time.sleep(tries - left)


def request(token: str, method: str, files: dict | None = None, wait: float = 20, **fields):
    """Call Telegram. files: field name -> (file name, bytes). Errors never include the token."""
    global clock_ahead
    if not re.fullmatch(r"\d+:[\w-]+", token):
        raise TelegramError(404, "that is not a bot token")
    if files:
        mark = uuid.uuid4().hex
        body = b"".join(f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
        for k, (name, data) in files.items():
            body += (f'--{mark}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\n'
                     f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + b"\r\n"
        body, kind = body + f"--{mark}--\r\n".encode(), f"multipart/form-data; boundary={mark}"
    else:
        body, kind = json.dumps(fields).encode(), "application/json"
    try:
        asked = urllib.request.Request(f"{API}/bot{token}/{method}", body, {"Content-Type": kind})
        with _open(asked, wait, tries=1 if method == "getUpdates" else 3) as answer:
            if date := answer.headers["Date"]:
                clock_ahead = time.time() - parsedate_to_datetime(date).timestamp()
            return json.load(answer)["result"]
    except urllib.error.HTTPError as e:
        try:
            text = json.load(e).get("description", "")
        except ValueError:
            text = ""
        raise TelegramError(e.code, text) from None
    except (ValueError, http.client.HTTPException) as e:
        raise OSError(f"Telegram's answer was cut short ({type(e).__name__})") from None


def to_voice_message(audio: np.ndarray, rate: int) -> bytes:
    import av
    data = io.BytesIO()
    with av.open(data, "w", format="ogg") as file:
        stream = file.add_stream("libopus", rate=48000, layout="mono")
        stream.bit_rate = 40000
        frame = av.AudioFrame.from_ndarray((audio.clip(-1, 1) * 32767).astype(np.int16)[None], format="s16", layout="mono")
        frame.sample_rate = rate
        for part in av.AudioResampler("s16", "mono", 48000).resample(frame):
            file.mux(stream.encode(part))
        file.mux(stream.encode(None))
    return data.getvalue()


def from_voice_message(data: bytes) -> np.ndarray:
    """Mono float32 at 16 kHz, for the speech recogniser."""
    import av
    shrink, parts = av.AudioResampler("s16", "mono", 16000), []
    with av.open(io.BytesIO(data)) as file:
        for frame in file.decode(audio=0):
            parts += [part.to_ndarray()[0] for part in shrink.resample(frame)]
    parts += [part.to_ndarray()[0] for part in shrink.resample(None)]
    return np.concatenate(parts).astype(np.float32) / 32768


class Phone:
    def __init__(self, jarvis):
        self.jarvis = jarvis
        self.token = keyring.get_password(*PLACE)
        self.owner = startup.load("telegram_owner", None)
        self.code, self.code_ends, self.wrong = None, 0.0, 0
        self.on_paired = lambda: None
        self.session = 0        # goes up when the bot changes, which ends the old thread
        if self.token and self.owner:
            self._listen()

    @property
    def linked(self) -> bool:
        return bool(self.token and self.owner)

    # ---- connecting ----
    def begin(self, token: str) -> tuple[str, str]:
        """Check a new bot's token and wait for its owner. Returns (bot username, code to send it)."""
        username = request(token, "getMe")["username"]
        request(token, "deleteWebhook")         # otherwise messages can't be fetched
        self.disconnect()
        self.token = token
        keyring.set_password(*PLACE, token)
        self.code, self.code_ends, self.wrong = secrets.token_hex(4), time.time() + CODE_LASTS, 0
        self._listen()
        return username, self.code

    def disconnect(self):
        self.session += 1
        self.token = self.owner = self.code = None
        startup.save("telegram_owner", None)
        try:
            keyring.delete_password(*PLACE)
        except keyring.errors.PasswordDeleteError:
            pass        # there wasn't one

    def _pair(self, sender: int, text: str):
        if not self.code or time.time() > self.code_ends:
            self.code = None
            return
        if not secrets.compare_digest(text.removeprefix("/start").strip().lower().encode(), self.code.encode()):
            if text.strip() != "/start":        # pressing Start is not a guess
                self.wrong += 1
            if self.wrong >= 5:
                self.code = None
                print("   [phone: too many wrong codes, so that code is cancelled]", flush=True)
            return
        self.owner, self.code = sender, None
        startup.save("telegram_owner", sender)
        self._send("At your service, sir. Text me, or hold the microphone to talk.")
        self.on_paired()

    # ---- sending ----
    def _send(self, text: str, voice: bool = False):
        """Send now, or raise."""
        text = text.strip()
        if voice:
            spoken = self.say(text)
            if spoken is not None:
                caption = {"caption": text} if len(text) <= 1000 else {}
                request(self.token, "sendVoice", {"voice": ("jarvis.ogg", spoken)}, wait=60, chat_id=self.owner, **caption)
                if caption:
                    return
        for i in range(0, len(text), 4000):
            request(self.token, "sendMessage", chat_id=self.owner, text=text[i:i + 4000])

    def say(self, text: str) -> bytes | None:
        from .speech import TTS_RATE, clean_for_speech, split_sentences
        sentences, rest = split_sentences(text + "\n")
        gap = np.zeros(TTS_RATE // 5, np.float32)
        parts = [x for s in map(clean_for_speech, [*sentences, rest]) if s for x in (self.jarvis.voice.speak(s), gap)]
        return to_voice_message(np.concatenate(parts), TTS_RATE) if parts else None

    def remind(self, text: str, voice: bool = False):
        """Send something in the background, trying again if the internet drops."""
        def work():
            for pause in (5, 30, 120, 0):
                try:
                    return self._send(text, voice)
                except (OSError, TelegramError) as e:
                    print(f"   [phone: {e}]", flush=True)
                    time.sleep(pause)
        if self.linked:
            threading.Thread(target=work, daemon=True).start()

    def send_screenshot(self):
        from .desktop import screen_jpeg
        request(self.token, "sendPhoto", {"photo": ("screen.jpg", screen_jpeg())}, wait=60, chat_id=self.owner)

    # ---- receiving ----
    def _listen(self):
        self.session += 1
        threading.Thread(target=self._work, args=(self.session, self.token), daemon=True).start()

    def _work(self, session: int, token: str):
        after, pause = 0, 2
        while session == self.session:
            try:
                updates = request(token, "getUpdates", wait=45, offset=after, timeout=30, allowed_updates=["message"])
                pause = 2
            except (OSError, TelegramError) as e:
                if session != self.session:
                    return
                if isinstance(e, TelegramError) and e.status in (401, 404):
                    print("   [phone: Telegram no longer accepts this bot's token. Connect the phone again.]", flush=True)
                    return
                if pause == 16:     # said once, not every minute while the internet is off
                    print(f"   [phone: {e}]", flush=True)
                time.sleep(pause)
                pause = min(60, pause * 2)
                continue
            missed = []
            for update in updates:
                after = update["update_id"] + 1
                if session != self.session:
                    return
                try:
                    self._handle(update.get("message") or {}, missed)
                except Exception:
                    traceback.print_exc()
                    if self.owner:
                        self.remind("Something went wrong with that one, sir. The log on the PC has the details.")
            if missed:
                try:
                    self._send("I was offline when you sent this, sir, so I haven't acted on it:\n\n" + "\n".join(missed)
                               + "\n\nSend it again if you still need it.")
                except (OSError, TelegramError) as e:
                    print(f"   [phone: {e}]", flush=True)

    def _handle(self, message: dict, missed: list[str]):
        sender, text = message.get("from", {}).get("id"), message.get("text", "")
        if not sender or message.get("chat", {}).get("type") != "private":
            return
        if not self.owner:
            return self._pair(sender, text)
        if sender != self.owner:
            return      # strangers can find the bot, so they get no answer at all
        voice = message.get("voice")
        if time.time() - clock_ahead - message["date"] > TOO_OLD:
            missed.append(f"- {text or 'a voice message' if text or voice else 'a message'}")
            return
        if text.startswith("/start"):
            return self._send("At your service, sir. Text me, or hold the microphone to talk.")
        request(self.token, "sendChatAction", chat_id=self.owner, action="record_voice" if voice else "typing")
        if voice:
            text = self._hear(voice)
            if not text:
                return self._send("I couldn't make that out, sir. Could you say it again?")
        if not text:
            return self._send("I can only take texts and voice messages, sir.")
        print(f"\nYou, by phone: {text}", flush=True)
        reply = self._answer(text)
        print(f"Jarvis, by phone: {reply}", flush=True)
        if voice:
            self._send(f"\N{SPEAKING HEAD IN SILHOUETTE} {text}")       # so a mishearing is easy to spot
        self._send(reply, voice=bool(voice))

    def _hear(self, voice: dict) -> str:
        if voice.get("duration", 0) > 180:
            return ""
        path = request(self.token, "getFile", file_id=voice["file_id"])["file_path"]
        try:
            with urllib.request.urlopen(f"{API}/file/bot{self.token}/{path}", timeout=30) as file:
                data = file.read(20 * 2**20)
        except (OSError, http.client.HTTPException) as e:
            raise OSError(f"the voice message could not be fetched ({type(e).__name__})") from None
        return self.jarvis.ears.transcribe(from_voice_message(data)).strip()

    def _answer(self, text: str) -> str:
        from .brain import FILLERS, LOOKING, explain
        hub.asked += 1
        said = []
        try:
            if entry := phrases.pick(phrases.find(text) or ""):
                self.jarvis.carry_out(entry, said.append, threading.Event(), FROM_PHONE)
                return "\n".join(line.strip() for line in "".join(said).splitlines() if line.strip())
            if config.INSTANT_COMMANDS and (reply := self.jarvis.instant.answer(text)):
                self.jarvis.brain.mention(text, reply)
                return reply
            self.jarvis.brain.reply(text, said.append, threading.Event(), FROM_PHONE)
        except Exception as e:
            print(f"   [problem: {type(e).__name__}: {e}]", flush=True)
            said.append("\n" + explain(e))
        lines = [line.strip() for line in "".join(said).splitlines() if line.strip()]
        if len(lines) > 1 and lines[0] in FILLERS + LOOKING:      # "On it, sir" is for filling a silence
            lines = lines[1:]
        return "\n".join(lines) or "Done, sir."


NOT_LINKED = 'FAILED: no phone is connected. The user can right-click your icon by the clock and choose "Connect my phone".'


@tool
def message_phone(text: str, as_voice: bool = False) -> str:
    """Send a message to the user's own phone now. It can't reach anyone else. For later, use set_timer or
    add_to_calendar: those reach the phone by themselves. Not for answering a message that came from the phone.

    Args:
        text: The message, addressed to the user.
        as_voice: true to send it in your own voice.
    """
    if not (hub.phone and hub.phone.linked):
        return NOT_LINKED
    hub.phone._send(text, as_voice)
    return "Sent to the user's phone."


@tool
def send_screenshot_to_phone() -> str:
    """Send a picture of the PC's main screen to the user's own phone. Only when they ask for it."""
    if not (hub.phone and hub.phone.linked):
        return NOT_LINKED
    hub.phone.send_screenshot()
    return f"Sent, taken at {datetime.now():%H:%M}."


PHONE_TOOLS = [message_phone, send_screenshot_to_phone]
