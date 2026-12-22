"""Turn one voice recording into Telugu text with Shruti, on this laptop only.

The recording stays in memory: nothing is written to disk. Shruti is loaded the first time it is
used, so someone who only types never pays for its memory. The app shows the text in the command
box, and the user fixes it before pressing Go.
"""

import gc
import io
import sys
import threading

from model import ROOT, Settings, free_memory_gb

sys.path.insert(0, str(ROOT / "scripts"))

MIN_SECONDS = 0.3   # shorter than any word: a mistaken double click
MAX_SECONDS = 60    # a command takes a few seconds; a very long recording would block the app
MIN_PEAK = 0.005    # 1 = loudest possible. The Day 1 clip, spoken normally, reaches 0.06


class SpeechError(Exception):
    """The message is written for the user."""


_lock = threading.Lock()  # two browser tabs must not load Shruti twice
_shruti = None


def is_loaded() -> bool:
    return _shruti is not None


def load(settings: Settings):
    """Shruti, loaded once and then kept."""
    global _shruti
    with _lock:
        if _shruti is None:
            if not (settings.speech_model / "te" / "onnx").is_dir():
                raise SpeechError(f"The speech model was not found: {settings.speech_model}. Check settings.toml. "
                                  "You can still type your command.")
            free_gb = free_memory_gb()
            if free_gb < settings.speech_min_free_gb:
                raise SpeechError(f"Not enough free memory for voice: {free_gb:.1f} GB is free and at least "
                                  f"{settings.speech_min_free_gb:.1f} GB is needed. Please close some programs, or type "
                                  "your command.")
            import transcribe_clip  # noqa: F401  first of all: it turns off all Hugging Face downloads
            from shruti_onnx import Shruti
            _shruti = Shruti.load("te", model=str(settings.speech_model))
            gc.collect()
        return _shruti


def prepare(recording: bytes):
    """Samples ready for Shruti: 16 kHz, one channel, 0.5 s of silence at both ends."""
    import numpy as np
    from transcribe_clip import SAMPLE_RATE, add_silence, read_16k_mono
    samples = read_16k_mono(io.BytesIO(recording)) if recording else np.zeros(0, np.int16)
    seconds = len(samples) / SAMPLE_RATE
    if seconds < MIN_SECONDS:
        raise SpeechError("The recording is empty. Press the microphone, speak, then press stop.")
    if seconds > MAX_SECONDS:
        raise SpeechError(f"The recording is too long: {seconds:.0f} seconds. Please keep it under {MAX_SECONDS} seconds.")
    if np.abs(samples.astype(np.int32)).max() / 32768 < MIN_PEAK:
        raise SpeechError("I heard only silence. Check that the right microphone is on and not muted, then try again.")
    return add_silence(samples).astype(np.float32) / 32768


def transcribe(settings: Settings, recording: bytes) -> str:
    """The text of one recording. Raises SpeechError with a clear message, never another error."""
    try:
        audio = prepare(recording)  # first: an empty recording should not load the model
        # Always Telugu: Shruti's own guess took a Telugu clip for English
        text = load(settings).transcribe(audio, language="te")["text"].strip()
    except SpeechError:
        raise
    except Exception as e:  # a damaged recording or model file, or no memory left
        raise SpeechError(f"Voice did not work ({type(e).__name__}). Please try again, or type your command.") from e
    if not text:
        raise SpeechError("I could not hear any words. Please speak closer to the microphone and try again.")
    return text
