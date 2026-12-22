"""From the model's raw answer to a record that is ready to save. No screen code and no model here.

1. read_answer()    checks the JSON: allowed intent, right fields, only words the user really said
2. make_draft()     runs the date and time rules and fills a Draft
3. open_questions() lists what is still missing or unclear. The app shows each as a question with
                    buttons, and Save stays off until the list is empty.
A button press calls put(), and an edit in the form calls edit(). Both only change the Draft.
"""

import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

from date_time_rules import (Period, Repeat, Result, TimeRange, key, show, understand_date, understand_repeat,
                             understand_time)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from build_dataset import GROUP_FIELDS  # noqa: E402  the fields of each intent (docs/schema.md)
from score import clean, parse_prediction  # noqa: E402

INTENTS = {f"alarm_{a}" for a in ("set", "query", "remove")} | {f"calendar_{a}" for a in ("set", "query", "remove")} | {
    "lists_createoradd", "lists_query", "lists_remove", "unsupported"}
CAN_SAVE = ("alarm_set", "calendar_set")  # step 1 of the app: the others come later

PUNCTUATION = ".,!?;:\"'()"
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class Question:
    field: str           # "date", "time", "repeat" or "title"
    text: str
    options: tuple = ()  # (label on the button, value)


ALL_DAY = "all day"
ONCE = "once"


@dataclass
class Draft:
    intent: str
    said: str
    words: dict = field(default_factory=dict)     # the user's own words for each field
    day: date | None = None
    at: time | None = None
    all_day: bool = False
    repeat: Repeat | None = None
    title: str = ""
    people: str = ""
    place: str = ""
    unclear: dict = field(default_factory=dict)   # field -> Question from the rules, not answered yet
    notes: list = field(default_factory=list)     # small remarks to show the user


# ---------------------------------------------------------------- 1. the model's answer

def read_answer(raw: str, said: str) -> tuple[dict, list[str]] | None:
    """(checked answer, notes), or None if the answer cannot be used at all."""
    answer = parse_prediction(raw)
    if answer is None or answer.get("intent") not in INTENTS:
        return None
    checked, notes = {"intent": answer["intent"]}, []
    spoken = [w.strip(PUNCTUATION) for w in key(said).split()]
    for name in GROUP_FIELDS.get(answer["intent"].split("_")[0], ()):
        value = clean(answer.get(name))
        if value is not None and not isinstance(value, str):
            return None
        # The model must copy. A word the user never said is invented, so the field is emptied.
        # "7" is fine for "7ki": the start of a spoken word is enough.
        if value and not all(any(s.startswith(w.strip(PUNCTUATION)) for s in spoken) for w in key(value).split()):
            notes.append(f'I ignored "{value}" because you did not say it.')
            value = None
        checked[name] = value
    return checked, notes


# ---------------------------------------------------------------- 2. the draft

def make_draft(answer: dict, said: str, now: datetime, notes: list[str] = ()) -> Draft:
    d = Draft(answer["intent"], said, words={k: v for k, v in answer.items() if k != "intent" and v}, notes=list(notes))
    d.title, d.people, d.place = (answer.get(f"{f}_text") or "" for f in ("event", "people", "place"))
    if text := answer.get("repeat_text"):
        use(d, "repeat", understand_repeat(text), now)
    if text := answer.get("date_text"):
        use(d, "date", understand_date(text, now), now)
    if text := answer.get("time_text"):
        use(d, "time", understand_time(text, now), now)
    return d


def use(d: Draft, name: str, result: Result, now: datetime) -> None:
    """Put one result of the date and time rules into the draft."""
    if result.note:
        d.notes.append(result.note)
    if result.status == "ok":
        put(d, name, result.value, now)
        return
    options = result.options
    if name == "time" and options == (time(0),) and d.day:
        # Midnight: offer both nights with their full dates
        options = (datetime.combine(d.day, time(0)), datetime.combine(d.day + timedelta(days=1), time(0)))
    d.unclear[name] = Question(name, result.reason, tuple((label(v), v) for v in options))


def put(d: Draft, name: str, value, now: datetime) -> None:
    """Accept a value from the rules or from a button. It may still lead to a next question."""
    d.unclear.pop(name, None)
    if value == ALL_DAY:
        d.all_day, d.at = True, None
    elif value == ONCE:
        d.repeat = None
    elif isinstance(value, Repeat):
        d.repeat = value
    elif isinstance(value, Period):
        days = [value.start + timedelta(days=n) for n in range((value.end - value.start).days + 1)]
        days = [x for x in days if x >= now.date()]
        # A week becomes one button per day. A month is too long: the user picks in the form.
        d.unclear["date"] = Question("date", "Which day?", tuple((label(x), x) for x in days) if len(days) <= 7 else ())
    elif isinstance(value, TimeRange):
        if value.day:
            put_day(d, value.day)
        d.unclear["time"] = Question("time", f"What time in the {value.part}?")
    elif isinstance(value, datetime):  # before date: a datetime is also a date
        d.at, d.all_day = value.time(), False
        if name == "time":
            put_day(d, value.date())
    elif isinstance(value, date):
        d.day = value
    elif isinstance(value, time):
        d.at, d.all_day = value, False
    else:
        raise TypeError(f"cannot use {value!r}")


def put_day(d: Draft, day: date) -> None:
    """A day that came with the time, such as "tonight". It must not silently replace another day."""
    midnight_choice = d.at == time(0) and d.day and day == d.day + timedelta(days=1)
    if d.day and d.day != day and not midnight_choice:
        d.unclear["date"] = Question("date", "You said two different days. Which one?",
                                     tuple((label(x), x) for x in sorted({d.day, day})))
    else:
        d.day = day


def edit(d: Draft, name: str, value) -> None:
    """The user changed a field in the form: that answers any question about it."""
    d.unclear.pop({"day": "date", "at": "time", "all_day": "time"}.get(name, name), None)
    setattr(d, name, value)
    if name == "all_day" and value:
        d.at = None
    if name == "at" and value is not None:
        d.all_day = False


# ---------------------------------------------------------------- 3. what is still open

def needs_day(repeat: Repeat | None) -> bool:
    """Every day or every Friday needs no first day. Once, "every week" or "every 2 days" does."""
    if repeat is None or repeat.every > 1:
        return True
    return repeat.unit != "day" and not repeat.weekdays and repeat.day is None


def open_questions(d: Draft, now: datetime) -> list[Question]:
    if d.intent not in CAN_SAVE:
        return []
    today, tomorrow = now.date(), now.date() + timedelta(days=1)
    asks = []
    if d.intent == "calendar_set" and not d.title.strip():
        asks.append(Question("title", "What is the event? Type it in the form below."))
    if "repeat" in d.unclear:
        q = d.unclear["repeat"]
        asks.append(Question("repeat", q.text, q.options + (("Only once", ONCE),)))
    if "date" in d.unclear:
        asks.append(d.unclear["date"])
    elif d.day is None and needs_day(d.repeat):
        asks.append(Question("date", "Which day?" if d.repeat is None else "Starting on which day?",
                             ((f"Today, {label(today)}", today), (f"Tomorrow, {label(tomorrow)}", tomorrow))))
    all_day = (("All day", ALL_DAY),) if d.intent == "calendar_set" else ()
    if d.intent == "alarm_set" and d.all_day:
        asks.append(Question("time", "What time?"))
    elif "time" in d.unclear:
        q = d.unclear["time"]
        asks.append(Question("time", q.text, q.options))
    elif d.at is None and not d.all_day:
        asks.append(Question("time", "What time?", all_day))
    if not asks and d.day and d.repeat is None:
        if d.day < today:
            asks.append(Question("date", f"{label(d.day)} has already passed. Which day?"))
        elif d.at and datetime.combine(d.day, d.at) <= now:
            asks.append(Question("date", f"{label(d.day)}, {label(d.at)} has already passed. Which day?",
                                 ((f"Tomorrow, {label(tomorrow)}", tomorrow),)))
    return asks


# ---------------------------------------------------------------- words for the screen

def label(value) -> str:
    if value is None:
        return "Never"
    if isinstance(value, Repeat):
        return repeat_label(value)
    if isinstance(value, Period):
        return f"{label(value.start)} to {label(value.end)}"
    if isinstance(value, datetime):
        return f"{label(value.date())}, {show(value.time())}"
    if isinstance(value, date):
        return f"{value:%a} {value.day} {value:%b %Y}"
    if isinstance(value, time):
        return show(value)
    return str(value)


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def repeat_label(r: Repeat) -> str:
    days = " and ".join(WEEKDAYS[w] for w in r.weekdays)
    if r.nth:
        return f"The {ordinal(r.nth)} {days} of every month"
    if r.month and r.day:
        return f"Every year on {date(2024, r.month, r.day):%d %B}"
    text = f"Every {r.unit}" if r.every == 1 else f"Every {r.every} {r.unit}s"
    if days:
        return f"Every {days}" if r.every == 1 else f"{text} on {days}"
    return f"{text} on the {ordinal(r.day)}" if r.day else text
