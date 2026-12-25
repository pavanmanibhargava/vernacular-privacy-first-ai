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
from datetime import datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import model  # noqa: E402
import speech  # noqa: E402
import storage  # noqa: E402
from date_time_rules import Repeat  # noqa: E402

DAILY = "ప్రతిరోజూ ఉదయం సిక్స్\u200cకి alarm పెట్టు"
MEETING = "రేపు ఉదయం పది గంటలకు మీటింగ్ పెట్టు"
MILK = "shopping list lo palu add cheyi"
ANSWERS = {
    DAILY: {"intent": "alarm_set", "date_text": "ప్రతిరోజూ", "time_text": "ఉదయం సిక్స్\u200cకి", "repeat_text": None},
    MEETING: {"intent": "calendar_set", "date_text": "రేపు", "time_text": "ఉదయం పది", "event_text": "మీటింగ్"},
    MILK: {"intent": "lists_createoradd", "list_text": "shopping", "item_text": "palu"},
}
# Commands where the user must look at something, one for each reason
NO_TIME = "repu alarm pettu"
EXTRA_WORD = "repu shopping list lo palu add cheyi"
INVENTED = "repu udayam 6 ki alarm pettu"
PARTY = "repu udayam 10 ki ravi tho office lo party *big* pettu"
SHOW = "na alarms emi unnayi"
REMOVE = "na alarms anni teeseyi"
ANSWERS |= {
    NO_TIME: {"intent": "alarm_set", "date_text": "repu", "time_text": None},
    EXTRA_WORD: {"intent": "lists_createoradd", "list_text": "shopping", "item_text": "palu"},
    INVENTED: {"intent": "alarm_set", "date_text": "repu", "time_text": "udayam 6", "repeat_text": "daily"},
    PARTY: {"intent": "calendar_set", "date_text": "repu", "time_text": "udayam 10", "event_text": "party *big*",
            "people_text": "ravi", "place_text": "office"},
    SHOW: {"intent": "alarm_query"},
    REMOVE: {"intent": "alarm_remove"},
}


class TestApp(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = replace(model.load_settings(), database=Path(folder.name) / "test.db")
        self.database = settings.database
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

    def press(self, label):
        next(b for b in self.app.button if b.label == label).click()
        self.app.run()
        self.assertFalse(self.app.exception)

    def details_open(self) -> bool:
        return next(x for x in self.app.expander if x.label == "Change details").proto.expanded

    def shown(self) -> list[str]:
        """Titles, formatted text and small text, from the top of the page to the bottom."""
        return [x.value for x in self.app.main if x.type in ("subheader", "markdown", "caption")]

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

    def test_example_buttons_only_fill_the_box(self):
        for example in ("repu udayam 6 ki alarm pettu", "friday doctor appointment add cheyi",
                        "shopping list lo bread add cheyi", "na alarms emi unnayi"):
            with self.subTest(example):
                before = self.box.key
                self.press(example)
                self.assertEqual(self.box.value, example)
                self.assertNotEqual(self.box.key, before)  # a new box, as after a recording: see fill_box()
                self.assertEqual(self.asked, [])           # the model did not run
                self.assertFalse(any(b.label == "Save" for b in self.app.button))
        self.go()
        self.assertEqual(self.asked, ["na alarms emi unnayi"])

    def test_details_open_when_something_needs_a_look(self):
        for text, reason in ((DAILY, "Repeat every day?"), (NO_TIME, "What time?"),
                             (EXTRA_WORD, "lists do not keep dates or times"),
                             (INVENTED, 'I ignored "daily" because you did not say it.')):
            with self.subTest(text):
                self.box.set_value(text)
                self.go()
                self.assertIn(reason, self.texts())
                self.assertTrue(self.details_open())

    def test_details_stay_closed_when_all_is_clear(self):
        self.box.set_value(DAILY)
        self.go()
        for text in (MEETING, MILK):  # also right after a command that opened them
            with self.subTest(text):
                self.box.set_value(text)
                self.go()
                self.assertFalse(self.details_open())
                self.assertFalse(next(b for b in self.app.button if b.label == "Save").disabled)

    def test_details_do_not_close_after_an_answer(self):
        self.box.set_value(DAILY)
        self.go()
        self.press("Yes")
        self.assertTrue(self.details_open())

    def test_the_card_shows_everything_that_is_saved(self):
        self.box.set_value(PARTY)
        self.go()
        shown = self.shown()
        for value in ("party \\*big\\*", "10\\:00 AM", "Never", "ravi", "office"):  # signs stay signs, not bold text
            self.assertIn(f"**{value}**", shown)
        self.assertIn("You said: repu udayam 10 ki ravi tho office lo party \\*big\\* pettu", shown)
        next(x for x in self.app.text_input if x.label == "Place").set_value("home").run()  # a change shows at once
        self.assertIn("**home**", self.shown())
        self.assertNotIn("**office**", self.shown())
        self.press("Save")
        event, = storage.all_records(self.database, "events")
        self.assertEqual((event["title"], event["people"], event["place"], event["time"]),
                         ("party *big*", "ravi", "home", time(10)))

    def test_saved_page(self):
        self.assertTrue(any(x.startswith("No alarms coming up.") for x in self.shown()))
        self.assertTrue(any(x.startswith("No events coming up.") for x in self.shown()))
        self.assertTrue(any(x.startswith("No lists yet.") for x in self.shown()))
        self.assertEqual(len(self.app.expander), 0)  # nothing is past, so there is no Past section
        now = datetime.now()
        for days, title in ((-3, "old one"), (3, "new one")):
            storage.add_event(self.database, title=title, day=now.date() + timedelta(days), at=time(9), repeat=None,
                              people="", place="", said=f"said {title}", now=now)
        storage.add_alarm(self.database, day=now.date() - timedelta(9), at=time(6), repeat=Repeat("day"), said="roju", now=now)
        storage.add_alarm(self.database, day=now.date() - timedelta(1), at=time(6), repeat=None, said="old alarm", now=now)
        storage.add_to_list(self.database, name="shopping", items=["bread"], said="", now=now)
        self.app.run()
        past, = self.app.expander
        self.assertEqual((past.label, past.proto.expanded), ("Past (2)", False))  # alarms and events together, and closed
        inside = [x.value for x in (*past.markdown, *past.caption)]
        self.assertIn(":material/event: **old one**", inside)
        self.assertIn("You said: old alarm", inside)
        shown = self.shown()
        for coming in (":material/event: **new one**", ":material/repeat: Every day", "- bread"):  # a repeat is never past
            self.assertIn(coming, shown)
            self.assertNotIn(coming, inside)
        self.assertIn("You said: said new one", shown)

    def test_show_and_delete(self):
        now = datetime.now()
        storage.add_alarm(self.database, day=now.date() + timedelta(1), at=time(6), repeat=None, said="repu 6", now=now)
        self.box.set_value(SHOW)
        self.go()
        self.assertEqual(self.shown().count("You said: repu 6"), 2)  # the answer, and the Saved page
        self.box.set_value(REMOVE)
        self.go()
        self.app.checkbox[0].check().run()
        self.press("Delete ticked")
        self.assertIn("This cannot be undone", self.texts())
        self.assertEqual(len(storage.all_records(self.database, "alarms")), 1)  # nothing is deleted yet
        self.press("Yes, delete")
        self.assertEqual(storage.all_records(self.database, "alarms"), [])


if __name__ == "__main__":
    unittest.main()
