"""Save alarms and calendar events in one SQLite file on this laptop. All SQL is in this file.

Dates are text such as 2026-12-23 and times are text such as 07:00, so they sort correctly.
A repeat is a small piece of JSON. Tables for lists come in a later step.
"""

import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import date, datetime, time
from pathlib import Path

from date_time_rules import Repeat

# The CHECK lines are a last guard: the database itself refuses an incomplete record
TABLES = """
CREATE TABLE IF NOT EXISTS alarms (
    id INTEGER PRIMARY KEY,
    date TEXT,                 -- empty only for a repeat that needs no first day, such as every Friday
    time TEXT NOT NULL,
    repeat TEXT,               -- JSON, or empty for once
    said TEXT NOT NULL,        -- the user's original words
    created_at TEXT NOT NULL,
    CHECK (date IS NOT NULL OR repeat IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL CHECK (trim(title) <> ''),
    date TEXT,
    time TEXT,                 -- empty = all day
    repeat TEXT,
    people TEXT,
    place TEXT,
    said TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (date IS NOT NULL OR repeat IS NOT NULL)
);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(TABLES)
    return db


def to_text(value):
    """Python value -> what is stored."""
    if isinstance(value, Repeat):
        return json.dumps(asdict(value))
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        return value.strip() or None
    return value


def from_row(row: sqlite3.Row) -> dict:
    """What is stored -> Python values."""
    record = dict(row)
    if record["date"]:
        record["date"] = date.fromisoformat(record["date"])
    if record["time"]:
        record["time"] = time.fromisoformat(record["time"])
    if record["repeat"]:
        saved = json.loads(record["repeat"])
        record["repeat"] = Repeat(**{**saved, "weekdays": tuple(saved["weekdays"])})
    return record


def insert(path: Path, table: str, record: dict) -> int:
    """table and the column names come from the two functions below, never from the user."""
    columns = ", ".join(record)
    marks = ", ".join("?" * len(record))
    with closing(connect(path)) as db, db:  # "db" saves everything, or nothing if there is an error
        return db.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})",
                          [to_text(v) for v in record.values()]).lastrowid


def add_alarm(path: Path, *, day: date | None, at: time, repeat: Repeat | None, said: str, now: datetime) -> int:
    return insert(path, "alarms", {"date": day, "time": at, "repeat": repeat, "said": said, "created_at": now})


def add_event(path: Path, *, title: str, day: date | None, at: time | None, repeat: Repeat | None,
              people: str | None, place: str | None, said: str, now: datetime) -> int:
    return insert(path, "events", {"title": title, "date": day, "time": at, "repeat": repeat, "people": people,
                                   "place": place, "said": said, "created_at": now})


def all_records(path: Path, table: str) -> list[dict]:
    """Every alarm or event: repeating ones without a first day come first, then by date and time."""
    if table not in ("alarms", "events"):
        raise ValueError(table)
    with closing(connect(path)) as db:
        return [from_row(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY date, time, id")]
