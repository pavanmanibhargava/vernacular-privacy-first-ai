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
from understand import (ALL_DAY, NO, ONCE, ONLY_LIST, edit, make_draft, missed_words, open_questions, put,  # noqa: E402
                        read_answer, repeat_label, split_items)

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


MONDAYS = Repeat("week", weekdays=(0,))


class TestRepeatInDate(unittest.TestCase):
    """v2 sometimes puts a repeat phrase in date_text. It is never a date, only a question."""

    def test_every_day(self):
        for said, words, at in (("ప్రతి రోజు ఉదయం 6 గంటలకు అలారం పెట్టు", "ప్రతి రోజు", "ఉదయం 6"),
                                ("ప్రతిరోజు ఉదయం 6 అలారం", "ప్రతిరోజు", "ఉదయం 6"),
                                ("prathi roju udayam 6 ki alarm pettu", "prathi roju", "udayam 6"),
                                ("every day morning 6 alarm", "every day", "morning 6"),
                                ("ఎవ్రీ రోజు మార్నింగ్ 6 అలారం", "ఎవ్రీ రోజు", "మార్నింగ్ 6")):
            for value, repeat, left in ((Repeat("day"), Repeat("day"), []), (NO, None, ["date"])):
                with self.subTest(said, answer=value):
                    d = draft(said, date=words, time=at)
                    self.assertEqual((d.day, d.repeat), (None, None))  # nothing is filled in
                    [q] = open_questions(d, NOW)  # not empty, so Save is off. "Which day?" waits for the answer
                    self.assertEqual(q.text, f'You said "{words}". Repeat every day?')
                    self.assertEqual(q.options, (("Yes", Repeat("day")), ("No", NO)))
                    put(d, "repeat", value, NOW)
                    self.assertEqual((d.repeat, d.at, fields_asked(d)), (repeat, time(6), left))  # No: which day, then?

    def test_the_voice_sentence(self):
        """ప్రతిరోజూ is one word with a long ending. సిక్స్‌కి has a hidden joiner; Shruti may leave it out."""
        for joiner in ("\u200c", ""):
            six = f"సిక్స్{joiner}కి"
            for name in ("date", "repeat"):  # the model may use either field
                with self.subTest(name, joiner=bool(joiner)):
                    d = draft(f"ప్రతిరోజూ ఉదయం {six} alarm పెట్టు", time=f"ఉదయం {six}", **{name: "ప్రతిరోజూ"})
                    self.assertEqual((d.at, d.day, d.missed), (time(6), None, []))
                    if name == "date":
                        self.assertEqual([q.text for q in open_questions(d, NOW)], ['You said "ప్రతిరోజూ". Repeat every day?'])
                        put(d, "repeat", Repeat("day"), NOW)
                    self.assertEqual((d.repeat, fields_asked(d)), (Repeat("day"), []))
        d = draft("ప్రతిరోజూ ఉదయం సిక్కి alarm", date="ప్రతిరోజూ", time="ఉదయం సిక్కి")  # not a number: ask
        self.assertEqual((d.at, fields_asked(d)), (None, ["repeat", "time"]))

    def test_every_sunday(self):
        d = draft("ప్రతి ఆదివారం ఉదయం 7", date="ప్రతి ఆదివారం", time="ఉదయం 7")
        self.assertEqual(open_questions(d, NOW)[0].text, 'You said "ప్రతి ఆదివారం". Repeat every Sunday?')
        put(d, "repeat", Repeat("week", weekdays=(6,)), NOW)
        self.assertEqual(fields_asked(d), [])

    def test_a_date_next_to_the_repeat_is_kept(self):
        d = draft("రేపు ప్రతి రోజు ఉదయం 6", date="రేపు ప్రతి రోజు", time="ఉదయం 6")
        self.assertEqual((d.day, d.repeat, fields_asked(d)), (TOMORROW, None, ["repeat"]))

    def test_no_question_if_the_repeat_is_already_there(self):
        d = draft("every day daily morning 6", date="every day", repeat="daily", time="morning 6")
        self.assertEqual((d.repeat, fields_asked(d)), (Repeat("day"), []))

    def test_event(self):
        d = draft("ప్రతి రోజు ఉదయం 6 యోగా", "calendar_set", date="ప్రతి రోజు", time="ఉదయం 6", event="యోగా")
        self.assertEqual(fields_asked(d)[0], "repeat")

    def test_real_dates_are_unchanged(self):
        for words, day in (("రేపు", TOMORROW), ("సోమవారం", date(2026, 12, 28)), ("march 5", date(2027, 3, 5))):
            d = draft(f"{words} udayam 6 alarm", date=words, time="udayam 6")
            self.assertEqual((d.day, fields_asked(d)), (day, []))


class TestMissedWords(unittest.TestCase):
    SENTENCE = "ప్రతి సోమవారం ఉదయం 7 గంటలకు అలారం పెట్టు"

    def test_the_dropped_prati(self):
        """v1 really answered this: సోమవారం without ప్రతి."""
        for value, repeat in ((MONDAYS, MONDAYS), (NO, None)):
            d = draft(self.SENTENCE, date="సోమవారం", time="ఉదయం 7")
            self.assertEqual((d.missed, d.repeat), (["ప్రతి"], None))  # warned, not filled in
            [q] = open_questions(d, NOW)  # not empty, so Save is off
            self.assertEqual(q.text, 'You said "ప్రతి సోమవారం". Repeat every Monday?')
            self.assertEqual(q.options, (("Yes", MONDAYS), ("No", NO)))
            put(d, "repeat", value, NOW)
            self.assertEqual((d.repeat, d.day, d.at, fields_asked(d)), (repeat, date(2026, 12, 28), time(7), []))

    def test_other_styles(self):
        for said, day in (("prathi somavaram udayam 7 ki alarm pettu", "somavaram"), ("every monday morning 7 alarm", "monday"),
                          ("ఎవ్రీ మండే మార్నింగ్ 7 అలారం", "మండే")):
            with self.subTest(said):
                d = draft(said, date=day, time=" ".join(said.split()[2:4]))
                self.assertEqual((len(d.missed), d.repeat), (1, None))
                self.assertEqual(open_questions(d, NOW)[0].options[0], ("Yes", MONDAYS))

    def test_answer_in_the_form(self):
        d = draft(self.SENTENCE, date="సోమవారం", time="ఉదయం 7")
        edit(d, "repeat", MONDAYS)
        self.assertEqual(fields_asked(d), [])

    def test_nothing_missed(self):
        for said, fields in ((self.SENTENCE, {"repeat": "ప్రతి సోమవారం", "time": "ఉదయం 7"}),
                             (self.SENTENCE, {"date": "ప్రతి సోమవారం", "time": "ఉదయం 7"}),
                             ("repu udayam 7ki alarm pettu", {"date": "repu", "time": "udayam 7"}),
                             ("రేపు ఒక అలారం పెట్టు", {"date": "రేపు"}),
                             ("add this event tomorrow", {"date": "tomorrow"})):
            with self.subTest(said):
                self.assertEqual(missed_words(fields, said), ([], None, ""))

    def test_missed_date_and_time(self):
        d = draft("repu udayam 7 ki alarm pettu", time="7")
        self.assertEqual((d.missed, d.day), (["repu udayam"], None))
        self.assertEqual(missed_words({"date": "రేపు"}, "రేపు ఉదయం 7 అలారం")[0], ["ఉదయం 7"])
        self.assertEqual(missed_words({"time": "7"}, "7 january 7 alarm")[0], ["january 7"])  # said twice, copied once


class TestLists(unittest.TestCase):
    def asked(self, d, *lists):
        return [(q.field, [v for _, v in q.options]) for q in open_questions(d, NOW, list(lists))]

    def test_new_and_known_list(self):
        d = draft("shopping list lo paalu add cheyi", "lists_createoradd", list="shopping", item="paalu")
        self.assertEqual((d.list_name, d.items, self.asked(d), self.asked(d, "Shopping")), ("shopping", "paalu", [], []))

    def test_similar_list_is_asked(self):
        d = draft("office shopping list lo pen", "lists_createoradd", list="office shopping", item="pen")
        self.assertEqual(self.asked(d, "shopping"), [("list", ["shopping", "office shopping"])])
        put(d, "list", "office shopping", NOW)
        self.assertEqual(self.asked(d, "shopping"), [])

    def test_missing_name_and_item(self):
        d = draft("naa list lo add cheyi", "lists_createoradd", list="list")  # "list" names no list
        self.assertEqual(self.asked(d, "shopping"), [("list", ["shopping"]), ("items", [])])
        put(d, "list", "shopping", NOW)
        self.assertEqual(self.asked(d, "shopping"), [("items", [])])

    def test_only_make_the_list(self):
        d = draft("movies list create", "lists_createoradd", list="movies")
        self.assertEqual(self.asked(d), [("items", [ONLY_LIST])])
        put(d, "items", ONLY_LIST, NOW)
        self.assertEqual(self.asked(d), [])
        edit(d, "list_name", "songs")  # another list: ask again
        self.assertEqual(self.asked(d), [("items", [ONLY_LIST])])

    def test_split_items(self):
        self.assertEqual(split_items("milk, eggs,, "), ["milk", "eggs"])


if __name__ == "__main__":
    unittest.main()
