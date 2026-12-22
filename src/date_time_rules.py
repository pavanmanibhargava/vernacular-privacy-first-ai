"""Turn the model's date_text, time_text and repeat_text into real dates, times and repeat rules.

Plain rules, no model. Three steps, the same for every field:

1. WORDS   Each word is looked up and becomes a meaning: రేపు, repu, tomorrow -> ("day", 1).
           The words are in data/mappings/date_time_words.csv plus the three older mapping files.
2. SHAPE   The meanings in order make a shape: "మార్చి ఐదవ" -> "month ord".
3. RULES   Only a shape listed in this file is accepted, and it must use up every word.
           Anything else is a question for the user. Nothing is skipped silently.

    from date_time_rules import understand_date, understand_time, understand_repeat
    understand_date("రేపు", now)      -> Result(status="ok", value=date(...))
    understand_time("7 గంటలకు", now)  -> Result(status="ask", reason="7:00 AM or 7:00 PM?",
                                                options=(time(7, 0), time(19, 0)))

"now" is always passed in, so tests can use a fixed date. The app must show the result to the
user before saving. Options are suggestions for the user to pick from: never use one automatically.
"""

import csv
import re
from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

MAPPINGS = Path(__file__).resolve().parent.parent / "data" / "mappings"


# ---------------------------------------------------------------- results

@dataclass(frozen=True)
class Period:
    """Several days, such as "this week". Both ends are included. A week is Monday to Sunday."""
    start: date
    end: date


@dataclass(frozen=True)
class TimeRange:
    """A part of the day with no hour, such as "morning". Both ends are included.
    Good for finding records. To set an alarm or event, the app must still ask for the hour."""
    part: str                  # "morning", "afternoon", ...
    start: time
    end: time
    day: date | None = None    # known for "tonight" (ఈ రాత్రి)


@dataclass(frozen=True)
class Repeat:
    """unit is day, week, month or year. every=2 with unit="week" means every 2 weeks."""
    unit: str
    every: int = 1
    weekdays: tuple = ()       # 0 = Monday ... 6 = Sunday
    nth: int | None = None     # 2 with weekdays=(4,) and unit="month": the 2nd Friday of the month
    day: int | None = None     # day of the month
    month: int | None = None


@dataclass(frozen=True)
class Result:
    status: str                # "ok" or "ask"
    value: object = None       # date, Period, time, datetime (time and day both known), TimeRange or Repeat
    reason: str = ""           # why we ask
    options: tuple = ()        # answers the user may pick from
    note: str = ""             # something in the text that belongs to another field


class Ask(Exception):
    """Raised by any rule that cannot be sure. Becomes Result(status="ask")."""

    def __init__(self, reason: str, *options):
        super().__init__(reason)
        self.reason, self.options = reason, options


# ---------------------------------------------------------------- step 1: words

@dataclass(frozen=True)
class Token:
    kind: str                  # "num", "weekday", "part", "hour", ...
    value: object = None
    word: str = ""
    end: str = ""              # what the ending said: "to" (కి, కు), "on" (న), "in" (లో), "of", "obj"
    plural: bool = False
    digits: bool = False       # typed as 7, not as a word


# (ending, what to put back, meaning, plural). Tried in this order, longest first.
ENDINGS = [
    # words ending in ం change before an ending: వారం -> వారానికి, వారాలు
    ("ాలలో", "ం", "in", True), ("ాల్లో", "ం", "in", True), ("ాలకు", "ం", "to", True), ("ాలకి", "ం", "to", True),
    ("ానికి", "ం", "to", False), ("ాన్ని", "ం", "obj", False), ("ాలు", "ం", "", True), ("ాల", "ం", "of", True),
    ("ాన", "ం", "on", False), ("పు", "ం", "of", False),
    # "at seven" in speech: ఏడు -> ఏడింటికి, ఎనిమిది -> ఎనిమిదింటికి
    ("ింటికి", "ు", "to", False), ("ింటికి", "ి", "to", False),
    ("లలో", "", "in", True), ("ల్లో", "", "in", True), ("లకు", "", "to", True), ("లకి", "", "to", True),
    ("లోని", "", "in", False), ("లో", "", "in", False), ("లు", "", "", True), ("ల", "", "of", True),
    ("కి", "", "to", False), ("కు", "", "to", False), ("నా", "", "on", False), ("న", "", "on", False),
    ("ని", "", "obj", False), ("ను", "", "obj", False), ("ది", "", "", False),
    # the same in English letters
    ("alalo", "am", "in", True), ("allo", "am", "in", True), ("alaku", "am", "to", True), ("alaki", "am", "to", True),
    ("aniki", "am", "to", False), ("anni", "am", "obj", False), ("anlo", "am", "in", False),
    ("alu", "am", "", True), ("ala", "am", "of", True), ("ana", "am", "on", False), ("apu", "am", "of", False),
    ("intiki", "u", "to", False), ("intiki", "i", "to", False),
    ("lalo", "", "in", True), ("llo", "", "in", True), ("laku", "", "to", True), ("laki", "", "to", True),
    ("loni", "", "in", False), ("lo", "", "in", False), ("lu", "", "", True), ("la", "", "of", True),
    ("ki", "", "to", False), ("ku", "", "to", False), ("na", "", "on", False),
    ("ni", "", "obj", False), ("nu", "", "obj", False), ("di", "", "", False), ("s", "", "", True),
]
UNITS = ("hour", "minute", "uday", "week", "umonth", "uyear")
CAN_BE_PLURAL = UNITS + ("weekday", "weekend")
HOUR_ENDINGS = ("ింటికి", "intiki")  # only after a number: intiki alone is "to home"
JOINABLE = ("this", "next", "last", "every", "num", "onti")  # వచ్చేవారం = వచ్చే + వారం


def key(word: str) -> str:
    """Small letters, no invisible joiners, one way of typing "ai" (as in build_v2_dataset.py)."""
    return word.replace("\u200c", "").replace("\u200d", "").replace("\u0c46\u0c56", "\u0c48").lower()


def loose(word: str) -> str:
    """Telugu in English letters has no fixed spelling. Ignore the differences that do not change
    the word: long vowels, th/t, dh/d, sh/s, bh/b and w/v. Any other difference (reppu for repu)
    is a possible mistake, so near_match only suggests it."""
    for a, b in (("ee", "i"), ("oo", "u"), ("th", "t"), ("dh", "d"), ("sh", "s"), ("bh", "b"), ("w", "v")):
        word = word.replace(a, b)
    return re.sub(r"([aeiou])\1+", r"\1", word)


def read_csv(name: str) -> list[list[str]]:
    with (MAPPINGS / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))[1:]


@lru_cache(maxsize=1)
def word_lists() -> tuple[dict, dict]:
    """(word -> meaning, loose spelling -> meaning). A meaning is (kind, value)."""
    words, telugu_sounding = {}, set()  # telugu_sounding: Telugu words in English letters

    def add(word: str, meaning: tuple) -> None:
        if words.setdefault(word, meaning) != meaning:
            raise ValueError(f"{word} has two meanings: {words[word]} and {meaning}")

    for meaning, telugu, in_english_letters, english in read_csv("date_time_words.csv"):
        kind, _, value = meaning.partition(":")
        value = int(value) if re.fullmatch(r"-?\d+", value) else value or None
        for word in f"{telugu} {in_english_letters} {english}".split():
            add(key(word), (kind, value))
        telugu_sounding.update(in_english_letters.split())

    # Every row of the older files holds one word written in several ways: if we know the meaning
    # of one way, the others mean the same. Twice, because one file can help another.
    for _ in range(2):
        for name in ("swaps.csv", "english_words.csv", "spellings.csv"):
            for row in read_csv(name):
                forms = [key(w) for w in row if w]
                known = next((words[w] for w in forms if w in words), None)
                if known:
                    for w in forms:
                        words.setdefault(w, known)
                    if name == "spellings.csv":
                        telugu_sounding.update(forms[1:])

    # Numbers make their own ordinals and halves: ఐదు -> ఐదో, ఐదవ (5th), ఐదున్నర (5:30)
    english_numbers = {key(w) for row in read_csv("date_time_words.csv") for w in row[3].split()}
    english_numbers |= {key(w) for row in read_csv("swaps.csv") for w in row[1:]}
    for word, (kind, value) in list(words.items()):
        if kind != "num" or word in english_numbers:
            continue
        in_telugu = "\u0c00" <= word[0] <= "\u0c7f"
        made = []
        if word[-1] in "ుిui" and not word.endswith("ai"):
            made += [(word[:-1] + e, ("ord", value)) for e in (("ో", "వ") if in_telugu else ("o", "ava"))]
        if value <= 12:
            made += [(word + e, ("half", value)) for e in (("న్నర",) if in_telugu else ("nnara", "nara"))]
        for w, meaning in made:
            add(w, meaning)
            if not in_telugu:
                telugu_sounding.add(w)

    # A loose spelling that fits two meanings is left out
    by_sound = {}
    for w in telugu_sounding:
        by_sound.setdefault(loose(w), set()).add(words[w])
    return words, {w: m.pop() for w, m in by_sound.items() if len(m) == 1}


def look_up(word: str) -> Token | None:
    """The word as it is, or without its ending."""
    words, by_sound = word_lists()

    def find(w: str) -> tuple | None:
        return words.get(w) or (by_sound.get(loose(w)) if len(w) > 2 else None)

    if hit := find(word):
        return Token(*hit, word=word)
    for ending, put_back, meaning, plural in ENDINGS:
        if word.endswith(ending) and (hit := find(word[:-len(ending)] + put_back)):
            if (not plural or hit[0] in CAN_BE_PLURAL) and (ending not in HOUR_ENDINGS or hit[0] == "num"):
                return Token(*hit, word=word, end=meaning, plural=plural)
    return None


def split_joined(word: str) -> list[Token] | None:
    """Two words typed as one: ఈరాత్రి, వచ్చేవారం, ఒంటిగంటకు."""
    for cut in range(1, len(word)):
        first, second = word_lists()[0].get(word[:cut]), look_up(word[cut:])
        if first and first[0] in JOINABLE and second and (second.kind in UNITS + ("weekday", "weekend", "part")
                                                          or first[0] == "num" and second.kind in ("hundred", "thousand")):
            return [Token(*first, word=word[:cut]), second]
    return None


def edits(a: str, b: str) -> int:
    """How many letters must be changed, added or removed to turn a into b."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def near_match(word: str) -> str | None:
    """The one known word that is almost the same, or None if there is none or it is a tie."""
    words = word_lists()[0]
    limit = 0 if len(word) < 4 else 1 if len(word) < 7 else 2
    found = {}  # (number of edits, letters taken off as an ending) -> {meaning: whole word}
    for ending, put_back in [("", "")] + [(e, p) for e, p, _, plural in ENDINGS if not plural]:
        if not word.endswith(ending):
            continue
        stem = word[:len(word) - len(ending)] + put_back
        if len(stem) < 4:
            continue
        for known, meaning in words.items():
            if len(known) >= 4 and abs(len(known) - len(stem)) <= limit and (n := edits(stem, known)) <= limit:
                if ending and not put_back and known.endswith(("ం", "am")):
                    continue  # ం changes before an ending, so "వారంని" is not a word to suggest
                whole = known[:len(known) - len(put_back)] + ending if known.endswith(put_back) else known
                found.setdefault((n, len(ending)), {}).setdefault(meaning, whole)
    if not found:
        return None
    best = found[min(found)]
    return next(iter(best.values())) if len(best) == 1 else None


AM_PM = [
    (re.compile(r"(?<![\u0c00-\u0c7f])[ఏఎ]\s*\.?\s*(?:ఎం|ఏం|ఎమ్|మ్)(?:\s*\.|(?![\u0c00-\u0c7f])|(?=క[ిు]))"), " am "),
    (re.compile(r"(?<![\u0c00-\u0c7f])ప[ిీ్]\s*\.?\s*(?:ఎం|ఏం|ఎమ్|మ్)(?:\s*\.|(?![\u0c00-\u0c7f])|(?=క[ిు]))"), " pm "),
    (re.compile(r"(?<![a-z])a\s*\.?\s*e?m(?![a-z])\.?"), " am "),
    (re.compile(r"(?<![a-z])p(?:\s*\.?\s*e?|ie)m(?![a-z])\.?"), " pm "),
]


def tidy(text: str) -> str:
    t = key(text)
    for pattern, new in AM_PM:
        t = pattern.sub(new, t)
    t = re.sub(r"(\d)\s*(?:న్నర|nnara|nara)", r"\1:30 ", t)                      # 7న్నర
    t = re.sub(r"(\d+)\s*(?:st|nd|rd|th|వది|వ|va|ava)(?![a-z\u0c00-\u0c7f])", r" \1# ", t)  # 5th, 5వ
    t = re.sub(r"(?<=\d)(?=[a-z\u0c00-\u0c65])|(?<=[a-z\u0c00-\u0c65])(?=\d)", " ", t)     # 7pm, 7కి
    t = re.sub(r"(?<=\D)[-–](?=\D)|(?<=\s)[-–](?=\s)", " to ", t)
    t = re.sub(r"[,!?;()\"]", " ", t)
    return " ".join(w.rstrip(".") for w in t.split() if w.strip("."))


def to_tokens(text: str) -> list[Token]:
    """Step 1. Raises Ask if any word is not understood."""
    tokens, clean = [], tidy(text)
    for word in clean.split():
        if word in ("am", "pm"):
            tokens.append(Token("ampm", word, word))
        elif m := re.fullmatch(r"(\d+)(#?)", word):
            tokens.append(Token("ord" if m[2] else "num", int(m[1]), word, digits=True))
        elif re.fullmatch(r"\d+(?:[:./-]\d+){1,2}", word):
            tokens.append(Token("figures", tuple(int(n) for n in re.split(r"[:./-]", word)), word))
        elif word in ("లో", "lo") and tokens:
            tokens[-1] = replace(tokens[-1], end="in")
        elif token := look_up(word):
            # A separate కి / న still tells us something about the number before it
            if token.kind == "skip" and tokens and not tokens[-1].end:
                end = {"న": "on", "na": "on", "కి": "to", "కు": "to", "ki": "to", "ku": "to"}.get(word, "")
                tokens[-1] = replace(tokens[-1], end=end)
            if token.kind != "skip":
                tokens.append(token)
        elif pair := split_joined(word):
            tokens += pair
        elif guess := near_match(word):
            raise NearMatch(word, guess, " ".join(guess if w == word else w for w in clean.split()))
        else:
            raise Ask(f'I did not understand "{word}".')
    return join_numbers(tokens)


class NearMatch(Ask):
    def __init__(self, word: str, guess: str, corrected: str):
        super().__init__(f'I did not understand "{word}". Did you mean "{guess}"?')
        self.corrected = corrected


def join_numbers(tokens: list[Token]) -> list[Token]:
    """ఇరవై ఐదు -> 25, రెండు వేల పదిహేడు -> 2017. "20 5" in digits stays two numbers."""
    out = []
    for t in tokens:
        last = out[-1] if out else None
        joins = last and last.kind == "num" and not last.end
        if t.kind in ("hundred", "thousand"):
            size = 100 if t.kind == "hundred" else 1000
            if joins and last.value < 100:
                out[-1] = replace(last, value=last.value * size, word=f"{last.word} {t.word}", digits=False, end=t.end)
            else:
                out.append(Token("num", size, t.word, t.end))
        elif joins and t.kind in ("num", "ord") and not last.digits and not t.digits and (
                last.value in (20, 30, 40, 50) and t.value < 10
                or last.value >= 100 and last.value % 100 == 0 and t.value < 100
                or last.value >= 100 and last.value % 100 in (20, 30, 40, 50) and t.value < 10):
            out[-1] = replace(t, value=last.value + t.value, word=f"{last.word} {t.word}")
        else:
            out.append(t)
    return out


def shape(tokens: list[Token]) -> str:
    """Step 2: the kinds in order, each followed by a space."""
    return "".join(t.kind + " " for t in tokens)


def kinds(tokens: list[Token]) -> set:
    return {t.kind for t in tokens}


def answer(rule, text: str, *args) -> Result:
    """Run one field's rules and turn Ask into a Result."""
    try:
        value, note = rule(to_tokens(text), *args)
        return Result("ok", value, note=note)
    except NearMatch as e:
        fixed = answer(rule, e.corrected, *args)  # only to offer it: the status stays "ask"
        return Result("ask", reason=e.reason, options=(fixed.value,) if fixed.status == "ok" else fixed.options)
    except Ask as e:
        return Result("ask", reason=e.reason, options=e.options)


# ---------------------------------------------------------------- step 3: date rules

def make_date(year: int, month: int, day: int) -> date:
    try:
        return date(year, month, day)
    except ValueError:
        raise Ask(f"There is no day {day} in month {month} of {year}.") from None


def month_period(year: int, month: int) -> Period:
    return Period(date(year, month, 1), date(year, month, monthrange(year, month)[1]))


def add_months(year: int, month: int, n: int) -> tuple[int, int]:
    total = year * 12 + month - 1 + n
    return total // 12, total % 12 + 1


STEP = {"this": 0, "next": 1, "last": -1}


def next_weekday(today: date, weekday: int) -> date:
    """The next one after today, so never today itself."""
    return today + timedelta(days=(weekday - today.weekday() - 1) % 7 + 1)


def rule_weekday(t, today):
    word, weekday = (t[0].kind if len(t) > 1 else ""), t[-1].value
    if word == "last":
        return today - timedelta(days=(today.weekday() - weekday - 1) % 7 + 1)
    if word == "this" and today.weekday() == weekday:
        raise Ask("Today, or the same day next week?", today, today + timedelta(days=7))
    return next_weekday(today, weekday)


def rule_week_and_weekday(t, today):
    """వచ్చే వారం సోమవారం, or the other way round."""
    weekday = next(x.value for x in t if x.kind == "weekday")
    step = next(STEP[x.kind] for x in t if x.kind in STEP)
    return today - timedelta(days=today.weekday()) + timedelta(days=7 * step + weekday)


def rule_month_day(t, today):
    """The next coming one, unless a year is said."""
    month = next(x.value for x in t if x.kind == "month")
    day = next(x.value for x in t if x.kind in ("num", "ord"))
    year = next((x.value for x in t if x.kind == "year"), None)
    if year is None:
        year = today.year + ((month, day) < (today.month, today.day))
    return make_date(year, month, day)


def rule_day_of_month(t, today):
    """పదిహేనవ తేదీ: the next coming 15th."""
    if t[0].kind == "num" and not t[0].end:
        raise Ask(f"Is {t[0].value} a date? Which month?")
    year, month = add_months(today.year, today.month, int(t[0].value < today.day))
    return make_date(year, month, t[0].value)


def rule_month_unit_day(t, today):
    """ఈ నెల పదిహేనవ తేదీ."""
    return make_date(*add_months(today.year, today.month, STEP[t[0].kind]), t[2].value)


def rule_period(t, today):
    """ఈ వారం, వచ్చే నెల, ఈ వారాంతం."""
    step, unit = STEP[t[0].kind], t[1].kind
    monday = today - timedelta(days=today.weekday())
    if unit == "week":
        return Period(monday + timedelta(days=7 * step), monday + timedelta(days=7 * step + 6))
    if unit == "weekend":
        this, following = (Period(monday + timedelta(days=5 + n), monday + timedelta(days=6 + n)) for n in (0, 7))
        if step == 1:
            raise Ask("This coming weekend, or the one after it?", this, following)
        return this if step == 0 else Period(this.start - timedelta(days=7), this.end - timedelta(days=7))
    if unit == "umonth":
        return month_period(*add_months(today.year, today.month, step))
    return Period(date(today.year + step, 1, 1), date(today.year + step, 12, 31))


def rule_month(t, today):
    """మార్చి alone: the whole month, this one or the next coming one."""
    month = next(x.value for x in t if x.kind == "month")
    year = next((x.value for x in t if x.kind == "year"), None)
    return month_period(year or today.year + (month < today.month), month)


def rule_days_later(t, today):
    """రెండు రోజుల తర్వాత, in 3 days, వారం తర్వాత."""
    n = next((x.value for x in t if x.kind == "num"), 1)
    unit = next(x.kind for x in t if x.kind in UNITS)
    if n > 1000:
        raise Ask("That is too far away. Which date?")
    if unit in ("uday", "week"):
        return today + timedelta(days=n * (7 if unit == "week" else 1))
    return make_date(*add_months(today.year, today.month, n * (12 if unit == "uyear" else 1)), today.day)


WHICH, DAY_UNIT = "(?:this|next|last) ", "(?:uday|week|umonth|uyear) "
DATE_RULES = [(re.compile(p), f) for p, f in [
    (f"{WHICH}week weekday |weekday {WHICH}week ", rule_week_and_weekday),
    (f"(?:now_from from )(?:num )?{DAY_UNIT}|(?:in |after )(?:num )?{DAY_UNIT}|(?:num )?{DAY_UNIT}(?:after |from now )", rule_days_later),
    ("day (?:uday )?", lambda t, today: today + timedelta(days=t[0].value)),
    ("this uday ", lambda t, today: today),
    (f"(?:{WHICH})?weekday (?:uday )?", lambda t, today: rule_weekday([x for x in t if x.kind != "uday"], today)),
    ("month (?:num |ord )(?:year )?|(?:num |ord )month (?:year )?|year month (?:num |ord )|year (?:num |ord )month ",
     rule_month_day),
    ("(?:this|next|last) umonth (?:num |ord )", rule_month_unit_day),
    ("(?:this|next|last) (?:week|weekend|umonth|uyear) ", rule_period),
    ("(?:in )?month (?:year )?|year month ", rule_month),
    ("num |ord ", rule_day_of_month),
]]


def figures_to_date(numbers: tuple, today: date) -> date:
    """25/12, 25-12-2026 or 2026-12-25."""
    if len(numbers) == 3 and numbers[0] > 31:
        return make_date(*numbers)
    day, month = numbers[:2]
    if month > 12 >= day:
        day, month = month, day
    elif day <= 12 and day != month:
        raise Ask(f"Is {numbers[0]}/{numbers[1]} day/month or month/day?")
    if len(numbers) == 3:
        if numbers[2] < 1000:
            raise Ask("Which year? Please give 4 digits.")
        return make_date(numbers[2], month, day)
    if month > 12 or month < 1:
        raise Ask(f"There is no month {month}.")
    return make_date(today.year + ((month, day) < (today.month, today.day)), month, day)


def prepare_date(tokens: list[Token]) -> list[Token]:
    """Mark years, and mark numbers that are clearly a day of the month (తేదీ)."""
    out = []
    for t in tokens:
        if t.kind == "dateword" and out and out[-1].kind in ("num", "ord"):
            out[-1] = replace(out[-1], kind="ord")
        elif t.kind == "num" and 1900 <= t.value <= 2100:
            out.append(replace(t, kind="year"))
        else:
            out.append(t)
    # "twenty seventeen" = 2017, only when the day is there too
    numbers = [i for i, t in enumerate(out) if t.kind in ("num", "ord")]
    if len(numbers) == 3 and "month" in kinds(out):
        i, j = numbers[1:]
        if j == i + 1 and out[i].kind == out[j].kind == "num" and out[i].value == 20 and 10 <= out[j].value < 100:
            out[i:j + 1] = [Token("year", 2000 + out[j].value, f"{out[i].word} {out[j].word}")]
    return out


def date_rule(tokens: list[Token], now: datetime):
    today = now.date()
    tokens = prepare_date(tokens)
    if len(tokens) == 1 and tokens[0].kind == "figures":
        return figures_to_date(tokens[0].value, today), ""
    if kinds(tokens) & {"every", "daily", "weekly", "monthly", "yearly"} or any(
            t.kind == "weekday" and t.plural for t in tokens):
        try:
            repeat = (repeat_rule(tokens)[0],)
        except Ask as e:
            repeat = e.options
        raise Ask("This sounds like a repeat, not one date. Which date?", *repeat)
    if kinds(tokens) & {"hour", "minute", "ampm", "half", "half_hour", "hour_and_half", "oclock", "figures"}:
        raise Ask("This has a time in it. Which date?")
    parts = [t for t in tokens if t.kind == "part"]
    rest = [t for t in tokens if t.kind != "part"]
    note = f'"{parts[0].word}" belongs to the time.' if parts else ""
    if not rest:
        raise Ask("This is a part of the day. Which date?")

    # Read the text from left to right. Every word must belong to a rule.
    dates, weekdays, names, at = [], [], shape(rest), 0
    while at < len(rest):
        left = "".join(n + " " for n in names.split()[at:])
        for pattern, rule in DATE_RULES:
            if m := pattern.match(left):
                part = rest[at:at + m[0].count(" ")]
                if kinds(part) <= {"weekday", "uday"} and "weekday" in kinds(part):
                    weekdays.append(part[0].value)
                else:
                    dates.append(rule(part, today))
                at += len(part)
                break
        else:
            raise Ask(leftover_reason(rest[at], rest))

    if not dates and len(weekdays) == 1:
        return next_weekday(today, weekdays[0]), note
    if len(dates) == 1 and not weekdays:
        return dates[0], note
    # Several dates are fine only if they agree: "రేపు సోమవారం" said on a Sunday
    options = [d for d in dates if isinstance(d, date)] or [next_weekday(today, w) for w in weekdays]
    if len(set(dates)) != 1 or not isinstance(dates[0], date):
        raise Ask("This has more than one date. Which one?", *options)
    if any(dates[0].weekday() != w for w in weekdays):
        raise Ask("The weekday and the date do not match. Which one is right?",
                  *options, *[next_weekday(today, w) for w in weekdays])
    return dates[0], note


def leftover_reason(token: Token, tokens: list[Token]) -> str:
    if kinds(tokens) & {"from", "to", "and"}:
        return "This has more than one date, or a start and an end. Which date?"
    if "before" in kinds(tokens):
        return "Before what? Which date?"
    if token.kind in UNITS:
        return f'Which {token.kind.lstrip("u")} do you mean?'
    return "I know these words but not this combination. Which date?"


# ---------------------------------------------------------------- step 3: time rules

# The 12-hour clock hours that fit each part of the day, and whether they are PM.
# Hours outside the list are asked about.
PART_HOURS = {
    "dawn": (range(1, 7), False),
    "morning": (range(1, 12), False),
    "noon": ((12,), True),
    "afternoon": ((12, 1, 2, 3, 4, 5), True),
    "evening": (range(3, 10), True),
    "night": (range(7, 12), True),
    "midnight": ((12,), False),
}


def part_range(part: str, day: date | None) -> TimeRange:
    """Every clock time the user could have meant by this part of the day. The hours come from
    PART_HOURS, so an alarm set with "evening 7" is always found again by "evening".
    Neighbouring parts overlap: 4 PM is both afternoon and evening."""
    hours, is_pm = PART_HOURS[part]
    hours = [h % 12 + 12 * is_pm for h in hours]
    return TimeRange(part, time(min(hours)), time(max(hours), 59), day)


def show(t: time) -> str:
    return f"{t.hour % 12 or 12}:{t.minute:02d} {'PM' if t.hour >= 12 else 'AM'}"


def clock_time(hour: int, minute: int, qualifiers: list[Token], sure_it_is_a_time: bool) -> time:
    """Decide AM or PM. qualifiers are the am/pm and part-of-day words."""
    if hour > 23 or minute > 59:
        raise Ask("That is not a clock time. What time?")
    hour12 = hour % 12 or 12
    if hour12 == 12 and any(q.value == "night" for q in qualifiers):
        raise Ask("12 at night is between two days. Which date?", time(0, minute))
    am, pm = time(hour12 % 12, minute), time(hour12 % 12 + 12, minute)
    fits = {am, pm}
    for q in qualifiers:
        if q.kind == "ampm":
            fits &= {am if q.value == "am" else pm}
        else:
            hours, is_pm = PART_HOURS[q.value]
            fits &= {pm if is_pm else am} if hour12 in hours else set()
    if hour == 0 or hour > 12:  # 24-hour clock
        fits &= {time(hour, minute)}
        if fits and not sure_it_is_a_time and not qualifiers:
            raise Ask(f"Is this {show(time(hour, minute))}?", time(hour, minute))
    if not fits:
        said = " and ".join(dict.fromkeys(q.word for q in qualifiers))
        raise Ask(f'{hour}:{minute:02d} does not fit "{said}". What time?', am, pm)
    if len(fits) == 2:
        raise Ask(f"{show(am)} or {show(pm)}?", am, pm)
    result = fits.pop()
    if result.hour == 0 and hour != 0:
        raise Ask("12 at night is between two days. Which date?", result)
    return result


def rule_relative_time(t: list[Token], now: datetime) -> datetime:
    """పది నిమిషాల్లో, ఒక గంట తర్వాత, ఇప్పటి నుండి రెండు గంటలకు."""
    amount, unit = 1, next(x for x in t if x.kind in ("hour", "minute", "half_hour", "hour_and_half"))
    for x in t:
        if x.kind == "num":
            amount = x.value
        elif x.kind == "half":
            amount = x.value + 0.5
    minutes = {"hour": 60, "minute": 1, "half_hour": 30, "hour_and_half": 90}[unit.kind] * amount
    if minutes > 7 * 24 * 60:
        raise Ask("That is too far away. What time?")
    result = now.replace(second=0, microsecond=0) + timedelta(minutes=minutes)
    # "ఐదు గంటల తర్వాత" is both "after 5 hours" and "after 5 o'clock"
    if t[-1].kind == "after" and unit.kind == "hour" and unit.plural and "now_from" not in kinds(t):
        raise Ask(f"{amount} hours from now, or after {amount} o'clock?", result)
    return result


AMOUNT = "(?:(?:num |half )?(?:hour |minute )|half_hour |hour_and_half )"
RELATIVE = re.compile(f"(?:now_from from |now from |in |after ){AMOUNT}|{AMOUNT}after |{AMOUNT}(?:now_from |from now )")
RELATIVE_IN = re.compile(AMOUNT)  # only when the last word ends in లో


def time_rule(tokens: list[Token], now: datetime):
    if shape(tokens) == "now ":
        return now.replace(second=0, microsecond=0), ""

    # Take out the day ("ఈ" before రాత్రి means today) and the AM/PM words; keep the numbers in order
    day, qualifiers, rest = None, [], []
    for i, t in enumerate(tokens):
        following = tokens[i + 1].kind if i + 1 < len(tokens) else ""
        if t.kind == "day" or t.kind == "this" and following in ("part", "uday"):
            if day is not None:
                raise Ask("This has more than one day. Which one?")
            day = now.date() + timedelta(days=t.value or 0)
        elif t.kind == "uday" and i and tokens[i - 1].kind in ("this", "day"):
            pass  # the రోజు of ఈ రోజు
        elif t.kind in ("ampm", "part"):
            qualifiers.append(t)
            rest.append(replace(t, kind="|"))
        else:
            rest.append(t)
    names = shape(rest).removeprefix("| ")
    while "| | " in names:
        names = names.replace("| | ", "| ")
    names = names.removesuffix("| ")
    rest = [t for t in rest if t.kind != "|"]
    numbers = [t.value for t in rest if t.kind in ("num", "half")]

    if not rest:
        if not qualifiers:
            raise Ask("This is a day. What time?")
        if all(q.value == "noon" for q in qualifiers):
            return finish(time(12), day), ""
        if qualifiers[0].value == "midnight":
            raise Ask("Midnight is between two days. Which date?", time(0))
        said = {q.value for q in qualifiers}
        if len(said) > 1:
            raise Ask("This has more than one part of the day. What time?")
        if qualifiers[0].kind == "ampm":
            raise Ask(f"What time {qualifiers[0].value.upper()}?")
        return part_range(said.pop(), day), ""
    if not qualifiers and day is None and (
            RELATIVE.fullmatch(names) or RELATIVE_IN.fullmatch(names) and rest[-1].end == "in"):
        return rule_relative_time(rest, now), ""

    hour, minute, sure = None, 0, True
    if names in ("figures ", "figures hour ", "figures oclock ") and len(rest[0].value) == 2:
        hour, minute = rest[0].value
        if re.search(r"[:./-]\d$|[/-]", rest[0].word):  # 7.5 or 3-4 is not a clock time
            raise Ask("I am not sure this is a time. What time?")
    elif names in ("half ", "half hour "):
        hour, minute = numbers[0], 30
    elif names in ("onti hour ", "num hour ", "num oclock ", "num "):
        hour = numbers[0] if numbers else 1
        if hour >= 100:  # 730, or "eight hundred" for 8:00
            hour, minute = divmod(hour, 100)
        elif names == "num hour " and hour == 1 and not rest[1].plural and not qualifiers:
            raise Ask("One hour, or 1 o'clock?", time(1), time(13))
        else:
            sure = names != "num " and (rest[-1].end == "to" or names == "num oclock ")
    elif names in ("num hour num ", "num hour num minute ", "num num ", "num num hour "):
        hour, minute = numbers
        # "8 10" can be 8:10 or "8 to 10", so without గంటల the minutes must be more than 12
        if names.startswith("num num ") and (minute <= 12 or hour > 23):
            raise Ask("This has two numbers. What time?")
    if hour is None:
        raise Ask(time_reason(rest, names))
    return finish(clock_time(hour, minute, qualifiers, sure), day), ""


def finish(t: time, day: date | None):
    return datetime.combine(day, t) if day else t


def time_reason(rest: list[Token], names: str) -> str:
    if "before" in kinds(rest):
        return "Before what? What time?"
    if "after" in kinds(rest):
        return "After what? What time?"
    if sum(t.kind in ("num", "half", "figures") for t in rest) > 1 or kinds(rest) & {"from", "to", "and"}:
        return "This has more than one time. What time?"
    if re.fullmatch(AMOUNT, names):
        return "Is this a length of time? What time?"
    if kinds(rest) & {"uday", "week", "umonth", "uyear", "weekend", "weekday", "month"}:
        return "This is about days, not a clock time. What time?"
    return "I know these words but not this combination. What time?"


# ---------------------------------------------------------------- step 3: repeat rules

UNIT_NAMES = {"uday": "day", "week": "week", "umonth": "month", "uyear": "year"}


def repeat_rule(tokens: list[Token], _now=None):
    tokens = [t for t in tokens if t.kind != "dateword"]
    parts = [t for t in tokens if t.kind == "part"]
    rest = [t for t in tokens if t.kind != "part"]
    names, found = shape(rest), kinds(rest)
    number = next((t.value for t in rest if t.kind in ("num", "ord")), None)
    days = tuple(sorted({t.value for t in rest if t.kind == "weekday"}))
    month = next((t.value for t in rest if t.kind == "month"), None)
    repeat = None

    if re.fullmatch("(?:every )?daily |every uday ", names) or parts and names == "every ":
        repeat = Repeat("day")
    elif m := re.fullmatch("(?:every )?(week|month|year)ly ", names):
        repeat = Repeat(m[1])
    elif re.fullmatch("every (?:other |num )?(?:uday|week|umonth|uyear) ", names):
        repeat = Repeat(UNIT_NAMES[rest[-1].kind], 2 if "other" in found else 1 if number is None else number)
    elif re.fullmatch("every other weekday ", names):
        repeat = Repeat("week", 2, days)
    elif re.fullmatch("every weekday (?:(?:and )?(?:every )?weekday )*", names) or (
            re.fullmatch("weekday (?:(?:and )?weekday )*", names) and all(t.plural for t in rest if t.kind == "weekday")):
        repeat = Repeat("week", weekdays=days)
    elif names == "every weekend " or names == "weekend " and rest[0].plural:
        repeat = Repeat("week", weekdays=(5, 6))
    elif re.fullmatch("every umonth (?:ord|num) ", names):
        repeat = Repeat("month", day=number)
    elif re.fullmatch("every umonth ord weekday |umonth every ord weekday ", names):
        repeat = Repeat("month", weekdays=days, nth=number)
    elif re.fullmatch("every (?:uyear )?(?:month (?:ord|num)|(?:ord|num) month) ", names):
        repeat = Repeat("year", day=number, month=month)

    if repeat:
        if repeat.every < 1 or (repeat.nth or 1) > 5 or not 1 <= (repeat.day or 1) <= monthrange(2024, month or 1)[1]:
            raise Ask("That number does not fit. How often?")
        if parts:
            raise Ask(f"What time in the {parts[0].value}?", repeat)
        return repeat, ""
    if names == "weekday ":
        raise Ask("Every week, or only once?", Repeat("week", weekdays=days))
    if names == "uday ":
        raise Ask("Every day?", Repeat("day"))
    if re.fullmatch("umonth ord weekday ", names):
        raise Ask("Every month, or only once?", Repeat("month", weekdays=days, nth=number))
    raise Ask("How often should this repeat?")


# ---------------------------------------------------------------- the three functions the app uses

def understand_date(text: str | None, now: datetime) -> Result:
    """value is a date, or a Period such as this week."""
    if not text or not text.strip():
        return Result("ask", reason="No date was said. Which date?")
    return answer(date_rule, text, now)


def understand_time(text: str | None, now: datetime) -> Result:
    """value is a time, a datetime when the text also says the day ("in 10 minutes", "tonight 8"),
    or a TimeRange when it only names a part of the day ("morning")."""
    if not text or not text.strip():
        return Result("ask", reason="No time was said. What time?")
    return answer(time_rule, text, now)


def understand_repeat(text: str | None) -> Result:
    """value is a Repeat. No text means it does not repeat: that is ok, with value None."""
    if not text or not text.strip():
        return Result("ok")
    return answer(repeat_rule, text)
