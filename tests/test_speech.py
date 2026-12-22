"""Checks for src/speech.py. Shruti is replaced by a stand-in, so no model is loaded, and every
sound is made here by code: nobody's voice is used.

Run from the project root (with the project's .venv):
    python tests/test_speech.py
"""

import io
import sys
import tempfile
import unittest
import wave
from dataclasses import replace
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import speech  # noqa: E402
from model import load_settings  # noqa: E402

SETTINGS = load_settings()


def recording(seconds=1.0, loud=0.3, rate=16_000, channels=1) -> bytes:
    """A WAV file with a plain tone."""
    tone = (loud * 32767 * np.sin(np.arange(int(seconds * rate)) * 0.1)).astype(np.int16)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.repeat(tone, channels).tobytes())
    return out.getvalue()


class FakeShruti:
    def __init__(self, text=" రేపు అలారం పెట్టు "):
        self.text, self.calls = text, []

    def transcribe(self, audio, language=None):
        self.calls.append((audio, language))
        return {"text": self.text}


class TestSpeech(unittest.TestCase):
    def setUp(self):
        self.shruti = FakeShruti()
        patch = mock.patch.object(speech, "_shruti", self.shruti)
        patch.start()
        self.addCleanup(patch.stop)

    def fails(self, words: str, audio: bytes, settings=SETTINGS):
        with self.assertRaises(speech.SpeechError) as e:
            speech.transcribe(settings, audio)
        self.assertIn(words, str(e.exception))

    def test_silence_is_added_and_language_is_telugu(self):
        self.assertEqual(speech.transcribe(SETTINGS, recording(1.0)), "రేపు అలారం పెట్టు")
        [(audio, language)] = self.shruti.calls
        self.assertEqual((language, len(audio), audio.dtype), ("te", 32_000, np.float32))  # 0.5 + 1 + 0.5 s
        self.assertEqual((np.abs(audio[:8000]).max(), np.abs(audio[-8000:]).max()), (0, 0))
        self.assertAlmostEqual(float(np.abs(audio).max()), 0.3, places=2)

    def test_other_formats_become_16k_mono(self):
        speech.transcribe(SETTINGS, recording(1.0, rate=48_000, channels=2))
        self.assertAlmostEqual(len(self.shruti.calls[0][0]) / 16_000, 2.0, places=1)

    def test_bad_recordings(self):
        self.fails("empty", b"")
        self.fails("empty", recording(0))
        self.fails("empty", recording(0.1))
        self.fails("too long", recording(61))
        self.fails("only silence", recording(2, loud=0))
        self.fails("Please try again", b"this is not a sound file")
        self.assertEqual(self.shruti.calls, [])  # Shruti was never asked

    def test_no_words(self):
        self.shruti.text = " "
        self.fails("could not hear any words", recording())

    def test_shruti_fails(self):
        for error in (RuntimeError("onnx"), MemoryError()):
            self.shruti.transcribe = mock.Mock(side_effect=error)
            self.fails("type your command", recording())


class TestLoading(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(speech, "_shruti", None)
        patch.start()
        self.addCleanup(patch.stop)

    def test_missing_model(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(speech.SpeechError, "not found"):
            speech.load(replace(SETTINGS, speech_model=Path(folder)))

    def test_low_memory(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "te" / "onnx").mkdir(parents=True)
            with mock.patch.object(speech, "free_memory_gb", return_value=0.2), \
                    self.assertRaisesRegex(speech.SpeechError, "Not enough free memory for voice: 0.2 GB"):
                speech.load(replace(SETTINGS, speech_model=Path(folder)))

    def test_empty_recording_does_not_load_shruti(self):
        with mock.patch.object(speech, "load") as load, self.assertRaises(speech.SpeechError):
            speech.transcribe(SETTINGS, b"")
        load.assert_not_called()


if __name__ == "__main__":
    unittest.main()
