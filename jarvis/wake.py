"""Listens for "Hey Jarvis"."""
import os
from collections import deque

import numpy as np
import onnxruntime as ort
import openwakeword
from openwakeword.model import Model

from . import config

FOLDER = os.path.join(os.path.dirname(openwakeword.__file__), "resources", "models")


class WakeWord:
    def __init__(self):
        self.model = Model(wakeword_model_paths=[os.path.join(FOLDER, "hey_jarvis_v0.1.onnx")])
        self.audio = self.model.preprocessor
        # This runs all day, so keep it on the processor and let the graphics card sleep.
        options = ort.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        for part, file in (("melspec_model", "melspectrogram"), ("embedding_model", "embedding_model")):
            setattr(self.audio, part, ort.InferenceSession(
                os.path.join(FOLDER, file + ".onnx"), options, providers=["CPUExecutionProvider"]))
        self.blank = self.audio.feature_buffer.copy()
        self.forget()

    def forget(self):
        """Clear everything heard so far. The library's own reset() keeps the last few seconds of audio,
        so the same "Hey Jarvis" would be detected twice."""
        self.model.reset()
        self.audio.raw_data_buffer = deque(maxlen=16000)
        self.audio.melspectrogram_buffer = np.ones((76, 32))
        self.audio.feature_buffer = self.blank.copy()
        self.audio.accumulated_samples = 0

    def heard(self, frame: np.ndarray) -> bool:
        return max(self.model.predict(frame).values()) >= config.WAKE_THRESHOLD
