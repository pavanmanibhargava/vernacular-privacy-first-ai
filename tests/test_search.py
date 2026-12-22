"""Checks for src/search.py: which saved records a query or remove command finds.
"Now" is fixed: Tuesday 22 December 2026, 10:00. No model and no database are needed.

Run from the project root (with the project's .venv):
    python tests/test_search.py
"""

import sys
import unittest
from datetime import date, datetime, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from date_time_rules import Repeat  # noqa: E402
from search import ANY_DAY, find, find_lists, make_search, occurs_on, put_days, similar  # noqa: E402

NOW = datetime(2026, 12, 22, 10, 0)
MONDAY = date(2026, 12, 28)


def record(name="", day=None, at=None, repeat=None, **more):
    return {"id": name, "title": name, "date": day, "time": at, "repeat": repeat, "people": None, "place": None,
            "created_at": "2026-12-22T09:00:00", **more}


def search(intent, **fields):
    return make_search({"intent": intent, **{f"{k}_text": v for k, v in fields.items()}}, "said", NOW)


ALARMS = [record("mondays", at=time(7), repeat=Repeat("week", weekdays=(0,))),
          record("daily", at=time(6), repeat=Repeat("day")),
          record("fridays", at=time(19), repeat=Repeat("week", weekdays=(4,))),
          record("monday once", MONDAY, time(9)),
          record("tomorrow", date(2026, 12, 23), time(7))]


class TestAlarms(unittest.TestCase):
    def found(self, intent="alarm_query", records=ALARMS, **fields):
        return [r["id"] for r in find(search(intent, **fields), records)[0]]

    def test_repeating_alarms_are_found_by_weekday(self):
        for intent in ("alarm_query", "alarm_remove"):
            for word in ("సోమవారం", "somavaram", "monday"):
                self.assertEqual(self.found(intent, date=word), ["mondays", "daily", "monday once"])
        self.assertEqual(self.found(date="friday"), ["daily", "fridays"])
        self.assertEqual(self.found(date="రేపు"), ["daily", "tomorrow"])  # a Wednesday

    def test_weekday_with_a_time(self):
        self.assertEqual(self.found(date="సోమవారం", time="ఉదయం 7"), ["mondays"])
        self.assertEqual(self.found(date="friday", time="7"), ["fridays"])  # AM or PM: both are searched
        self.assertEqual(self.found(time="morning"), ["mondays", "daily", "monday once", "tomorrow"])

    def test_every_monday(self):
        self.assertEqual(self.found(repeat="ప్రతి సోమవారం"), ["mondays"])

    def test_everything(self):
        self.assertEqual(len(self.found()), 5)
        self.assertEqual(self.found(records=[]), [])

    def test_this_week(self):
        self.assertEqual(self.found(date="ee varam"), ["daily", "fridays", "tomorrow"])

    def test_unclear_day_is_a_question(self):
        s = search("alarm_remove", date="రేబు")
        self.assertEqual(s.question[1], (date(2026, 12, 23),))
        put_days(s, s.question[1][0])
        self.assertEqual((s.question, [r["id"] for r in find(s, ALARMS)[0]]), (None, ["daily", "tomorrow"]))
        put_days(s, ANY_DAY)
        self.assertEqual(len(find(s, ALARMS)[0]), 5)


class TestOccursOn(unittest.TestCase):
    def test_repeats(self):
        for repeat, first, yes, no in (
                (Repeat("week", 2, (4,)), date(2026, 12, 25), date(2027, 1, 8), date(2027, 1, 1)),
                (Repeat("day", 2), date(2026, 12, 30), date(2027, 1, 1), date(2026, 12, 31)),
                (Repeat("month", day=31), date(2026, 12, 31), date(2027, 1, 31), date(2027, 2, 28)),
                (Repeat("month", weekdays=(4,), nth=2), None, date(2027, 1, 8), date(2027, 1, 1)),
                (Repeat("year", day=1, month=1), None, date(2027, 1, 1), date(2027, 2, 1)),
                (Repeat("week"), MONDAY, date(2027, 1, 4), date(2027, 1, 5)),
                (Repeat("week", weekdays=(0,)), date(2027, 1, 4), date(2027, 1, 4), MONDAY)):  # not before its first day
            with self.subTest(repeat):
                r = record("x", first, time(7), repeat)
                self.assertEqual((occurs_on(r, yes), occurs_on(r, no)), (True, False))


class TestEvents(unittest.TestCase):
    EVENTS = [record("టీమ్ సమావేశం", MONDAY, time(10)), record("doctor", MONDAY),
              record("lunch", date(2026, 12, 24), time(13), people="రవి")]

    def test_words(self):
        for event in ("సమావేశాన్ని", "meeting", "మీటింగ్"):
            found, note = find(search("calendar_remove", event=event), self.EVENTS)
            self.assertEqual(([r["id"] for r in found], note), (["టీమ్ సమావేశం"], ""))
        self.assertEqual([r["id"] for r in find(search("calendar_query", people="రవితో"), self.EVENTS)[0]], ["lunch"])

    def test_no_such_event_says_so(self):
        found, note = find(search("calendar_query", date="monday", event="cricket"), self.EVENTS)
        self.assertEqual(len(found), 2)
        self.assertIn("cricket", note)

    def test_all_day_event_and_time(self):
        self.assertEqual(len(find(search("calendar_query", date="monday", time="morning"), self.EVENTS)[0]), 2)
        self.assertEqual(len(find(search("calendar_query", date="monday", time="10 am"), self.EVENTS)[0]), 1)

    def test_different_words(self):
        self.assertFalse(similar("doctor", "meeting"))
        self.assertFalse(similar("event", "event"))  # says nothing about which one


class TestLists(unittest.TestCase):
    LISTS = [{"id": 1, "name": "shopping", "items": [{"id": 1, "item": "పాలు"}, {"id": 2, "item": "eggs"}]},
             {"id": 2, "name": "movies", "items": []}]

    def found(self, **fields):
        lists, note = find_lists(search("lists_remove", **fields), self.LISTS)
        return [(x["name"], [i["item"] for i in x["items"]]) for x in lists], note

    def test_lists(self):
        everything = [("shopping", ["పాలు", "eggs"]), ("movies", [])]
        self.assertEqual(self.found(), (everything, ""))
        self.assertEqual(self.found(list="షాపింగ్"), (everything[:1], ""))
        self.assertEqual(self.found(list="shopping", item="పాలను"), ([("shopping", ["పాలు"])], ""))
        found, note = self.found(list="books")
        self.assertEqual(found, everything)
        self.assertIn("books", note)
        self.assertIn("rice", self.found(item="rice")[1])


if __name__ == "__main__":
    unittest.main()
