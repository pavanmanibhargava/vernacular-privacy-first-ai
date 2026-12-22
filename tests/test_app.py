"""Checks for src/app.py: what happens around the command box, the recorder and Go. The real screen code
runs with Streamlit's own test tool. The model, Shruti and the recorder are stand-ins, and the
database is a temporary file.

Run from the project root (with the project's .venv):
    python tests/test_app.py
"""

import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import model  # noqa: E402
import speech  # noqa: E402

DAILY = "ప్రతిరోజూ ఉదయం సిక్స్\u200cకి alarm పెట్టు"
MEETING = "రేపు ఉదయం పది గంటలకు మీటింగ్ పెట్టు"
MILK = "shopping list lo palu add cheyi"
ANSWERS = {
    DAILY: {"intent": "alarm_set", "date_text": "ప్రతిరోజూ", "time_text": "ఉదయం సిక్స్\u200cకి", "repeat_text": None},
    MEETING: {"intent": "calendar_set", "date_text": "రేపు", "time_text": "ఉదయం పది", "event_text": "మీటింగ్"},
    MILK: {"intent": "lists_createoradd", "list_text": "shopping", "item_text": "palu"},
}


class TestApp(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = replace(model.load_settings(), database=Path(folder.name) / "test.db")
        self.asked, self.spoken = [], None
        for target, name, value in ((model, "load_settings", lambda: settings), (model, "is_ready", lambda s: True),
                                    (model, "ensure_server", lambda s: None), (model, "ask", self.ask),
                                    (speech, "transcribe", self.transcribe), (st, "audio_input", self.audio_input)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.app = AppTest.from_file(str(ROOT / "src" / "app.py"), default_timeout=30).run()

    def ask(self, settings, text):
        self.asked.append(text)
        return json.dumps(ANSWERS[text], ensure_ascii=False)

    def audio_input(self, *args, **options):
        """The recorder: it holds a recording once, after speak()."""
        return SimpleNamespace(getvalue=lambda: b"", file_id="x") if self.spoken is not None else None

    def transcribe(self, settings, recording):
        text, self.spoken = self.spoken, None
        if isinstance(text, Exception):
            raise text
        return text

    def speak(self, text):
        self.spoken = text
        self.app.run()

    @property
    def box(self):
        return next(x for x in self.app.text_input if x.label.startswith("Type a command"))

    def go(self):
        next(b for b in self.app.button if b.label == "Go").click()
        self.app.run()
        self.assertFalse(self.app.exception)

    def texts(self) -> str:
        return " ".join(x.value for kind in ("markdown", "info", "warning", "error", "success") for x in self.app.get(kind))

    def test_voice_gives_a_new_box(self):
        """The bug: the browser kept the user's clearing of the old box and sent that, not the voice text."""
        self.speak(MEETING)
        first = self.box.key
        self.speak(DAILY)
        self.assertNotEqual(self.box.key, first)
        self.assertEqual(self.box.value, DAILY)

    def test_voice_then_go(self):
        for text, shown in ((DAILY, "Repeat every day?"), (MEETING, ""), (MILK, ""), (DAILY, "Repeat every day?")):
            with self.subTest(text):
                self.speak(text)
                self.go()
                self.assertEqual((self.asked[-1], self.box.value), (text, text))  # sent as heard, and still in the box
                self.assertIn(shown, self.texts())
                self.assertTrue(any(b.label == "Save" for b in self.app.button))

    def test_the_question_after_voice(self):
        self.speak(DAILY)
        self.go()
        save = next(b for b in self.app.button if b.label == "Save")
        self.assertTrue(save.disabled)
        next(b for b in self.app.button if b.label == "Yes").click()
        self.app.run()
        self.assertFalse(next(b for b in self.app.button if b.label == "Save").disabled)
        self.assertEqual(self.box.value, DAILY)

    def test_typed_then_voice_then_typed(self):
        self.box.set_value(MILK)
        self.go()
        self.speak(DAILY)
        self.go()
        self.box.set_value(MEETING)
        self.go()
        self.assertEqual((self.asked, self.box.value), ([MILK, DAILY, MEETING], MEETING))

    def test_empty_box_says_so(self):
        for text in ("", "   "):
            self.box.set_value(text)
            self.go()
            self.assertIn("The command box is empty", self.texts())
        self.assertEqual(self.asked, [])

    def test_failures_show_a_message_and_keep_the_text(self):
        for error, words in ((model.ModelError("The model did not answer."), "The model did not answer."),
                             (KeyError("a bug"), "Something went wrong (KeyError)")):
            with self.subTest(words), mock.patch.object(model, "ask", side_effect=error), \
                    mock.patch("traceback.print_exc"):
                self.speak(DAILY)
                self.go()
                self.assertIn(words, self.texts())
                self.assertEqual(self.box.value, DAILY)

    def test_failed_recording_keeps_the_text(self):
        self.box.set_value(MILK)
        self.go()
        self.speak(speech.SpeechError("I heard only silence."))
        self.assertIn("I heard only silence.", self.texts())
        self.assertEqual(self.box.value, MILK)


if __name__ == "__main__":
    unittest.main()
