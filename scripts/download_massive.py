"""Download the Telugu (te-IN) part of Amazon's MASSIVE dataset and summarise it.

Why not the Hugging Face `datasets` loader?
    MASSIVE on Hugging Face uses an old-style loading script, which newer versions
    of `datasets` refuse to run. The raw files from Amazon always work, and this
    script needs only the Python standard library (no pip install).

What it does:
    1. Downloads Amazon's official MASSIVE 1.1 archive (all 51 languages) once.
    2. Copies only te-IN.jsonl out of the archive into data/raw/massive/.
    3. Prints the row counts per split and per scenario, then 5 examples each for
       the alarm, calendar and lists scenarios (taken from the train split only,
       so we never look at test data while designing the project).

Run from the project root:
    python scripts/download_massive.py

MASSIVE: FitzGerald et al. (2022), licensed CC BY 4.0. https://github.com/alexa/massive
"""

import json
import random
import sys
import tarfile
import urllib.request
from collections import Counter
from pathlib import Path

ARCHIVE_URL = "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz"
LOCALE = "te-IN"
SCENARIOS_WE_NEED = ["alarm", "calendar", "lists"]
EXAMPLES_PER_SCENARIO = 5
SEED = 0  # fixed seed so the "random" examples are the same every run

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "massive"
ARCHIVE_PATH = RAW_DIR / "amazon-massive-dataset-1.1.tar.gz"
TELUGU_PATH = RAW_DIR / f"{LOCALE}.jsonl"


def download_archive() -> None:
    """Download the archive, unless it is already on disk."""
    if ARCHIVE_PATH.exists():
        print(f"Archive already downloaded: {ARCHIVE_PATH}")
        return
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {ARCHIVE_URL} ...")
    partial = ARCHIVE_PATH.with_suffix(".part")  # avoids a half-file if interrupted
    urllib.request.urlretrieve(ARCHIVE_URL, partial)
    partial.rename(ARCHIVE_PATH)
    print(f"Saved {ARCHIVE_PATH.stat().st_size / 1e6:.1f} MB")


def extract_telugu() -> None:
    """Copy only te-IN.jsonl out of the archive.

    We read the one file's bytes ourselves instead of calling extractall(),
    so nothing else in the archive is written to disk.
    """
    if TELUGU_PATH.exists():
        print(f"Telugu file already extracted: {TELUGU_PATH}")
        return
    with tarfile.open(ARCHIVE_PATH, "r:gz") as tar:
        member = next(m for m in tar.getmembers() if m.name.endswith(f"/{LOCALE}.jsonl"))
        TELUGU_PATH.write_bytes(tar.extractfile(member).read())
    print(f"Extracted {member.name} -> {TELUGU_PATH}")


def load_rows() -> list[dict]:
    """Each line of the .jsonl file is one JSON record (one utterance)."""
    with TELUGU_PATH.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def summarise(rows: list[dict]) -> None:
    print(f"\nTotal rows: {len(rows)}")

    print("\nRows per split:")
    for split, n in Counter(r["partition"] for r in rows).most_common():
        print(f"  {split:6} {n}")

    print("\nRows per split for the scenarios we need:")
    for scenario in SCENARIOS_WE_NEED:
        counts = Counter(r["partition"] for r in rows if r["scenario"] == scenario)
        print(f"  {scenario:9} train={counts['train']:5}  dev={counts['dev']:4}  "
              f"test={counts['test']:4}  total={sum(counts.values())}")

    kept = sum(1 for r in rows if r["scenario"] in SCENARIOS_WE_NEED)
    print(f"  -> {kept} of {len(rows)} rows ({kept / len(rows):.1%}) are alarm/calendar/lists")

    print("\nIntents inside those scenarios (all splits):")
    for intent, n in sorted(Counter(r["intent"] for r in rows
                                    if r["scenario"] in SCENARIOS_WE_NEED).items()):
        print(f"  {intent:20} {n}")

    rng = random.Random(SEED)
    for scenario in SCENARIOS_WE_NEED:
        train_rows = [r for r in rows if r["scenario"] == scenario and r["partition"] == "train"]
        print(f"\n=== {scenario}: {EXAMPLES_PER_SCENARIO} random train examples ===")
        for r in rng.sample(train_rows, EXAMPLES_PER_SCENARIO):
            print(f"  intent    : {r['intent']}")
            print(f"  text      : {r['utt']}")
            print(f"  annotated : {r['annot_utt']}")  # [slot_name : words] marks the details
            print()


def main() -> None:
    # Windows terminals may default to a non-UTF-8 code page; Telugu needs UTF-8.
    sys.stdout.reconfigure(encoding="utf-8")
    download_archive()
    extract_telugu()
    summarise(load_rows())


if __name__ == "__main__":
    main()
