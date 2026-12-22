"""Run the date and time rules on every different value in the train labels.

Shows how many values the rules understand, how many they ask about, and the most common ones
they cannot handle. Uses train data only: no dev, test or friends' data.

Run from the project root:
    python scripts/check_date_time_rules.py              summary
    python scripts/check_date_time_rules.py --all        every value with its result
"""

import json
import sys
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from date_time_rules import Period, TimeRange, understand_date, understand_repeat, understand_time  # noqa: E402

NOW = datetime(2026, 12, 22, 10, 0)  # a fixed Tuesday, so the numbers never change
FIELDS = ("date_text", "time_text", "repeat_text")
STYLES = ("a", "b", "b_swap", "c_en", "c_te")
TOP = 20


@lru_cache(maxsize=None)  # the same value is counted in several tables but worked out once
def run_rule(field: str, text: str):
    if field == "date_text":
        return understand_date(text, NOW)
    return understand_time(text, NOW) if field == "time_text" else understand_repeat(text)


def load(name: str) -> list[dict]:
    with (ROOT / "data" / "processed" / name).open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def line(name: str, n: int, ok: int, rows: int, rows_ok: int) -> None:
    def part(a, b):
        return f"{a} ({a / b:.0%})" if b else "0"
    print(f"{name:<12}{n:>10}{part(ok, n):>14}{part(n - ok, n):>12}  |{rows:>7}{part(rows_ok, rows):>14}"
          f"{part(rows - rows_ok, rows):>12}")


def report(title: str, rows: list[dict], show_all: bool = False) -> Counter:
    """Print one table. Returns the values that were asked about, with their row counts."""
    print(f"\n{title}")
    print(f"{'field':<12}{'different':>10}{'understood':>14}{'asks':>12}  |{'rows':>7}{'understood':>14}{'asks':>12}")
    asked, total = Counter(), Counter()
    for field in FIELDS:
        values = Counter(v for r in rows if (v := r["output"].get(field)))
        results = {v: run_rule(field, v) for v in values}
        ok = [v for v in values if results[v].status == "ok"]
        numbers = {"n": len(values), "ok": len(ok), "rows": sum(values.values()), "rows_ok": sum(values[v] for v in ok)}
        total.update(numbers)
        line(field, *numbers.values())
        if field == "date_text":
            periods = sum(isinstance(results[v].value, Period) for v in ok)
            print(f"            (understood: {len(ok) - periods} single dates, {periods} periods such as this week)")
        if field == "time_text":
            ranges = sum(isinstance(results[v].value, TimeRange) for v in ok)
            print(f"            (understood: {len(ok) - ranges} exact times, {ranges} parts of the day such as morning)")
        for v, count in values.items():
            got = results[v]
            if got.status == "ask":
                asked[(field, v, got.reason)] = count
            if show_all:
                print(f"  {count:>3}  {v}  ->  " + (str(got.value) if got.status == "ok" else f"ASK {got.reason}")
                      + (f"  options: {[str(o) for o in got.options]}" if got.options else ""))
    line("total", *(total[k] for k in ("n", "ok", "rows", "rows_ok")))
    return asked


def show_top(title: str, items: list) -> None:
    print(f"\n{title}")
    for (field, value, reason), count in items[:TOP]:
        print(f"  {count:>3}  {field:<12}{value}  ->  {reason}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"now = {NOW:%A %d %B %Y, %H:%M}")
    report("Original MASSIVE rows (train.jsonl)", load("train.jsonl"))
    rows = load("train_v2.jsonl")
    for style in STYLES:
        report(f"Version 2 copies, style {style}", [r for r in rows if r.get("style") == style])
    asked = report("All version 2 train rows, every style (train_v2.jsonl)", rows, "--all" in sys.argv).most_common()
    show_top(f"The {TOP} most common values it asks about", asked)
    show_top(f"The {TOP} most common with a word or combination it does not know",
             [x for x in asked if x[0][2].startswith(("I did not understand", "I know these words"))])


if __name__ == "__main__":
    main()
