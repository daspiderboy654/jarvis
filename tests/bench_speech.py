"""Speed and accuracy of the local speech parts, using Jarvis's own voice as the test speaker."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
import numpy as np
from scipy.signal import resample_poly
from jarvis.speech import Ears, Voice

def timed(f, *a):
    t = time.perf_counter(); r = f(*a); return r, (time.perf_counter() - t) * 1000

voice, t = timed(Voice); print(f"voice load {t:.0f} ms on {voice.provider}")
ears, t = timed(Ears); print(f"ears load {t:.0f} ms")
for s in ["Certainly, sir.", "Opening Spotify now.", "The weather in London is twelve degrees with light rain this afternoon.",
          "Set a timer for ten minutes and turn the volume down to thirty percent.", "What's the capital of Australia?"]:
    audio, t1 = timed(voice.speak, s)
    a16 = resample_poly(audio, 2, 3).astype(np.float32)
    text, t2 = timed(ears.transcribe, a16)
    print(f"{len(audio)/24000:.1f}s audio | speak {t1:.0f} ms | hear {t2:.0f} ms | {text}")
for name in voice.styles:
    voice.name = name
    audio, t1 = timed(voice.speak, "Good evening, sir. The diagnostics are complete and all systems are online.")
    print(f"voice {name:14} {t1:.0f} ms, loudest {np.abs(audio).max():.2f} | {ears.transcribe(resample_poly(audio, 2, 3).astype(np.float32))}")
from openwakeword.model import Model
import openwakeword, os
p = os.path.join(os.path.dirname(openwakeword.__file__), "resources/models/hey_jarvis_v0.1.onnx")
wake = Model(wakeword_model_paths=[p])
for v in ("bm_george", "am_michael", "af_heart"):
    for phrase in ("Hey Jarvis", "Hey Jarvis, what time is it?", "I was reading a harvest report."):
        audio, _ = voice.kokoro.create(phrase, voice=v, speed=1.0, lang="en-us")
        a = np.concatenate([np.zeros(24000), audio, np.zeros(24000)])
        a = (resample_poly(a, 2, 3) * 32767).clip(-32768, 32767).astype(np.int16)
        wake.reset(); best = 0; n = 0; tt = 0
        for i in range(0, len(a) - 1280, 1280):
            r, ms = timed(wake.predict, a[i:i+1280]); tt += ms; n += 1
            best = max(best, *r.values())
        print(f"wake {v:11} {phrase!r}: {best:.2f} ({tt/n:.1f} ms/frame)")
