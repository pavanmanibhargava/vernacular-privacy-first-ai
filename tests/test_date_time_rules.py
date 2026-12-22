"""Checks for src/date_time_rules.py. "Now" is fixed: Tuesday 22 December 2026, 10:00.

Run from the project root:
    python tests/test_date_time_rules.py
"""

import sys
import unittest
from datetime import date, datetime, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from date_time_rules import (Period, Repeat, TimeRange, look_up, understand_date, understand_repeat,  # noqa: E402
                             understand_time)

NOW = datetime(2026, 12, 22, 10, 0, 45)


class Base(unittest.TestCase):
    def ok(self, rule, cases: dict, *args):
        for text, value in cases.items():
            with self.subTest(text):
                got = rule(text, *args)
                self.assertEqual((got.status, got.value), ("ok", value), got.reason)

    def asks(self, rule, cases: dict, *args):
        """cases: text -> a piece of the reason."""
        for text, reason in cases.items():
            with self.subTest(text):
                got = rule(text, *args)
                self.assertEqual((got.status, got.value), ("ask", None), got.value)
                self.assertIn(reason, got.reason)


class TestDate(Base):
    def test_telugu_script(self):
        self.ok(understand_date, {
            "ఈరోజు": date(2026, 12, 22), "ఈ రోజు": date(2026, 12, 22), "నేటి": date(2026, 12, 22),
            "రేపు": date(2026, 12, 23), "రేపటికి": date(2026, 12, 23), "ఎల్లుండి": date(2026, 12, 24),
            "నిన్న": date(2026, 12, 21),
            "శుక్రవారం": date(2026, 12, 25), "గురువారానికి": date(2026, 12, 24), "సోమవారం రోజున": date(2026, 12, 28),
            "మార్చి ఐదవ తేదీన": date(2027, 3, 5), "ఐదవ మార్చికి": date(2027, 3, 5),
            "మార్చి ఇరవై ఏడున": date(2027, 3, 27), "జూలై పదికి": date(2027, 7, 10), "మార్చి 5న": date(2027, 3, 5),
            "మార్చి ఇరవై నాలుగు రెండు వేల పదిహేడుకి": date(2017, 3, 24),
            "రెండు రోజుల తరువాత": date(2026, 12, 24), "వారం తర్వాత": date(2026, 12, 29),
        }, NOW)

    def test_english_letters(self):
        self.ok(understand_date, {
            "repu": date(2026, 12, 23), "Repu": date(2026, 12, 23), "reepu": date(2026, 12, 23),
            "eeroju": date(2026, 12, 22), "ellundi": date(2026, 12, 24), "shukravaram": date(2026, 12, 25),
            "sukravaram": date(2026, 12, 25), "guruvaraniki": date(2026, 12, 24), "march aidava tedina": date(2027, 3, 5),
            "march iravai eduna": date(2027, 3, 27), "vache varam somavaram": date(2026, 12, 28),
        }, NOW)

    def test_english_words(self):
        self.ok(understand_date, {
            "tomorrow": date(2026, 12, 23), "టుమారో": date(2026, 12, 23), "friday": date(2026, 12, 25),
            "ఫ్రైడే": date(2026, 12, 25), "on 5th march": date(2027, 3, 5), "march twenty three": date(2027, 3, 23),
            "in 3 days": date(2026, 12, 25), "2 days from now": date(2026, 12, 24), "25/12": date(2026, 12, 25),
            "2027-01-05": date(2027, 1, 5), "mondayki": date(2026, 12, 28),
        }, NOW)

    def test_weekday_is_the_next_one_after_today(self):
        monday = datetime(2026, 12, 21, 10, 0)
        self.ok(understand_date, {t: date(2026, 12, 28) for t in ("సోమవారం", "వచ్చే సోమవారం", "next monday")}, monday)
        self.ok(understand_date, {"వచ్చే సోమవారం": date(2026, 12, 28), "వచ్చే బుధవారం": date(2026, 12, 23),
                                  "వచ్చే వారం బుధవారం": date(2026, 12, 30)}, NOW)
        self.asks(understand_date, {"ఈ మంగళవారం": "Today, or"}, NOW)  # today is a Tuesday

    def test_periods(self):
        self.ok(understand_date, {
            "ఈ వారం": Period(date(2026, 12, 21), date(2026, 12, 27)),
            "వచ్చేవారం": Period(date(2026, 12, 28), date(2027, 1, 3)),
            "ఈ వారాంతంలో": Period(date(2026, 12, 26), date(2026, 12, 27)),
            "next month": Period(date(2027, 1, 1), date(2027, 1, 31)),
            "ఫిబ్రవరిలో": Period(date(2027, 2, 1), date(2027, 2, 28)),
        }, NOW)

    def test_month_and_year_ends(self):
        self.ok(understand_date, {"రేపు": date(2027, 1, 1), "వచ్చే నెల": Period(date(2027, 1, 1), date(2027, 1, 31)),
                                  "ఒకటవ తేదీ": date(2027, 1, 1), "december 31": date(2026, 12, 31),
                                  "december 30": date(2027, 12, 30), "గురువారం": date(2027, 1, 7)},
                datetime(2026, 12, 31, 23, 50))
        self.ok(understand_date, {"రేపు": date(2028, 2, 29), "ఎల్లుండి": date(2028, 3, 1)}, datetime(2028, 2, 28, 9, 0))
        self.ok(understand_date, {"రేపు": date(2027, 3, 1)}, datetime(2027, 2, 28, 9, 0))
        self.asks(understand_date, {"నెల తర్వాత": "no day 31", "30వ తేదీ": "no day 30"}, datetime(2027, 1, 31, 9, 0))
        self.asks(understand_date, {"february 30": "no day 30", "february 29": "no day 29"}, NOW)

    def test_unclear(self):
        self.asks(understand_date, {
            "": "No date", "నెల": "Which month", "పధ్నాలుగు": "Is 14 a date", "05/06": "day/month or month/day",
            "బుధవారం మంగళవారం": "more than one date", "monday నుండి friday": "more than one date",
            "జనవరి ఒకటి మరియు జనవరి పన్నెండు": "more than one date", "రేపు సోమవారం": "do not match",
            "వచ్చే వారాంతం": "coming weekend", "ప్రతి ఆదివారం": "repeat", "march 20 నాలుగున": "more than one date",
            "కొన్ని రోజుల తర్వాత": "did not understand", "రేపు 7 గంటలకు": "has a time",
        }, NOW)
        self.assertEqual(understand_date(None, NOW).status, "ask")
        # The weekday agrees with the date, so this one is clear
        self.ok(understand_date, {"రేపు బుధవారం": date(2026, 12, 23), "wednesday december 23": date(2026, 12, 23)}, NOW)

    def test_near_match_is_only_suggested(self):
        for text, guess in {"రేబు": "రేపు", "tomorow": "tomorrow", "reppu": "repu"}.items():
            with self.subTest(text):
                got = understand_date(text, NOW)
                self.assertEqual((got.status, got.value), ("ask", None))
                self.assertIn(f'Did you mean "{guess}"', got.reason)
                self.assertEqual(got.options, (date(2026, 12, 23),))

    def test_time_word_in_the_date_is_reported(self):
        got = understand_date("రేపు రాత్రి", NOW)
        self.assertEqual(got.value, date(2026, 12, 23))
        self.assertIn("రాత్రి", got.note)


class TestTime(Base):
    def test_telugu_script(self):
        self.ok(understand_time, {
            "ఉదయం ఏడు": time(7), "ఉదయం 7 కి": time(7), "ఉదయం ఆరు గంటలకు": time(6), "సాయంత్రం ఐదున్నర": time(17, 30),
            "ఉదయం ఎనిమిది గంటల నలభై ఐదు నిముషాలు": time(8, 45), "రాత్రి తొమ్మిదిన్నరకు": time(21, 30),
            "మధ్యాహ్నం పన్నెండు": time(12), "మధ్యాహ్నం ఒంటిగంటకు": time(13), "రెండు పి. ఎం.": time(14),
            "పది ఏ. మ్.": time(10), "పది పీఎం": time(22), "ఐదు వందల ముప్పై పి.ఎం.": time(17, 30),
            "ఉదయం 7న్నర": time(7, 30), "తెల్లవారుఝాము మూడు": time(3),
        }, NOW)

    def test_english_letters(self):
        self.ok(understand_time, {
            "udayam 7": time(7), "udayam 7ki": time(7), "udhayam edunnara gantalaku": time(7, 30),
            "sayantram aidu gantalaki": time(17), "ratri enimidi": time(20), "madhyahnam onti ganta": time(13),
        }, NOW)

    def test_english_words(self):
        self.ok(understand_time, {
            "morning 7": time(7), "మార్నింగ్ సెవెన్": time(7), "7 am": time(7), "7:30pm": time(19, 30), "7.30 p.m.": time(19, 30),
            "evening six": time(18), "noon": time(12), "17:45": time(17, 45), "11 o'clock morning": time(11),
        }, NOW)

    def test_time_with_a_day(self):
        self.ok(understand_time, {
            "ఈ రాత్రి 8": datetime(2026, 12, 22, 20), "ఈరాత్రి ఎనిమిది": datetime(2026, 12, 22, 20),
            "iratri 8": datetime(2026, 12, 22, 20), "రేపు ఉదయం 7": datetime(2026, 12, 23, 7),
            "పది నిమిషాల్లో": datetime(2026, 12, 22, 10, 10), "అరగంటలో": datetime(2026, 12, 22, 10, 30),
            "ఒక గంట తర్వాత": datetime(2026, 12, 22, 11), "in 2 hours": datetime(2026, 12, 22, 12),
        }, NOW)
        self.ok(understand_time, {"అరగంటలో": datetime(2027, 1, 1, 0, 20)}, datetime(2026, 12, 31, 23, 50))

    def test_part_of_the_day_is_a_range(self):
        morning = TimeRange("morning", time(1), time(11, 59))
        afternoon = TimeRange("afternoon", time(12), time(17, 59))
        evening = TimeRange("evening", time(15), time(21, 59))
        night = TimeRange("night", time(19), time(23, 59))
        self.ok(understand_time, {
            "ఉదయం": morning, "ఉదయానికి": morning, "పొద్దున": morning, "udayam": morning, "morning": morning, "మార్నింగ్": morning,
            "మధ్యాహ్నం": afternoon, "madhyahnam": afternoon, "afternoon": afternoon,
            "సాయంత్రం": evening, "sayantram": evening, "ఈవినింగ్": evening,
            "రాత్రి": night, "రాత్రికి": night, "ratri": night, "night": night,
            "తెల్లవారుఝాము": TimeRange("dawn", time(1), time(6, 59)),
        }, NOW)

    def test_part_of_the_day_with_a_day(self):
        tonight = TimeRange("night", time(19), time(23, 59), date(2026, 12, 22))
        self.ok(understand_time, {
            "ఈ రాత్రి": tonight, "ఈరాత్రికి": tonight, "ee rathri": tonight, "today night": tonight,
            "రేపు ఉదయం": TimeRange("morning", time(1), time(11, 59), date(2026, 12, 23)),
        }, NOW)

    def test_a_time_said_with_a_part_is_inside_its_range(self):
        for part in ("ఉదయం", "మధ్యాహ్నం", "సాయంత్రం", "రాత్రి", "తెల్లవారుఝాము"):
            found = understand_time(part, NOW).value
            times = [r.value for h in range(1, 13) if (r := understand_time(f"{part} {h}:30", NOW)).status == "ok"]
            self.assertTrue(times)
            for t in times:
                with self.subTest(part, t=t):
                    self.assertTrue(found.start <= t <= found.end)

    def test_no_morning_or_evening_asks_am_or_pm(self):
        for text, options in {"7": (time(7), time(19)), "ఏడు గంటలకు": (time(7), time(19)),
                              "ఐదున్నర": (time(5, 30), time(17, 30)), "aidunnara": (time(5, 30), time(17, 30)),
                              "7:30": (time(7, 30), time(19, 30)), "పన్నెండు": (time(0), time(12))}.items():
            with self.subTest(text):
                got = understand_time(text, NOW)
                self.assertEqual((got.status, got.value, got.options), ("ask", None, options))
                self.assertIn("AM or", got.reason)

    def test_unclear(self):
        self.asks(understand_time, {
            "": "No time", "ఉదయం మరియు సాయంత్రం": "more than one time", "ఉదయం రాత్రి": "more than one part",
            "pm": "What time PM", "రేపు": "This is a day",
            "రాత్రి పన్నెండు": "between two days", "అర్ధరాత్రి": "between two days", "12 am": "between two days",
            "రాత్రి 2": "does not fit", "ఉదయం 8 pm": "does not fit", "25:00": "not a clock time",
            "రెండు నాలుగు పి. మ్.": "two numbers", "8 10 am": "two numbers",
            "ఎనిమిది ఏ. ఎం. ఐదు పి. ఎం.": "more than one time", "6 నుండి 7 పి. ఎం.": "more than one time",
            "పది నిమిషాల": "length of time", "ఒక గంట": "One hour, or 1", "గంట ముందు": "Before what",
            "ఐదు గంటల తరవాత": "or after 5 o'clock", "లంచ్ తర్వాత": "did not understand",
            "వారాంతంలో": "about days", "తదుపరి మూడు గంటలలో": "not this combination",
        }, NOW)


class TestRepeat(Base):
    def test_all_styles(self):
        daily, friday = Repeat("day"), Repeat("week", weekdays=(4,))
        self.ok(understand_repeat, {
            "ప్రతిరోజూ": daily, "ప్రతి రోజు": daily, "prathi roju": daily, "everyday": daily, "ఎవ్రీడే": daily,
            "ప్రతి శుక్రవారం": friday, "prati sukravaram": friday, "every friday": friday, "శుక్రవారాల్లో": friday,
            "ప్రతి వారం": Repeat("week"), "monthly": Repeat("month"), "వార్షిక": Repeat("year"),
            "ప్రతి రెండు రోజులకు": Repeat("day", 2), "every other thursday": Repeat("week", 2, (3,)),
            "every monday and wednesday": Repeat("week", weekdays=(0, 2)),
            "ప్రతి నెల మొదటి తారీకు": Repeat("month", day=1),
            "నెలలో ప్రతి రెండవ శుక్రవారం": Repeat("month", weekdays=(4,), nth=2),
            "every year march 5": Repeat("year", day=5, month=3),
        })
        self.assertEqual(understand_repeat(None), understand_repeat(""))
        self.assertEqual((understand_repeat(None).status, understand_repeat(None).value), ("ok", None))

    def test_unclear(self):
        self.asks(understand_repeat, {
            "రిపీట్": "How often", "రెండు వారాల": "How often", "ప్రతి ఉదయం": "What time in the morning",
            "సోమవారం": "Every week, or only once", "నెల మొదటి సోమవారం": "Every month, or only once",
            "every 0 days": "does not fit", "ప్రతి ఇతర గురువారం": "did not understand",
        })


class TestSpokenHours(unittest.TestCase):
    def test_at_seven(self):
        """ఏడింటికి: how people say "at seven". Common in voice commands."""
        for text, hour in {"ఉదయం ఏడింటికి": 7, "ఉదయం ఎనిమిదింటికి": 8, "ఉదయం పదింటికి": 10, "సాయంత్రం ఆరింటికి": 18,
                           "sayantram aidintiki": 17, "udayam enimidintiki": 8}.items():
            with self.subTest(text):
                self.assertEqual(understand_time(text, NOW).value, time(hour))
        self.assertEqual(understand_time("ఏడింటికి", NOW).options, (time(7), time(19)))  # AM or PM?
        for home in ("ఇంటికి", "intiki"):  # "to home" is not a time
            self.assertEqual((look_up(home), understand_time(home, NOW).status), (None, "ask"))


if __name__ == "__main__":
    unittest.main()
