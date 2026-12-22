"""Checks for src/storage.py. Every test uses its own temporary database, never the app's.

Run from the project root (with the project's .venv):
    python tests/test_storage.py
"""

import sqlite3
import sys
import tempfile
import unittest
from datetime import date, datetime, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from date_time_rules import Repeat  # noqa: E402
from storage import add_alarm, add_event, add_to_list, all_lists, all_records, delete  # noqa: E402

NOW = datetime(2026, 12, 22, 10, 0)


class TestStorage(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "new_folder" / "test.db"  # the folder is made when needed

    def alarm(self, **changes):
        return add_alarm(self.db, **{"day": date(2026, 12, 23), "at": time(7), "repeat": None,
                                     "said": "రేపు ఉదయం 7", "now": NOW, **changes})

    def event(self, **changes):
        return add_event(self.db, **{"title": "డాక్టర్", "day": date(2026, 12, 28), "at": None, "repeat": None,
                                     "people": "", "place": None, "said": "డాక్టర్", "now": NOW, **changes})

    def test_empty(self):
        self.assertEqual((all_records(self.db, "alarms"), all_records(self.db, "events")), ([], []))

    def test_alarm_comes_back_the_same(self):
        self.alarm()
        [r] = all_records(self.db, "alarms")
        self.assertEqual((r["date"], r["time"], r["repeat"], r["said"], r["created_at"]),
                         (date(2026, 12, 23), time(7), None, "రేపు ఉదయం 7", "2026-12-22T10:00:00"))

    def test_repeat_comes_back_the_same(self):
        for repeat in (Repeat("day", 2), Repeat("week", weekdays=(0, 4)), Repeat("month", weekdays=(4,), nth=2)):
            self.alarm(day=None, repeat=repeat)
            self.assertIn(repeat, [r["repeat"] for r in all_records(self.db, "alarms")])

    def test_all_day_event(self):
        self.event(place=" Guntur ")
        [r] = all_records(self.db, "events")
        self.assertEqual((r["title"], r["time"], r["people"], r["place"]), ("డాక్టర్", None, None, "Guntur"))

    def test_midnight_is_not_all_day(self):
        self.event(at=time(0))
        self.assertEqual(all_records(self.db, "events")[0]["time"], time(0))

    def test_sorted_by_date_and_time(self):
        self.alarm(at=time(19))
        self.alarm(at=time(7))
        self.alarm(day=date(2026, 12, 1), at=time(23))
        self.assertEqual([r["time"].hour for r in all_records(self.db, "alarms")], [23, 7, 19])

    def test_incomplete_records_are_refused(self):
        for bad in (lambda: self.alarm(at=None), lambda: self.alarm(day=None), lambda: self.event(title="  "),
                    lambda: self.event(day=None)):
            with self.assertRaises(sqlite3.IntegrityError):
                bad()
        self.assertEqual((all_records(self.db, "alarms"), all_records(self.db, "events")), ([], []))

    def test_odd_text_is_only_text(self):
        self.event(title="x'); DROP TABLE events; --")
        self.assertEqual(all_records(self.db, "events")[0]["title"], "x'); DROP TABLE events; --")


    def add(self, name, *items):
        return add_to_list(self.db, name=name, items=list(items), said="said", now=NOW)

    def lists(self):
        return {x["name"]: [i["item"] for i in x["items"]] for x in all_lists(self.db)}

    def test_lists(self):
        self.assertEqual(self.add("Shopping", "పాలు", "eggs"), (["పాలు", "eggs"], []))
        self.assertEqual(self.add("shopping", "Eggs", "tea"), (["tea"], ["Eggs"]))  # the same list, no double item
        self.add("movies")
        self.assertEqual(self.lists(), {"Shopping": ["పాలు", "eggs", "tea"], "movies": []})
        with self.assertRaises(sqlite3.IntegrityError):
            self.add("new", "ok", " ")
        self.assertNotIn("new", self.lists())  # all or nothing

    def test_delete_only_the_chosen(self):
        first, second = self.alarm(), self.alarm(at=time(8))
        self.event()
        self.assertEqual(delete(self.db, []), 0)
        self.assertEqual(delete(self.db, [("alarms", first)]), 1)
        self.assertEqual([r["id"] for r in all_records(self.db, "alarms")], [second])
        self.assertEqual(len(all_records(self.db, "events")), 1)
        self.assertEqual(delete(self.db, [("alarms", first)]), 0)  # already gone
        with self.assertRaises(ValueError):
            delete(self.db, [("alarms", second), ("sqlite_master", 1)])
        self.assertEqual(len(all_records(self.db, "alarms")), 1)

    def test_delete_items_and_lists(self):
        self.add("a", "1", "2")
        self.add("b", "3")
        a, b = all_lists(self.db)
        delete(self.db, [("list_items", a["items"][0]["id"])])
        self.assertEqual(self.lists(), {"a": ["2"], "b": ["3"]})
        delete(self.db, [("lists", a["id"])])
        self.assertEqual(self.lists(), {"b": ["3"]})
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM list_items").fetchone()[0], 1)  # no items left behind
        db.close()


if __name__ == "__main__":
    unittest.main()
