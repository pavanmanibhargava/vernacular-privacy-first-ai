"""From the model's raw answer to a record that is ready to save. No screen code and no model here.

1. read_answer()    checks the JSON: allowed intent, right fields, only words the user really said
2. missed_words()   finds date, time and repeat words the user said but the model left out
3. make_draft()     runs the date and time rules and fills a Draft
4. open_questions() lists what is still missing or unclear. The app shows each as a question with
                    buttons, and Save stays off until the list is empty.
A button press calls put(), and an edit in the form calls edit(). Both only change the Draft.
Query and remove commands do not make a Draft: see search.py.
"""

import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

from date_time_rules import (Period, Repeat, Result, TimeRange, Token, key, look_up, next_weekday, show, split_joined, tidy,
                             understand_date, understand_repeat, understand_time)
from search import same_text, similar, telling_words

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from build_dataset import GROUP_FIELDS  # noqa: E402  the fields of each intent (docs/schema.md)
from score import clean, parse_prediction  # noqa: E402

INTENTS = {f"alarm_{a}" for a in ("set", "query", "remove")} | {f"calendar_{a}" for a in ("set", "query", "remove")} | {
    "lists_createoradd", "lists_query", "lists_remove", "unsupported"}
CAN_SAVE = ("alarm_set", "calendar_set", "lists_createoradd")

PUNCTUATION = ".,!?;:\"'()"
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class Question:
    field: str           # "date", "time", "repeat", "title", "list" or "items"
    text: str
    options: tuple = ()  # (label on the button, value)


ALL_DAY = "all day"
ONCE = "once"
NO = "no"
ONLY_LIST = "only the list"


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
    list_name: str = ""
    items: str = ""                               # several items are separated by commas
    list_sure: bool = False                       # the user chose between a similar list and a new one
    only_list: bool = False                       # make the list without any item
    missed: list = field(default_factory=list)    # date, time and repeat words that are in no field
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


# ---------------------------------------------------------------- 2. words the model left out

REPEAT_WORDS = {"every", "daily", "weekly", "monthly", "yearly"}
ALWAYS = REPEAT_WORDS | {"day", "weekday", "weekend", "month", "part", "figures", "half", "half_hour", "hour_and_half"}
UNITS = {"uday", "week", "umonth", "uyear", "hour", "minute"}
# These mean a date or time only next to another such word: "ఈ వారం", but not "ఈ ఈవెంట్"
SOMETIMES = {"this", "next", "last", "after", "before", "dateword", "oclock", "num", "ord", "ampm"} | UNITS


def said_tokens(said: str) -> list[tuple[str, list[Token]]]:
    """Each word of the sentence with its date or time meaning, or an empty list for other words."""
    out = []
    for word in tidy(said).split():
        word = word.strip(PUNCTUATION)
        if word in ("am", "pm"):
            tokens = [Token("ampm", word, word)]
        elif m := re.fullmatch(r"(\d+)(#?)", word):
            tokens = [Token("ord" if m[2] else "num", int(m[1]), word, digits=True)]
        elif re.fullmatch(r"\d+(?:[:./-]\d+){1,2}", word):
            tokens = [Token("figures", word, word)]
        else:
            hit = look_up(word)
            tokens = [hit] if hit else split_joined(word) or []
        out.append((word.replace("#", "th"), tokens))
    return out


def counts(tokens: list[Token], before: set, after: set) -> bool:
    """Is this word surely about a date, time or repeat? before and after are the neighbours' kinds."""
    kinds = {t.kind for t in tokens}
    if kinds & ALWAYS:
        return True
    if kinds & {"this", "next", "last"}:
        return bool(after & (UNITS | {"weekday", "weekend", "part"}))
    if "ampm" in kinds:
        return bool(before & {"num", "figures", "half"})
    if "ord" in kinds:
        return tokens[0].digits or bool((before | after) & {"month", "dateword"})
    if "num" in kinds:  # "a" and "ఒక" are usually not the number 1
        return tokens[0].digits or tokens[0].value > 1
    return False


def repeat_at(words: list[tuple[str, list[Token]]], n: int) -> tuple[Repeat, int] | None:
    """(repeat, where it ends) for the longest repeat that starts at word n: "ప్రతి సోమవారం మరియు బుధవారం"."""
    if any(t.kind in REPEAT_WORDS or t.kind == "weekday" and t.plural for t in words[n][1]):
        for stop in range(min(len(words), n + 6), n, -1):
            if (result := understand_repeat(" ".join(w for w, _ in words[n:stop]))).status == "ok":
                return result.value, stop
    return None


def split_repeat(text: str) -> tuple[Repeat | None, str, str]:
    """(repeat, its words, the other words) of a date_text. The model sometimes puts ప్రతి రోజు there."""
    if (whole := understand_repeat(text)).status == "ok":
        return whole.value, text, ""
    words = said_tokens(text)
    for n in range(len(words)):
        if hit := repeat_at(words, n):
            repeat, stop = hit
            return repeat, " ".join(w for w, _ in words[n:stop]), " ".join(w for w, _ in words[:n] + words[stop:])
    return None, "", text


def missed_words(fields: dict, said: str) -> tuple[list[str], Repeat | None, str]:
    """(missed words, the repeat they ask for or None, the words of that repeat).

    fields holds the model's *_text values. Each word in them covers one word of the sentence, so
    a word said twice must be there twice. గంటలకు alone is not reported: only the number matters.
    """
    copied = [w.strip(PUNCTUATION).replace("#", "th") for v in fields.values() if v for w in tidy(v).split()]
    words = said_tokens(said)
    missed = []
    for word, _ in words:
        found = next((c for c in copied if c == word), None) or next((c for c in copied if c and word.startswith(c)), None)
        missed.append(found is None)
        if found:
            copied.remove(found)

    kinds = [{t.kind for t in tokens} for _, tokens in words]
    phrases, repeat, repeat_words, at = [], None, "", 0
    while at < len(words):
        end = at
        while end < len(words) and missed[end] and kinds[end] & (ALWAYS | SOMETIMES):
            end += 1
        if any(counts(words[n][1], kinds[n - 1] if n else set(), kinds[n + 1] if n + 1 < len(words) else set())
               for n in range(at, end)):
            phrases.append(" ".join(w for w, _ in words[at:end]))
        for n in range(at, end):
            if repeat is None and (hit := repeat_at(words, n)):
                repeat, repeat_words = hit[0], " ".join(w for w, _ in words[n:hit[1]])
        at = max(end, at + 1)
    return phrases, repeat, repeat_words


# ---------------------------------------------------------------- 3. the draft

def make_draft(answer: dict, said: str, now: datetime, notes: list[str] = ()) -> Draft:
    d = Draft(answer["intent"], said, words={k: v for k, v in answer.items() if k != "intent" and v}, notes=list(notes))
    d.title, d.people, d.place = (answer.get(f"{f}_text") or "" for f in ("event", "people", "place"))
    d.list_name, d.items = (answer.get(f"{f}_text") or "" for f in ("list", "item"))
    if not telling_words(d.list_name):  # "my list" does not say which list
        d.list_name = ""
    if text := answer.get("repeat_text"):
        use(d, "repeat", understand_repeat(text), now)
    if text := answer.get("date_text"):
        # A repeat in the date field is not a date: ask about it, and read only the other words as a date
        repeat, words, text = split_repeat(text)
        if repeat:
            ask_repeat(d, repeat, words)
        if text:
            use(d, "date", understand_date(text, now), now)
    if text := answer.get("time_text"):
        use(d, "time", understand_time(text, now), now)
    d.missed, repeat, words = missed_words(d.words, said)
    if repeat:
        ask_repeat(d, repeat, words)
    return d


def ask_repeat(d: Draft, repeat: Repeat, words: str) -> None:
    """Repeat words outside repeat_text are only a question: the user may want it once."""
    if repeat != d.repeat and d.intent in ("alarm_set", "calendar_set"):
        name = repeat_label(repeat)
        d.unclear["repeat"] = Question("repeat", f'You said "{words}". Repeat {name[0].lower()}{name[1:]}?',
                                       (("Yes", repeat), ("No", NO)))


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
    buttons = tuple((label(v), v) for v in options)
    d.unclear[name] = Question(name, result.reason, buttons + ((("Only once", ONCE),) if name == "repeat" else ()))


def put(d: Draft, name: str, value, now: datetime) -> None:
    """Accept a value from the rules or from a button. It may still lead to a next question."""
    d.unclear.pop(name, None)
    if name == "list":
        d.list_name, d.list_sure = value, True
    elif value == ONLY_LIST:
        d.only_list = True
    elif value == NO:
        pass  # the user looked at the question and wants no change
    elif value == ALL_DAY:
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
    if name == "list_name":
        d.list_sure = d.only_list = False


# ---------------------------------------------------------------- 4. what is still open

def needs_day(repeat: Repeat | None) -> bool:
    """Every day or every Friday needs no first day. Once, "every week" or "every 2 days" does."""
    if repeat is None or repeat.every > 1:
        return True
    return repeat.unit != "day" and not repeat.weekdays and repeat.day is None


def list_questions(d: Draft, lists: list[str]) -> list[Question]:
    """lists: the names of the lists that are already saved."""
    name, asks = d.list_name.strip(), []
    known = any(same_text(name, x) for x in lists)
    if not name:
        asks.append(Question("list", "Which list?", tuple((x, x) for x in lists)))
    elif not known and not d.list_sure and (close := [x for x in lists if similar(name, x)]):
        asks.append(Question("list", f'You already have a list like "{name}". Which one?',
                             tuple((f"Use {x}", x) for x in close) + ((f"New list {name}", name),)))
    if not split_items(d.items) and (known or not d.only_list):
        asks.append(Question("items", "What should I add?",
                             () if known or not name else (("Nothing, only make the list", ONLY_LIST),)))
    return asks


def split_items(text: str) -> list[str]:
    return [x.strip() for x in text.split(",") if x.strip()]


def open_questions(d: Draft, now: datetime, lists: list[str] = ()) -> list[Question]:
    if d.intent not in CAN_SAVE:
        return []
    if d.intent == "lists_createoradd":
        return list_questions(d, lists)
    today, tomorrow = now.date(), now.date() + timedelta(days=1)
    asks = []
    if d.intent == "calendar_set" and not d.title.strip():
        asks.append(Question("title", "What is the event? Type it in the form below."))
    if "repeat" in d.unclear:
        asks.append(d.unclear["repeat"])
    if "date" in d.unclear:
        asks.append(d.unclear["date"])
    elif d.day is None and "repeat" not in d.unclear and needs_day(d.repeat):  # every day needs no day: ask that first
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
    if not asks and d.day and d.repeat and d.repeat.unit == "week" and d.repeat.weekdays \
            and d.day.weekday() not in d.repeat.weekdays:
        first = min(next_weekday(d.day, w) for w in d.repeat.weekdays)
        asks.append(Question("date", f"{label(d.day)} is not one of the repeating days. Starting on which day?",
                             ((label(first), first),)))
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
