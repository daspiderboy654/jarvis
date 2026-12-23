"""Download the speech models once."""
import urllib.request

from huggingface_hub import snapshot_download

from .config import MODELS

KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"


def main():
    MODELS.mkdir(parents=True, exist_ok=True)
    for name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        target = MODELS / name
        if not target.exists():
            print(f"Downloading {name}...")
            part = target.with_suffix(".part")
            urllib.request.urlretrieve(KOKORO + name, part)
            part.replace(target)
    from . import speech    # makes the CUDA libraries findable
    gpu = speech.has_gpu()
    print(f"Downloading the {'large' if gpu else 'small'} speech recogniser...")
    snapshot_download(
        "mobiuslabsgmbh/faster-whisper-large-v3-turbo" if gpu else "Systran/faster-whisper-small.en",
        local_dir=MODELS / ("whisper" if gpu else "whisper-small"),
        allow_patterns=["model.bin", "*.json", "vocabulary.*"],
    )
    print("Models ready.")


if __name__ == "__main__":
    main()
