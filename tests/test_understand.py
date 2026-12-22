"""Checks for src/understand.py. No model is needed: its answers are written here by hand.
"Now" is fixed: Tuesday 22 December 2026, 10:00.

Run from the project root (with the project's .venv):
    python tests/test_understand.py
"""

import json
import sys
import unittest
from datetime import date, datetime, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from date_time_rules import Repeat  # noqa: E402
from understand import ALL_DAY, ONCE, edit, make_draft, open_questions, put, read_answer, repeat_label  # noqa: E402

NOW = datetime(2026, 12, 22, 10, 0)
TOMORROW = date(2026, 12, 23)


def draft(said: str, intent: str = "alarm_set", **fields):
    """A draft from a made-up model answer. fields: date="repu" means date_text."""
    raw = json.dumps({"intent": intent, **{f"{k}_text": v for k, v in fields.items()}}, ensure_ascii=False)
    answer, notes = read_answer(raw, said)
    return make_draft(answer, said, NOW, notes)


def fields_asked(d) -> list[str]:
    return [q.field for q in open_questions(d, NOW)]


class TestReadAnswer(unittest.TestCase):
    def test_bad_answers(self):
        for raw in ("", "hello", '{"intent": "alarm_set"', "[]", '{"intent": "make_coffee"}', "{}",
                    '{"intent": "alarm_set", "date_text": 5}'):
            with self.subTest(raw):
                self.assertIsNone(read_answer(raw, "repu"))

    def test_missing_and_extra_fields(self):
        answer, _ = read_answer('{"intent": "alarm_set", "date_text": "repu", "colour": "red"}', "repu alarm")
        self.assertEqual(answer, {"intent": "alarm_set", "date_text": "repu", "time_text": None, "repeat_text": None})

    def test_invented_word_is_ignored(self):
        answer, notes = read_answer('{"intent": "alarm_set", "date_text": "tomorrow", "time_text": "7"}', "repu 7ki alarm")
        self.assertIsNone(answer["date_text"])
        self.assertEqual(answer["time_text"], "7")  # "7" from "7ki" is a copy
        self.assertIn("tomorrow", notes[0])

    def test_unsupported(self):
        d = draft("play a song", "unsupported")
        self.assertEqual((d.intent, open_questions(d, NOW)), ("unsupported", []))


class TestQuestions(unittest.TestCase):
    def test_complete_alarm_asks_nothing(self):
        d = draft("repu udayam 7 ki alarm pettu", date="repu", time="udayam 7")
        self.assertEqual((d.day, d.at, d.repeat, fields_asked(d)), (TOMORROW, time(7), None, []))

    def test_am_or_pm(self):
        d = draft("రేపు 7 కి అలారం పెట్టు", date="రేపు", time="7")
        [q] = open_questions(d, NOW)
        self.assertEqual((q.field, q.options), ("time", (("7:00 AM", time(7)), ("7:00 PM", time(19)))))
        put(d, "time", time(19), NOW)
        self.assertEqual((d.at, fields_asked(d)), (time(19), []))

    def test_part_of_day_asks_for_the_hour(self):
        d = draft("repu morning alarm", date="repu", time="morning")
        self.assertEqual(open_questions(d, NOW)[0].text, "What time in the morning?")
        edit(d, "at", time(6, 30))  # answered in the form
        self.assertEqual(fields_asked(d), [])

    def test_missing_details(self):
        d = draft("alarm pettu")
        self.assertEqual(fields_asked(d), ["date", "time"])
        self.assertEqual([v for _, v in open_questions(d, NOW)[0].options], [date(2026, 12, 22), TOMORROW])

    def test_event(self):
        d = draft("వచ్చే సోమవారం డాక్టర్ అపాయింట్‌మెంట్", "calendar_set", date="వచ్చే సోమవారం", event="డాక్టర్ అపాయింట్‌మెంట్")
        self.assertEqual((d.day, d.title), (date(2026, 12, 28), "డాక్టర్ అపాయింట్‌మెంట్"))
        self.assertEqual(open_questions(d, NOW)[0].options, (("All day", ALL_DAY),))
        put(d, "time", ALL_DAY, NOW)
        self.assertEqual((d.all_day, d.at, fields_asked(d)), (True, None, []))
        edit(d, "title", " ")
        self.assertEqual(fields_asked(d), ["title"])
        edit(d, "title", "Doctor")
        edit(d, "intent", "alarm_set")  # an alarm cannot be "all day"
        self.assertEqual(fields_asked(d), ["time"])

    def test_week_becomes_day_buttons(self):
        d = draft("ee varam meeting", "calendar_set", date="ee varam", event="meeting")
        q = open_questions(d, NOW)[0]
        self.assertEqual((q.text, [v.day for _, v in q.options]), ("Which day?", [22, 23, 24, 25, 26, 27]))  # no past day
        d = draft("vache nela meeting", "calendar_set", date="vache nela", event="meeting")
        self.assertEqual(open_questions(d, NOW)[0].options, ())

    def test_near_match_is_only_a_button(self):
        d = draft("రేబు ఉదయం 7", date="రేబు", time="ఉదయం 7")
        [q] = open_questions(d, NOW)
        self.assertIsNone(d.day)
        self.assertIn("Did you mean", q.text)
        self.assertEqual(q.options[0][1], TOMORROW)

    def test_day_said_with_the_time(self):
        d = draft("ee ratri 8 alarm", time="ee ratri 8")
        self.assertEqual((d.day, d.at, fields_asked(d)), (date(2026, 12, 22), time(20), []))
        d = draft("repu ee ratri 8 alarm", date="repu", time="ee ratri 8")  # two different days
        [q] = open_questions(d, NOW)
        self.assertEqual([v for _, v in q.options], [date(2026, 12, 22), TOMORROW])

    def test_midnight_offers_both_nights(self):
        d = draft("repu ratri 12 alarm", date="repu", time="ratri 12")
        [q] = open_questions(d, NOW)
        self.assertEqual([v for _, v in q.options], [datetime(2026, 12, 23), datetime(2026, 12, 24)])
        put(d, "time", q.options[1][1], NOW)
        self.assertEqual((d.day, d.at, fields_asked(d)), (date(2026, 12, 24), time(0), []))

    def test_time_already_passed(self):
        d = draft("eeroju udayam 7 alarm", date="eeroju", time="udayam 7")
        [q] = open_questions(d, NOW)
        self.assertIn("already passed", q.text)
        put(d, "date", q.options[0][1], NOW)
        self.assertEqual((d.day, fields_asked(d)), (TOMORROW, []))

    def test_repeats(self):
        d = draft("every friday morning 7 alarm", repeat="every friday", time="morning 7")
        self.assertEqual((d.repeat, d.day, fields_asked(d)), (Repeat("week", weekdays=(4,)), None, []))
        d = draft("every week morning 7 alarm", repeat="every week", time="morning 7")
        self.assertEqual(open_questions(d, NOW)[0].text, "Starting on which day?")
        d = draft("ప్రతి ఆదివారం ఉదయం 7", date="ప్రతి ఆదివారం", time="ఉదయం 7")  # a repeat in the date field
        [q] = open_questions(d, NOW)
        put(d, "date", q.options[0][1], NOW)
        self.assertEqual((d.repeat, fields_asked(d)), (Repeat("week", weekdays=(6,)), []))
        d = draft("repu morning 7 repeat", date="repu", time="morning 7", repeat="repeat")
        self.assertEqual(open_questions(d, NOW)[0].options, (("Only once", ONCE),))
        put(d, "repeat", ONCE, NOW)
        self.assertEqual(fields_asked(d), [])

    def test_repeat_labels(self):
        for repeat, text in {Repeat("day"): "Every day", Repeat("day", 2): "Every 2 days",
                             Repeat("week", weekdays=(0, 2)): "Every Monday and Wednesday",
                             Repeat("week", 2, (4,)): "Every 2 weeks on Friday",
                             Repeat("month", weekdays=(4,), nth=2): "The 2nd Friday of every month",
                             Repeat("month", day=1): "Every month on the 1st",
                             Repeat("year", day=5, month=3): "Every year on 05 March"}.items():
            self.assertEqual(repeat_label(repeat), text)


if __name__ == "__main__":
    unittest.main()
