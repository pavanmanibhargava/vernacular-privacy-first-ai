"""Find saved records for query and remove commands. No screen code, no model and no database here.

make_search()  turns the model's answer into a Search: which days, which times, which words
find()         picks the records that fit. Repeating records are found on every day they repeat.
find_lists()   the same for lists and their items

Finding is deliberately generous: showing one record too many is better than hiding one. If the
words fit nothing, the other records of that time are shown with a note. Nothing is ever deleted
here: the user ticks the records and confirms.
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import lru_cache

from date_time_rules import (ENDINGS, Period, Repeat, TimeRange, key, loose, read_csv, understand_date,
                             understand_repeat, understand_time)

ANY_DAY = "any day"
ANY_REPEAT = "any repeat"


# ---------------------------------------------------------------- comparing words

@lru_cache(maxsize=1)
def same_words() -> dict:
    """Different ways to write one word -> one of them, from the mapping files: మీటింగ్, సమావేశం -> meeting."""
    same = {}
    for name, main in (("english_words.csv", 1), ("swaps.csv", 1)):
        for row in read_csv(name):
            for form in row:
                same.setdefault(key(form), key(row[main]))
    for telugu, *spellings in read_csv("spellings.csv"):
        for form in filter(None, spellings):
            same.setdefault(key(form), same.get(key(telugu), key(telugu)))
    return same


def main_form(word: str) -> str:
    """The word in its main form, with a grammar ending removed if that gives a known word."""
    same, word = same_words(), key(word)
    if word in same:
        return same[word]
    for ending, put_back, _, _ in ENDINGS:
        if word.endswith(ending) and (stem := word[:-len(ending)] + put_back) in same:
            return same[stem]
    return word


def split_words(text: str) -> list[str]:
    return [w for w in re.split(r"[\s.,!?;:\"'()]+", text) if w]


def word_fits(a: str, b: str) -> bool:
    """సమావేశాన్ని fits సమావేశం: the same main form, or almost all of the shorter word is the same start.
    The words as typed are compared too: పాలు has the main form milk, but పాలను is not in the files."""
    for x, y in ((loose(main_form(a)), loose(main_form(b))), (loose(key(a)), loose(key(b)))):
        start = 0
        while start < min(len(x), len(y)) and x[start] == y[start]:
            start += 1
        if x == y or start >= max(3, 0.75 * min(len(x), len(y))):
            return True
    return False


# Words that only say "an event" or "a list", not which one
GENERAL = ("event", "events", "calendar", "reminder", "reminders", "list", "lists", "ఈవెంట్లు", "జాబితా", "రిమైండర్")


def telling_words(text: str) -> list[str]:
    return [w for w in split_words(text) if not any(main_form(w) == main_form(g) for g in GENERAL)]


def similar(a: str, b: str) -> bool:
    """Does any telling word of a fit one of b?"""
    return any(word_fits(x, y) for x in telling_words(a) for y in telling_words(b))


def same_text(a: str, b: str) -> bool:
    return " ".join(key(a).split()) == " ".join(key(b).split())


# ---------------------------------------------------------------- what the user is looking for

@dataclass
class Search:
    intent: str                 # alarm_query, calendar_remove, lists_query, ...
    said: str
    days: Period | None = None
    times: tuple = ()           # (first, last) pairs; a record must be inside one of them
    repeat: object = None       # a Repeat, or ANY_REPEAT
    text: dict = field(default_factory=dict)     # title, people, place, list or item -> words
    question: object = None     # a (text, options) pair when the day is unclear
    notes: list = field(default_factory=list)
    missed: list = field(default_factory=list)

    @property
    def table(self) -> str:
        return {"alarm": "alarms", "calendar": "events", "lists": "lists"}[self.intent.split("_")[0]]

    @property
    def removing(self) -> bool:
        return self.intent.endswith("_remove")


def make_search(answer: dict, said: str, now: datetime, notes: list[str] = (), missed: list[str] = ()) -> Search:
    s = Search(answer["intent"], said, notes=list(notes), missed=list(missed))
    names = {"event_text": "title", "people_text": "people", "place_text": "place", "list_text": "list", "item_text": "item"}
    s.text = {names[k]: v for k, v in answer.items() if k in names and v}
    if text := answer.get("repeat_text"):
        result = understand_repeat(text)
        s.repeat = result.value if result.status == "ok" else ANY_REPEAT
    if text := answer.get("date_text"):
        result = understand_date(text, now)
        if result.status == "ok":
            put_days(s, result.value)
        else:
            s.question = (result.reason, result.options)
    if text := answer.get("time_text"):
        put_time(s, understand_time(text, now))
    return s


def put_days(s: Search, value) -> None:
    """A day from the rules or from a button."""
    s.question = None
    if value == ANY_DAY:
        s.days = None
    elif isinstance(value, Repeat):
        s.repeat = value
    elif isinstance(value, Period):
        s.days = value
    else:
        day = value.date() if isinstance(value, datetime) else value
        s.days = Period(day, day)


def put_time(s: Search, result) -> None:
    values = (result.value,) if result.status == "ok" else result.options
    values = [v for v in values if isinstance(v, (time, datetime, TimeRange))]
    if not values:
        s.notes.append(f"I did not use the time: {result.reason}")
        return
    if len(values) > 1:  # "7" can be AM or PM: when looking, both are fine
        s.notes.append("The time was not clear, so I looked for each possible one.")
    said_day = None
    for v in values:
        if isinstance(v, TimeRange):
            s.times += ((v.start, v.end),)
            said_day = v.day or said_day
        elif isinstance(v, datetime):
            s.times += ((v.time(), v.time()),)
            said_day = v.date()
        else:
            s.times += ((v, v),)
    if said_day and s.days is None and s.question is None:
        put_days(s, said_day)
    elif said_day and s.days and not s.days.start <= said_day <= s.days.end:
        s.question = ("You said two different days. Which one?", (s.days.start, said_day))


# ---------------------------------------------------------------- does a record fit?

def occurs_on(record: dict, day: date) -> bool:
    """Is this alarm or event on this day? A repeat starts on its first day, or on the day it was saved."""
    repeat = record["repeat"]
    if repeat is None:
        return record["date"] == day
    first = record["date"] or datetime.fromisoformat(record["created_at"]).date()
    if day < first:
        return False
    months = (day.year - first.year) * 12 + day.month - first.month
    if repeat.unit == "day":
        return (day - first).days % repeat.every == 0
    if repeat.unit == "week":
        weeks = (day - timedelta(days=day.weekday()) - (first - timedelta(days=first.weekday()))).days // 7
        return day.weekday() in (repeat.weekdays or (first.weekday(),)) and weeks % repeat.every == 0
    if repeat.unit == "month":
        if months % repeat.every:
            return False
        if repeat.nth:
            return day.weekday() in repeat.weekdays and (day.day - 1) // 7 + 1 == repeat.nth
        return day.day == (repeat.day or first.day)
    return (day.month, day.day) == (repeat.month or first.month, repeat.day or first.day) \
        and (day.year - first.year) % repeat.every == 0


def day_fits(s: Search, record: dict) -> bool:
    if s.days is None:
        return True
    length = (s.days.end - s.days.start).days
    return any(occurs_on(record, s.days.start + timedelta(days=n)) for n in range(length + 1))


def time_fits(s: Search, record: dict) -> bool:
    if not s.times:
        return True
    if record["time"] is None:  # all day: part of "morning", but not "at 7:00"
        return any(first != last for first, last in s.times)
    return any(first <= record["time"] <= last for first, last in s.times)


def repeat_fits(s: Search, record: dict) -> bool:
    if s.repeat is None:
        return True
    saved = record["repeat"]
    if saved is None or s.repeat == ANY_REPEAT:
        return saved is not None
    return saved.unit == s.repeat.unit and (not s.repeat.weekdays or bool(set(s.repeat.weekdays) & set(saved.weekdays)))


def find(s: Search, records: list[dict]) -> tuple[list[dict], str]:
    """(records that fit, note for the user)."""
    fitting = [r for r in records if day_fits(s, r) and time_fits(s, r) and repeat_fits(s, r)]
    wanted = {name: words for name, words in s.text.items() if telling_words(words)}
    if not wanted:
        return fitting, ""
    by_words = [r for r in fitting if all(similar(words, r.get(name) or "") for name, words in wanted.items())]
    if by_words or not fitting:
        return by_words, ""
    return fitting, f'I found nothing for "{" ".join(wanted.values())}". These are the others I found.'


def find_lists(s: Search, lists: list[dict]) -> tuple[list[dict], str]:
    """lists: [{"id", "name", "items": [{"id", "item"}]}]. The result has the same form."""
    name, item = s.text.get("list", ""), s.text.get("item", "")
    found, notes = lists, []
    if telling_words(name):
        found = [x for x in lists if same_text(name, x["name"])] or [x for x in lists if similar(name, x["name"])]
        if not found and lists:
            found = lists
            notes.append(f'I found no list called "{name}". These are all your lists.')
    if telling_words(item):
        with_item = [{**x, "items": fits} for x in found if (fits := [i for i in x["items"] if similar(item, i["item"])])]
        if with_item:
            found = with_item
        elif found:
            notes.append(f'I did not find "{item}".')
    return found, " ".join(notes)
