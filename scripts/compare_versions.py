"""Compare version 1 and version 2 on the same 100 dev rows, written in four styles.

    original : Telugu script                       results/gold_dev100.jsonl
    a        : English words in English letters    data/processed/dev100_a.jsonl
    b        : everything in English letters       data/processed/dev100_b.jsonl
    c        : common words swapped for English    data/processed/dev100_c.jsonl

Many rows in (a) and (c) have no word to change, so they are the same as the original. For these
two styles the scores are also shown for only the rows that changed.

What it does:
    1. Reuses version 1's Day 4 answers for the original style (results/preds_v1.jsonl).
    2. Loads one model at a time, asks with the same prompt and settings as Day 4, and saves each
       answer straight away to results/preds_<version>_<style>.jsonl.
       If a model already answered exactly the same text, that answer is copied: at temperature 0
       the same question gets the same answer. Copies are not counted in the times.
    3. Scores every finished style and saves results/compare_v1_v2.json.

If the laptop crashes, run the same command again: saved answers are skipped.
The test split and friends' clips are never read.

Run from the project root, with the app closed (it holds a model in memory):
    python scripts/compare_versions.py --check      # no model: check the files, score what is finished
    python scripts/compare_versions.py --limit 3    # try 3 new questions per version and style
    python scripts/compare_versions.py              # everything
"""

import argparse
import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path

import run_baseline as rb
from score import FIELDS, clean, parse_prediction, score, show

DATA_DIR = rb.PROJECT_ROOT / "data" / "processed"
STYLES = {"original": rb.GOLD_PATH, **{s: DATA_DIR / f"dev100_{s}.jsonl" for s in "abc"}}
V1_MODEL = "D:/models/v1/gemma-4-E2B-v1-Q4_K_M.gguf"  # written exactly as on Day 4: it is in the fingerprint
V2_DIR = Path("D:/models/v2")
VERSIONS = ("v1", "v2")
MIN_FREE_GB = 1.5  # the same limit as the app


# ---------------------------------------------------------------- files

def load_styles() -> dict[str, list[dict]]:
    """The rows of each style. Stops if they are not the same 100 dev rows in the same order."""
    styles = {name: rb.load_rows(path) for name, path in STYLES.items()}
    ids = [r["id"] for r in styles["original"]]
    for name, rows in styles.items():
        if [r.get("from_id", r["id"]) for r in rows] != ids or any(r["split"] != "dev" for r in rows):
            sys.exit(f"{STYLES[name]} does not hold the same dev rows as {STYLES['original']}")
    return styles


def changed_ids(styles: dict, name: str) -> set[str]:
    """Rows of a style whose text differs from the original."""
    return {r["id"] for r, o in zip(styles[name], styles["original"]) if r["text"] != o["text"]}


def find_v2() -> str:
    """The one GGUF file in D:/models/v2. Stops with a clear message if it is missing or not complete."""
    files = sorted(V2_DIR.glob("*.gguf"))
    if len(files) != 1:
        sys.exit(f"Expected one .gguf file in {V2_DIR}, found {len(files)}.")
    size, v1_size = files[0].stat().st_size, Path(V1_MODEL).stat().st_size
    if abs(size - v1_size) > 0.05 * v1_size:  # the same model in the same 4-bit format
        sys.exit(f"{files[0]} is {size / 1e9:.2f} GB but version 1 is {v1_size / 1e9:.2f} GB. "
                 "Is it still copying, or not Q4_K_M?")
    with files[0].open("rb") as f:
        if f.read(4) != b"GGUF":
            sys.exit(f"{files[0]} is not a GGUF file.")
    return files[0].as_posix()


def answers_path(version: str, style: str) -> Path:
    return rb.RESULTS_DIR / ("preds_v1.jsonl" if (version, style) == ("v1", "original") else f"preds_{version}_{style}.jsonl")


def fingerprint(*parts) -> str:
    """Changes when the prompt, the model or the rows change, so old and new answers cannot mix."""
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:12]


def check_day4_answers(rows: list[dict], messages: list[dict]) -> None:
    """Version 1's Day 4 answers must be complete and made with today's prompt and settings."""
    answers = rb.load_rows(answers_path("v1", "original"))
    if [a["id"] for a in answers] != [r["id"] for r in rows]:
        sys.exit("results/preds_v1.jsonl does not hold the same 100 rows.")
    if {a["prompt_id"] for a in answers} != {fingerprint(messages, V1_MODEL, rb.MAX_TOKENS)}:
        sys.exit("results/preds_v1.jsonl was made with another prompt or model, so it cannot be reused.")


# ---------------------------------------------------------------- asking a model

def answer_version(version: str, model: str, styles: dict, messages: list[dict], limit: int | None) -> None:
    """Every answer of one version that is not saved yet. The model is loaded only if it is needed."""
    size = Path(model).stat().st_size
    ids = {s: fingerprint(messages, model, size, rb.MAX_TOKENS, [r["text"] for r in rows]) for s, rows in styles.items()}
    known, todo = {}, {}  # text -> (id, saved answer); style -> rows
    for style, rows in styles.items():
        path = answers_path(version, style)
        if (version, style) != ("v1", "original"):  # Day 4's file is only read, never written
            done = rb.load_done(path, ids[style])   # repairs a line cut off by a crash
            todo[style] = [r for r in rows if r["id"] not in done]
        if path.exists():
            text = {r["id"]: r["text"] for r in rows}
            for a in rb.load_rows(path):
                known.setdefault(text[a["id"]], a)

    server = None
    try:
        for style, rows in todo.items():
            asked = 0
            print(f"\n{version}, {style}: {len(styles[style]) - len(rows)} already saved, {len(rows)} to do", flush=True)
            with answers_path(version, style).open("a", encoding="utf-8", newline="\n") as f:
                for i, r in enumerate(rows, 1):
                    if same := known.get(r["text"]):
                        row = {"id": r["id"], "prediction": same["prediction"], "seconds": None,
                               "finish": same["finish"], "copied_from": same["id"], "prompt_id": ids[style]}
                    else:
                        if limit is not None and asked >= limit:
                            continue
                        if server is None:
                            print(f"Loading {model} ...", flush=True)
                            server = rb.start_server(model)
                            rb.ask(messages, "hello")  # untimed: the server reads the long fixed prompt once
                        start = time.perf_counter()
                        answer, finish = rb.ask(messages, r["text"])
                        row = {"id": r["id"], "prediction": answer, "seconds": round(time.perf_counter() - start, 2),
                               "finish": finish, "prompt_id": ids[style]}
                        known[r["text"]] = row
                        asked += 1
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
                    os.fsync(f.fileno())  # really on disk now, not waiting in memory
                    if i % 10 == 0 or i == len(rows):
                        print(f"  {i}/{len(rows)}", flush=True)
    finally:
        if server is not None:
            server.terminate()
            server.wait()


def questions_left(version: str, styles: dict) -> int:
    """How many different texts the model still has to answer."""
    answered, needed = set(), set()
    for style, rows in styles.items():
        path = answers_path(version, style)
        done = {a["id"] for a in rb.load_rows(path)} if path.exists() else set()
        answered |= {r["text"] for r in rows if r["id"] in done}
        needed |= {r["text"] for r in rows}
    return len(needed - answered)


# ---------------------------------------------------------------- scoring

def all_right(gold: dict, raw: str) -> bool:
    """The whole answer is right: the intent, every field, and no extra value."""
    pred = parse_prediction(raw)
    return pred is not None and pred.get("intent") == gold["intent"] and \
        all(clean(pred.get(f)) == clean(gold.get(f)) for f in FIELDS)


def report(styles: dict) -> dict:
    """Print one table per finished style. Returns every score."""
    parts = [("original", None), ("a", None), ("a", "changed"), ("b", None), ("c", None), ("c", "changed")]
    results = {}
    for style, only in parts:
        title = f"{style}, only the rows that changed" if only else style
        answers = {}
        for v in VERSIONS:
            path = answers_path(v, style)
            answers[v] = {a["id"]: a for a in rb.load_rows(path)} if path.exists() else {}
        keep = changed_ids(styles, style) if only else {r["id"] for r in styles[style]}
        gold = {r["id"]: r["output"] for r in styles[style] if r["id"] in keep}
        ready = [v for v in VERSIONS if gold.keys() <= answers[v].keys()]
        missing = [v for v in VERSIONS if v not in ready]
        print(f"\n=== {title}: {len(gold)} rows" + (f"   (not finished: {', '.join(missing)})" if missing else ""))
        if not ready:
            continue

        res, right = {}, {}
        for v in ready:
            raw = {i: answers[v][i]["prediction"] for i in gold}
            right[v] = {i for i in gold if all_right(gold[i], raw[i])}
            # Day 4 was timed with little free memory, so its times are not used
            times = [] if (v, style) == ("v1", "original") else \
                [answers[v][i]["seconds"] for i in gold if answers[v][i]["seconds"] is not None]
            res[v] = {"whole_answer": {"count": len(right[v]), "total": len(gold), "rate": len(right[v]) / len(gold)},
                      **score(gold, raw), "cut_off": sum(answers[v][i]["finish"] != "stop" for i in gold),
                      "seconds": {"rows": len(times), "mean": statistics.mean(times), "median": statistics.median(times),
                                  "max": max(times)} if times else None}
        lines = [("Whole answer right", "whole_answer"), ("JSON parse rate", "json_parse"), ("Intent accuracy", "intent_accuracy"),
                 ("Unsupported accuracy", "unsupported_accuracy"), ("Invented (lower better)", "invented_overall")]
        print(f"{'':<26}" + "".join(f"{v:<20}" for v in ready))
        for text, k in lines:
            print(f"{text:<26}" + "".join(f"{show(res[v][k]).strip():<20}" for v in ready))
        print(f"{'Extra values':<26}" + "".join(f"{res[v]['extra_values']:<20}" for v in ready))
        for f in FIELDS:
            print(f"{f + ' when said':<26}" + "".join(f"{show(res[v]['field_match_when_said'][f]).strip():<20}" for v in ready))
        print(f"{'Seconds, mean / max':<26}" + "".join(
            f"{'{mean:.1f} / {max:.1f}'.format(**t) if (t := res[v]['seconds']) else 'not timed':<20}" for v in ready))
        if len(ready) == 2:
            fixed, broken = sorted(right["v2"] - right["v1"]), sorted(right["v1"] - right["v2"])
            print(f"v2 against v1, whole answer: {len(fixed)} rows newly right, {len(broken)} newly wrong")
            res["newly_right"], res["newly_wrong"] = fixed, broken
        results[title] = {"rows": len(gold), **res}
    return results


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Compare version 1 and version 2 on 100 dev rows in four styles.")
    parser.add_argument("--check", action="store_true", help="load no model: check the files and score what is finished")
    parser.add_argument("--limit", type=int, help="at most N new questions per version and style")
    args = parser.parse_args()

    styles, messages = load_styles(), rb.build_messages()["zeroshot"]
    check_day4_answers(styles["original"], messages)
    print("Rows that changed: " + ", ".join(f"{s} {len(changed_ids(styles, s))}" for s in "abc"))
    print("Questions left: " + ", ".join(f"{v} {questions_left(v, styles)}" for v in VERSIONS))

    if not args.check:
        models = {"v1": V1_MODEL, "v2": find_v2()}  # both are checked before the long run starts
        if any(questions_left(v, styles) for v in VERSIONS):
            sys.path.insert(0, str(rb.PROJECT_ROOT / "src"))
            from model import free_memory_gb
            if (free := free_memory_gb()) < MIN_FREE_GB:
                sys.exit(f"Only {free:.1f} GB of memory is free. Close the app and other programs first.")
        for version, model in models.items():
            answer_version(version, model, styles, messages, args.limit)

    results = report(styles)
    if not args.check:
        path = rb.RESULTS_DIR / "compare_v1_v2.json"
        path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nSaved {path.relative_to(rb.PROJECT_ROOT).as_posix()}")


if __name__ == "__main__":
    main()
