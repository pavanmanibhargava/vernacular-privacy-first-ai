"""Score model predictions against gold rows (format: docs/schema.md).

Gold file       : rows like data/processed/dev.jsonl
                  {"id": ..., "output": {"intent": ..., <fields>}, ...}
Predictions file: same ids, with the model's raw, unedited answer as a string
                  {"id": ..., "prediction": "<what the model wrote>"}

Run from the project root:
    python scripts/score.py data/processed/dev.jsonl predictions.jsonl --run-name baseline_dev

Prints a table and saves results/<run_name>.json.
"""

import argparse
import json
import re
import sys
from pathlib import Path

from build_dataset import GROUP_FIELDS

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = PROJECT_ROOT / "results"

# Every *_text field once, in schema order
FIELDS = list(dict.fromkeys(f for fields in GROUP_FIELDS.values() for f in fields))

# The whole answer is one ```json ... ``` block (the word "json" is optional)
FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


def parse_prediction(raw: str) -> dict | None:
    """Turn the model's raw answer into a dict, or None for a parse failure."""
    text = raw.strip()
    fenced = FENCE.fullmatch(text)
    if fenced:
        text = fenced.group(1)
    try:
        parsed = json.loads(text)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None  # e.g. a bare list is no use


def clean(value):
    """Trim and collapse spaces. An empty string means the same as null."""
    if isinstance(value, str):
        return " ".join(value.split()) or None
    return value


def ratio(correct: int, total: int) -> dict:
    """Keep the counts next to the rate. The rate is None when there is nothing to count."""
    return {"count": correct, "total": total, "rate": correct / total if total else None}


def score(gold: dict[str, dict], predictions: dict[str, str]) -> dict:
    """Compare gold outputs (id -> dict) with raw predictions (id -> string)."""
    parsed_ok = intent_ok = unsupported_ok = unsupported_total = extra_values = 0
    # Per field: [count, total]
    match_all = {f: [0, 0] for f in FIELDS}
    match_said = {f: [0, 0] for f in FIELDS}
    invented = {f: [0, 0] for f in FIELDS}

    for row_id, gold_output in gold.items():
        pred = parse_prediction(predictions[row_id])
        is_unsupported = gold_output["intent"] == "unsupported"
        unsupported_total += is_unsupported
        if pred is None:
            continue  # stays in the intent and unsupported totals, so it counts as wrong
        parsed_ok += 1

        right_intent = pred.get("intent") == gold_output["intent"]
        intent_ok += right_intent
        unsupported_ok += is_unsupported and right_intent

        for field in FIELDS:
            pred_value = clean(pred.get(field))
            if field not in gold_output:
                # This intent does not have the field, so any value here is extra
                extra_values += right_intent and pred_value is not None
                continue
            gold_value = clean(gold_output[field])
            if gold_value is None:
                invented[field][0] += pred_value is not None
                invented[field][1] += 1
            if right_intent:
                same = pred_value == gold_value
                match_all[field][0] += same
                match_all[field][1] += 1
                if gold_value is not None:
                    match_said[field][0] += same
                    match_said[field][1] += 1

    return {
        "rows": len(gold),
        "json_parse": ratio(parsed_ok, len(gold)),
        "parse_failures": len(gold) - parsed_ok,
        "intent_accuracy": ratio(intent_ok, len(gold)),
        "unsupported_accuracy": ratio(unsupported_ok, unsupported_total),
        "field_match": {f: ratio(*match_all[f]) for f in FIELDS},
        "field_match_when_said": {f: ratio(*match_said[f]) for f in FIELDS},
        "invented_overall": ratio(sum(c for c, _ in invented.values()),
                                  sum(t for _, t in invented.values())),
        "invented": {f: ratio(*invented[f]) for f in FIELDS},
        "extra_values": extra_values,
    }


def load_jsonl(path: Path, key: str) -> dict:
    """Read a JSONL file into id -> row[key]. Stop on a repeated id."""
    out = {}
    with path.open(encoding="utf-8-sig") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            if row["id"] in out:
                sys.exit(f"{path}: id {row['id']} appears twice")
            out[row["id"]] = row[key]
    return out


def show(r: dict) -> str:
    """Format one ratio, e.g. ' 85.0% (17/20)'."""
    if r["rate"] is None:
        return "n/a"
    return f"{r['rate']:6.1%} ({r['count']}/{r['total']})"


def print_report(run_name: str, res: dict) -> None:
    """Print the results as two small tables."""
    print(f"Run: {run_name}   rows: {res['rows']}\n")
    print(f"{'JSON parse rate':<24}{show(res['json_parse'])}")
    print(f"{'Intent accuracy':<24}{show(res['intent_accuracy'])}")
    print(f"{'Unsupported accuracy':<24}{show(res['unsupported_accuracy'])}")
    print(f"{'Invented values':<24}{show(res['invented_overall'])}   lower is better")
    print(f"{'Extra values':<24}{res['extra_values']:>6}   fields the intent does not have")

    print(f"\n{'Field':<14}{'Match (all)':<22}{'Match (when said)':<22}{'Invented':<22}")
    for f in FIELDS:
        print(f"{f:<14}{show(res['field_match'][f]):<22}"
              f"{show(res['field_match_when_said'][f]):<22}{show(res['invented'][f]):<22}")
    print("\nMatch columns only use rows where the predicted intent is right.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Score predictions against gold rows.")
    parser.add_argument("gold", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("--run-name", required=True, help="saved as results/<run_name>.json")
    args = parser.parse_args()

    gold = load_jsonl(args.gold, "output")
    predictions = load_jsonl(args.predictions, "prediction")
    if gold.keys() != predictions.keys():
        sys.exit(f"ids differ: {len(gold.keys() - predictions.keys())} gold rows have no "
                 f"prediction, {len(predictions.keys() - gold.keys())} predictions have no gold row")

    results = score(gold, predictions)
    print_report(args.run_name, results)

    RESULTS_DIR.mkdir(exist_ok=True)
    out_path = RESULTS_DIR / f"{args.run_name}.json"
    info = {"run_name": args.run_name, "gold_file": args.gold.as_posix(),
            "predictions_file": args.predictions.as_posix()}
    out_path.write_text(json.dumps(info | results, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    print(f"\nSaved {out_path.relative_to(PROJECT_ROOT).as_posix()}")


if __name__ == "__main__":
    main()
