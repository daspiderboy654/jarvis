"""Microphone in, speaker out."""
import queue
import threading

import comtypes
import numpy as np
import sounddevice as sd
import soxr
from pycaw.pycaw import AudioUtilities

from . import config
from .speech import TTS_RATE

MIC_RATE = 16000
FRAME = 1280                    # 80 ms, what the wake word model expects
FRAME_SECONDS = FRAME / MIC_RATE


class DeviceLost(Exception):
    """The microphone or speaker went away, or there isn't one."""


def level(audio: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(audio, dtype=np.float32)))) if len(audio) else 0.0


def current_devices() -> tuple:
    """Windows' default mic and speaker, to notice when headphones are plugged in."""
    comtypes.CoInitialize()
    mic, speaker = AudioUtilities.GetMicrophone(), AudioUtilities.GetSpeakers()
    return (mic.GetId() if mic else None, speaker.id if speaker else None)


def _pick(name, kind):
    """Prefer WASAPI, the low-delay Windows audio system."""
    apis = sd.query_hostapis()
    wasapi = next((i for i, a in enumerate(apis) if "WASAPI" in a["name"]), None)
    if name:
        matches = [i for i, d in enumerate(sd.query_devices())
                   if name.lower() in d["name"].lower() and d[f"max_{kind}_channels"] > 0]
        if not matches:
            raise DeviceLost(f"no {kind} device matches {name!r}")
        return next((i for i in matches if sd.query_devices(i)["hostapi"] == wasapi), matches[0])
    device = apis[wasapi][f"default_{kind}_device"] if wasapi is not None else -1
    return device if device >= 0 else sd.query_devices(kind=kind)["index"]


class Mic:
    def __init__(self):
        device = _pick(config.MIC, "input")
        info = sd.query_devices(device)
        self.name, rate = info["name"], int(info["default_samplerate"])
        self.frames: queue.Queue = queue.Queue(maxsize=400)
        self.level = 0.0
        # Record at the microphone's own rate and convert here: Windows' quick conversion muddies speech.
        self.resampler = soxr.ResampleStream(rate, MIC_RATE, 1, dtype="float32")
        self.rest = np.zeros(0, np.float32)
        self.stream = sd.InputStream(samplerate=rate, blocksize=rate * FRAME // MIC_RATE, dtype="float32",
                                     channels=min(2, info["max_input_channels"]), device=device, callback=self._callback)

    def _callback(self, data, frames, time_info, status):
        audio = np.concatenate([self.rest, self.resampler.resample_chunk(data.mean(axis=1))])
        while len(audio) >= FRAME:
            frame, audio = audio[:FRAME], audio[FRAME:]
            self.level = level(frame)
            try:
                self.frames.put_nowait((frame * 32767).clip(-32768, 32767).astype(np.int16))
            except queue.Full:
                pass
        self.rest = audio

    def read(self) -> np.ndarray:
        try:
            return self.frames.get(timeout=3)
        except queue.Empty:
            raise DeviceLost("the microphone stopped sending audio") from None


class Speaker:
    def __init__(self):
        self.lock = threading.Lock()
        self.pending = np.zeros(0, np.float32)
        self.level = 0.0
        device = _pick(config.SPEAKER, "output")
        info = sd.query_devices(device)
        self.name = info["name"]
        wasapi = "WASAPI" in sd.query_hostapis(info["hostapi"])["name"]
        self.stream = sd.OutputStream(samplerate=TTS_RATE, channels=1, dtype="float32", device=device, latency="low",
                                      extra_settings=sd.WasapiSettings(auto_convert=True) if wasapi else None,
                                      callback=self._callback)

    def _callback(self, out, frames, time_info, status):
        with self.lock:
            chunk, self.pending = self.pending[:frames], self.pending[frames:]
        out[:len(chunk), 0] = chunk
        out[len(chunk):] = 0
        self.level = level(chunk)

    def play(self, audio: np.ndarray):
        with self.lock:
            self.pending = np.concatenate([self.pending, audio])

    def stop(self):
        """Go quiet now, with a 10 ms fade so it doesn't click."""
        with self.lock:
            tail = self.pending[:TTS_RATE // 100]
            self.pending = tail * np.linspace(1, 0, len(tail), dtype=np.float32)

    @property
    def busy(self) -> bool:
        return len(self.pending) > 0 and self.stream.active


def open_devices(old=()) -> tuple[Mic, Speaker]:
    """Open the current mic and speaker. Restarts the audio library, which otherwise never sees new devices."""
    for device in old:
        try:
            device.stream.abort()
            device.stream.close()
        except sd.PortAudioError:
            pass
    sd._terminate()
    sd._initialize()
    try:
        mic, speaker = Mic(), Speaker()
        speaker.stream.start()
        mic.stream.start()
    except (sd.PortAudioError, ValueError) as e:
        raise DeviceLost(str(e)) from None
    return mic, speaker


def chime(*notes: float) -> np.ndarray:
    t = np.arange(int(TTS_RATE * 0.09)) / TTS_RATE
    envelope = np.minimum(1, t / 0.005) * np.exp(-t * 30)
    return np.concatenate([0.18 * envelope * np.sin(2 * np.pi * f * t) for f in notes]).astype(np.float32)
