"""Build data/processed/{train,dev,test}.jsonl in the Day 2 format (see docs/schema.md).

Input : data/raw/massive/te-IN.jsonl (from scripts/download_massive.py)
Output: one JSON object per line:
    {"id", "split", "source", "scenario", "text", "output": {"intent": ..., <fields>}}

Run from the project root:
    python scripts/build_dataset.py

item_text comes from the hand-reviewed data/labels/item_suggestions.csv
(column final_item; "none" becomes null). See docs/schema.md section 6.
"""

import csv
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_PATH = PROJECT_ROOT / "data" / "raw" / "massive" / "te-IN.jsonl"
OUT_DIR = PROJECT_ROOT / "data" / "processed"
ITEM_LABELS_PATH = PROJECT_ROOT / "data" / "labels" / "item_suggestions.csv"
ITEM_INTENTS = ("lists_createoradd", "lists_remove")  # the intents that name an item

SPLITS = ("train", "dev", "test")
IN_SCOPE = ("alarm", "calendar", "lists")
SEED = 0
UNSUPPORTED_PER_SPLIT = {"train": 400, "dev": 70, "test": 100}

# Fields each intent group always outputs, in this order (schema section 2)
GROUP_FIELDS = {
    "alarm": ["date_text", "time_text", "repeat_text"],
    "calendar": ["date_text", "time_text", "repeat_text", "event_text", "people_text", "place_text"],
    "lists": ["list_text", "item_text"],
}

# MASSIVE slot -> our field (schema section 1). Slots not listed here are dropped.
SLOT_TO_FIELD = {
    "date": "date_text",
    "time": "time_text",
    "timeofday": "time_text",
    "general_frequency": "repeat_text",
    "event_name": "event_text",
    "meal_type": "event_text",  # only used when there is no event_name (rule 4)
    "person": "people_text",
    "relation": "people_text",
    "place_name": "place_text",
    "business_name": "place_text",
    "list_name": "list_text",
}

SLOT_PATTERN = re.compile(r"\[(\w+) : ([^\]]+)\]")  # e.g. "[date : రేపు]"


def tidy(text: str) -> str:
    """Strip and collapse runs of spaces (rule 8)."""
    return " ".join(text.split())


def convert_output(row: dict, stats: Counter) -> dict:
    """Turn one in-scope MASSIVE row into our output JSON."""
    group = row["scenario"]
    fields = GROUP_FIELDS[group]
    slots = [(name, tidy(value)) for name, value in SLOT_PATTERN.findall(row["annot_utt"])]
    has_event_name = any(name == "event_name" for name, _ in slots)

    pieces = defaultdict(list)  # field -> words, in sentence order (rule 3)
    for name, value in slots:
        field = SLOT_TO_FIELD.get(name)
        if field is None:
            stats[f"dropped rare slot: {name}"] += 1  # rule 6
        elif name == "meal_type" and has_event_name:
            stats["dropped meal_type (event_name present)"] += 1  # rule 4
        elif field not in fields:
            stats[f"dropped {field} in {group} intent"] += 1  # rule 5
        else:
            pieces[field].append(value)

    output = {"intent": row["intent"]}
    for field in fields:
        output[field] = " ".join(pieces[field]) if pieces[field] else None  # null rule
    return output


def load_item_labels() -> dict[str, str | None]:
    """Read the reviewed final_item column: id -> item words, or None for "none"."""
    labels = {}
    # utf-8-sig reads the file whether or not it starts with Excel's BOM marker
    with ITEM_LABELS_PATH.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            final = row["final_item"].strip()
            if not final:
                sys.exit(f"{row['id']}: final_item is empty; review it first")
            labels[row["id"]] = None if final == "none" else final
    return labels


def add_item_labels(out: dict, labels: dict, stats: Counter) -> None:
    """Put the reviewed item into item_text for every lists_createoradd/remove row."""
    used = set()
    for split in SPLITS:
        for row in out[split]:
            if row["output"]["intent"] not in ITEM_INTENTS:
                continue
            if row["id"] not in labels:
                sys.exit(f"{row['id']}: no reviewed item label in {ITEM_LABELS_PATH.name}")
            row["output"]["item_text"] = labels[row["id"]]
            used.add(row["id"])
            stats[f"item_text {'filled' if labels[row['id']] else 'null'} ({split})"] += 1
    unused = set(labels) - used
    if unused:  # a label for a row that is no longer in the data means something drifted
        sys.exit(f"{len(unused)} item labels match no row, e.g. {sorted(unused)[:3]}")


def sample_unsupported(rows: list[dict], split: str, n: int, banned_texts: set) -> list[dict]:
    """Pick n rows from out-of-scope scenarios, spread evenly across scenarios."""
    rng = random.Random(f"{SEED}-{split}")  # fixed seed, different stream per split
    pool = defaultdict(list)
    for r in rows:
        if r["partition"] == split and r["scenario"] not in IN_SCOPE and tidy(r["utt"]) not in banned_texts:
            pool[r["scenario"]].append(r)
    for scenario in pool:
        rng.shuffle(pool[scenario])

    # Round robin: one more row per scenario per round, until n rows are taken
    quota = Counter()
    scenarios = sorted(pool)
    while sum(quota.values()) < n:
        for s in scenarios:
            if sum(quota.values()) < n and quota[s] < len(pool[s]):
                quota[s] += 1

    picked = []
    for s in scenarios:
        for r in pool[s][: quota[s]]:
            picked.append({
                "id": f"massive-{r['id']}", "split": split, "source": "massive",
                "scenario": r["scenario"], "orig_intent": r["intent"],
                "text": tidy(r["utt"]), "output": {"intent": "unsupported"},
            })
    return picked


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    rows = [json.loads(line) for line in RAW_PATH.open(encoding="utf-8")]

    # Sentences in dev or test may never appear in train (cleaning rule)
    held_out_texts = {tidy(r["utt"]) for r in rows if r["partition"] != "train"}

    stats = Counter()
    out = {s: [] for s in SPLITS}
    for r in rows:
        if r["scenario"] not in IN_SCOPE:
            continue
        split, text = r["partition"], tidy(r["utt"])
        if split == "train" and text in held_out_texts:
            stats["dropped train row (sentence also in dev/test)"] += 1
            continue
        out[split].append({
            "id": f"massive-{r['id']}", "split": split, "source": "massive",
            "scenario": r["scenario"], "text": text, "output": convert_output(r, stats),
        })

    for split in SPLITS:
        banned = held_out_texts if split == "train" else set()
        out[split] += sample_unsupported(rows, split, UNSUPPORTED_PER_SPLIT[split], banned)

    add_item_labels(out, load_item_labels(), stats)

    # Check: every field value is copied from the sentence (the "_text" promise)
    for split in SPLITS:
        for row in out[split]:
            for field, value in row["output"].items():
                if field != "intent" and value is not None and value not in row["text"]:
                    stats[f"value not found as-is in text ({split})"] += 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for split in SPLITS:
        path = OUT_DIR / f"{split}.jsonl"
        with path.open("w", encoding="utf-8", newline="\n") as f:
            for row in out[split]:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"wrote {path.relative_to(PROJECT_ROOT)}: {len(out[split])} rows")

    print("\nCleaning and merge counts:")
    for key, n in sorted(stats.items()):
        print(f"  {n:5}  {key}")


if __name__ == "__main__":
    main()
