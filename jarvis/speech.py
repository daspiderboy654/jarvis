"""Local speech models: speech to text (Whisper) and text to speech (Kokoro)."""
import glob
import os
import re
import sys
import threading

import numpy as np
import onnxruntime as ort
from scipy.signal import butter, sosfilt

from . import config, messages, phrases

ort.set_default_logger_severity(3)
TTS_RATE = 24000
VOICE_FILE = config.HOME / "voice.txt"
_LOW_CUT = butter(2, 95, "highpass", fs=TTS_RATE, output="sos")
_PRESENCE = butter(1, [2200, 5200], "bandpass", fs=TTS_RATE, output="sos")


def _providers():
    if has_gpu() and "CUDAExecutionProvider" in ort.get_available_providers():
        cuda = {"cudnn_conv_algo_search": "HEURISTIC", "arena_extend_strategy": "kSameAsRequested"}
        return [("CUDAExecutionProvider", cuda), "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


def _load_cuda():
    """Make the CUDA libraries installed next to Python findable for both speech models."""
    for folder in glob.glob(os.path.join(sys.prefix, "Lib", "site-packages", "nvidia", "*", "bin")):
        os.add_dll_directory(folder)
        os.environ["PATH"] = folder + os.pathsep + os.environ["PATH"]
    ort.preload_dlls(directory="")


_load_cuda()


def has_gpu() -> bool:
    import ctranslate2
    return ctranslate2.get_cuda_device_count() > 0


class Ears:
    """Whisper large-v3-turbo, or the small model without an NVIDIA card (the large one would take 7 seconds)."""

    def __init__(self):
        import ctranslate2
        from faster_whisper import WhisperModel
        gpu = self.quick = has_gpu()
        kinds = ctranslate2.get_supported_compute_types("cuda") if gpu else set()
        folders = [config.MODELS / name for name in (("whisper", "whisper-small") if gpu else ("whisper-small", "whisper"))]
        folder = next((f for f in folders if (f / "model.bin").exists()), folders[0])
        self.model = WhisperModel(str(folder), device="cuda" if gpu else "cpu",
                                  compute_type="int8_float16" if "int8_float16" in kinds else "int8")
        # Showing it a few example commands and names makes it much better at hearing them. Keep this short:
        # listing every app on the PC made it worse.
        extra = f" {', '.join(config.EXTRA_WORDS)}." if config.EXTRA_WORDS else ""
        self.examples = ("Hey Jarvis, open WhatsApp Web in Brave. Play a song on YouTube. "
                         f"Open Insta, Spotify, Discord, CapCut, Roblox Studio, Google Chrome.{extra}")
        self.lock = threading.Lock()        # the phone link uses it too
        self.window, encode = None, self.model.encode
        self.model.encode = lambda features: encode(features if self.window is None else features[..., :self.window])
        self.transcribe(np.zeros(16000, dtype=np.float32))      # warm up the GPU

    @property
    def hint(self) -> str:
        return "".join(f"{name.capitalize()}, Jarvis. " for name in phrases.names()[:3]) + (
            f"Send it to {', '.join(friends)}. " if (friends := messages.names()) else "") + self.examples

    def transcribe(self, audio: np.ndarray) -> str:
        """audio: mono float32 at 16 kHz."""
        with self.lock:
            segments, _ = self.model.transcribe(
                audio, language=config.LANGUAGE, beam_size=5, temperature=0, initial_prompt=self.hint,
                condition_on_previous_text=False, without_timestamps=True)
            return " ".join(s.text.strip() for s in segments if s.avg_logprob > self._needed(s.text))

    def glance(self, audio: np.ndarray) -> str:
        """A rough version several times sooner, for a head start only. Whisper always works on 30 seconds, mostly silence;
        this skips most of that, which can make it repeat itself or mishear. Never act on it without checking."""
        with self.lock:
            self.window = max(300, min(3000, round((len(audio) / 16000 + 2) * 50) * 2))
            try:
                segments, _ = self.model.transcribe(
                    audio, language=config.LANGUAGE, beam_size=1, temperature=0, initial_prompt=self.hint,
                    condition_on_previous_text=False, without_timestamps=True, max_new_tokens=8 + round(len(audio) / 16000 * 5))
                return without_repeats(" ".join(s.text.strip() for s in segments if s.avg_logprob > self._needed(s.text)))
            finally:
                self.window = None

    def _needed(self, text: str) -> float:
        """How confident it must be. Given only noise, Whisper repeats its examples or says "thank you",
        at about -0.6. Real speech scores above -0.35."""
        words = text.strip(" .,!?").lower()
        return -0.45 if words in self.hint.lower() or words == "thank you" else -0.8


def without_repeats(text: str) -> str:
    """"Open Spotify. Open Spotify. Open" becomes "Open Spotify."."""
    words = text.split()
    plain = [re.sub(r"\W", "", w).lower() for w in words]
    for size in range(1, len(words) // 2 + 1):
        if all(w == plain[i % size] for i, w in enumerate(plain[:-1])):      # the last word may be cut off
            return " ".join(words[:size])
    return text


class Voice:
    def __init__(self):
        from kokoro_onnx import Kokoro
        session = ort.InferenceSession(str(config.MODELS / "kokoro-v1.0.onnx"), providers=_providers())
        self.provider = session.get_providers()[0]
        self.lock, self.ready = threading.Lock(), {}      # short things he says often, kept so they start at once
        self.kokoro = Kokoro.from_session(session, str(config.MODELS / "voices-v1.0.bin"))
        self.styles = {
            name: sum(self.kokoro.get_voice_style(v) * share for v, share in blend.items())
            for name, (blend, _, _) in config.VOICES.items()}
        saved = VOICE_FILE.read_text(encoding="utf-8").strip() if VOICE_FILE.exists() else ""
        self.name = saved if saved in self.styles else config.DEFAULT_VOICE
        for text in ("Yes?", "At your service, sir.", "Good evening. All systems are online and ready when you are."):
            self.speak(text)

    def speak(self, text: str) -> np.ndarray:
        """Returns mono float32 at 24 kHz."""
        if (self.name, text) in self.ready:
            return self.ready[self.name, text]
        _, speed, effect = config.VOICES[self.name]
        with self.lock:
            audio, _ = self.kokoro.create(text, voice=self.styles[self.name], speed=speed, lang="en-gb")
        audio = audio.astype(np.float32)
        audio = in_the_room(audio) if effect else audio
        if len(text) < 40 and len(self.ready) < 200:
            self.ready[self.name, text] = audio
        return audio

    def choose(self, name: str):
        self.name = name
        VOICE_FILE.write_text(name, encoding="utf-8")


def in_the_room(audio: np.ndarray) -> np.ndarray:
    """A light polish: less boom, clearer consonants, and faint early echoes like a ceiling speaker."""
    audio = sosfilt(_LOW_CUT, audio)
    audio = audio + 0.35 * sosfilt(_PRESENCE, audio)
    out = np.concatenate([audio, np.zeros(TTS_RATE // 12)])
    for delay, gain in ((0.013, 0.16), (0.023, 0.11), (0.037, 0.08), (0.053, 0.05)):
        n = int(delay * TTS_RATE)
        out[n:n + len(audio)] += gain * audio
    peak = np.abs(out).max()
    return (out * min(1.0, 0.95 / peak) if peak else out).astype(np.float32)


_ABBREVIATION = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|St|vs|etc|e\.g|i\.e|a\.m|p\.m|[A-Z])\.$")
_END = re.compile(r"[.!?…]+[\"')\]]*(?=\s)|\n+")


def split_sentences(buffer: str, first: bool = False) -> tuple[list[str], str]:
    """Take the finished sentences off the front of a growing text buffer.

    With first=True a long opening clause may end at a comma, so speech starts sooner, as long as
    more than a word or two follows it.
    """
    sentences, start = [], 0
    for match in _END.finditer(buffer):
        piece = buffer[start:match.end()].strip()
        if not piece or _ABBREVIATION.search(piece):
            continue
        sentences.append(piece)
        start = match.end()
    if first and not sentences:
        clause = re.match(r".{30,}?[,;:](?=\s+(?!sir\b).{12})", buffer, re.S)
        if clause:
            return [clause.group().strip()], buffer[clause.end():]
    return sentences, buffer[start:]


def clean_for_speech(text: str) -> str:
    """Drop markdown and links that would sound odd out loud."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "the link", text)
    text = re.sub(r"^\s*(?:[-*#>]+|\d+\.)\s+", "", text, flags=re.M)
    return re.sub(r"[*_`#]", "", text).strip()
