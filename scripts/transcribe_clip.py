"""Transcribe one audio clip with Shruti Telugu (ONNX build) on the CPU.

Steps:
    1. Convert the input (e.g. .m4a from a phone) to a 16 kHz mono WAV, because
       the speech model was trained on 16 kHz single-channel audio.
    2. Load the Shruti Telugu model from a local folder (no internet needed).
    3. Transcribe with the language fixed to Telugu, and time loading and transcribing separately.

Run from the project root:
    python scripts/transcribe_clip.py data/raw/test_clip.m4a

Model: udgamlabs/Shruti-ONNX, te/onnx (Apache-2.0), downloaded to D:/hf-cache.
"""

import argparse
import os
import sys
import time
import wave
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"  # make sure nothing is fetched from the internet

import av  # PyAV: reads m4a/mp3/ogg etc. using the ffmpeg libraries bundled inside it
import numpy as np

MODEL_DIR = r"D:\hf-cache\udgamlabs\Shruti-ONNX"
SAMPLE_RATE = 16_000
LANGUAGE = "te"  # Telugu
PAD_SECONDS = 0.5  # silence added at both ends: fewer word errors on the 6 tuning clips (17 -> 13 of 34)


def read_16k_mono(src) -> np.ndarray:
    """Decode any audio file (a path or an open file), as 16 kHz mono 16-bit samples."""
    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    chunks = [np.zeros(0, np.int16)]  # so a file without any sound gives an empty array
    with av.open(src) as container:
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        if len(chunks) > 1:
            for out in resampler.resample(None):  # flush what the resampler still holds
                chunks.append(out.to_ndarray().reshape(-1))
    return np.concatenate(chunks).astype(np.int16)


def add_silence(samples: np.ndarray) -> np.ndarray:
    silence = np.zeros(int(PAD_SECONDS * SAMPLE_RATE), np.int16)
    return np.concatenate([silence, samples, silence])


def to_16k_mono_wav(src: Path, dst: Path | None = None) -> tuple[Path, float]:
    """Decode any audio file, resample to 16 kHz mono 16-bit, add silence at both ends, save as
    .wav (next to it by default). Returns the path and the length without the added silence."""
    dst = dst or src.with_suffix(".wav")
    samples = read_16k_mono(str(src))
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)  # 2 bytes = 16-bit
        w.setframerate(SAMPLE_RATE)
        w.writeframes(add_silence(samples).tobytes())
    return dst, len(samples) / SAMPLE_RATE


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Telugu output in the Windows console
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", type=Path)
    args = parser.parse_args()

    wav_path, duration = to_16k_mono_wav(args.audio)
    print(f"Converted {args.audio} -> {wav_path} ({duration:.2f} s of audio, 16 kHz mono)")

    from shruti_onnx import Shruti

    t0 = time.perf_counter()
    asr = Shruti.load("te", model=MODEL_DIR)  # local folder, 4-bit "onnx" variant
    t1 = time.perf_counter()
    # Always Telugu: auto-detect mistook a Telugu clip for English and wrote it
    # in English letters. English words inside Telugu speech still come out in English.
    result = asr.transcribe(str(wav_path), language=LANGUAGE)
    t2 = time.perf_counter()

    print(f"\nLanguage          : {result['language']}")
    print(f"Transcript        : {result['text']}")
    print(f"\nModel load time   : {t1 - t0:.2f} s (once, when the app starts)")
    print(f"Transcription time: {t2 - t1:.2f} s for {duration:.2f} s of audio "
          f"({duration / (t2 - t1):.1f}x faster than real time)")


if __name__ == "__main__":
    main()
