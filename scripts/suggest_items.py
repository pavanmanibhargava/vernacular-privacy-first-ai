"""Suggest item_text for list commands with the untrained Gemma GGUF (llama.cpp).

MASSIVE does not label list items ("షాపింగ్ జాబితాకు పాలు జోడించాను" only tags షాపింగ్),
so the model suggests the item and a person reviews every suggestion (docs/schema.md, section 6).

What it does:
    1. Starts llama-server once, on this computer only (127.0.0.1), so the 3 GB model loads once.
    2. For every lists_createoradd / lists_remove row in train, dev and test, asks for the
       item words copied exactly from the sentence, or "none".
    3. Writes data/labels/item_suggestions.csv with an empty final_item column to fill by hand.

Dev and test suggestions are for reviewed SCORING labels only, never for training.

Run from the project root:
    python scripts/suggest_items.py --limit 10      # try a few rows first
    python scripts/suggest_items.py                 # all rows
"""

import argparse
import csv
import json
import random
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
OUT_PATH = PROJECT_ROOT / "data" / "labels" / "item_suggestions.csv"

LLAMA_SERVER = r"D:\tools\llama.cpp\b13364\llama-server.exe"
MODEL = r"D:\hf-cache\unsloth\gemma-4-E2B-it-GGUF\gemma-4-E2B-it-Q4_K_M.gguf"
HOST, PORT = "127.0.0.1", 8089  # local only: nothing leaves the laptop

LIST_INTENTS = ("lists_createoradd", "lists_remove")
COLUMNS = ["id", "split", "text", "list_text", "suggested_item", "final_item"]

# The examples below are made up, not taken from the dataset, so no dev/test text is used.
PROMPT = """Find the list item in this Telugu command: the actual thing to add to or remove from a list.
Copy the item words exactly as they appear in the command, with their endings. Do not include the list name.
Rules:
- If the command creates, deletes or reads a whole list, the item is none.
- Vague words are not items: ఒక అంశాన్ని (an item), దీన్ని (this), నేను (I), నా (my). Then the item is none.
- If there is no item, reply none.
Reply with the item words only.

Command: షాపింగ్ జాబితాకు పాలు జోడించు
List name: షాపింగ్
Item: పాలు

Command: నా జాబితా నుండి గుడ్లను తీసివేయి
List name: none
Item: గుడ్లను

Command: కొత్త జాబితాను రూపొందించు
List name: none
Item: none

Command: నా కిరాణా జాబితాను తొలగించు
List name: కిరాణా
Item: none

Command: నా జాబితాలో ఏమి ఉంది
List name: none
Item: none

Command: దీన్ని జాబితాకు జోడించు
List name: none
Item: none

Command: {text}
List name: {list_name}
Item:"""


# Tested on Day 2: the model finds real items well but never answers "none" by itself.
# On a sentence with no item it copies other words instead, so code turns those into "none".
LIST_WORDS = ("జాబితా", "లిస్టు", "లిస్ట్")  # "list": the suggestion is about the list itself
VAGUE_WORDS = {  # pronouns and generic words, not real items
    "దీన్ని", "దీనిని", "ఇది", "ఇవి", "వీటిని", "అది", "దాన్ని", "నేను", "నా", "నాకు", "మీరు", "నువ్వు",
    "ఏమి", "ఏదో", "ఏదైనా", "అంశం", "అంశాన్ని", "ఒక అంశం", "ఒక అంశాన్ని", "వస్తువు", "వస్తువును",
}


def filter_suggestion(suggestion: str, list_text: str | None) -> str:
    """Turn suggestions that are not real items into "none" (see the comment above)."""
    if suggestion == "none":
        return suggestion
    if any(word in suggestion for word in LIST_WORDS):
        return "none"
    if list_text and (suggestion in list_text or list_text in suggestion):
        return "none"  # the model copied the list name
    if suggestion in VAGUE_WORDS:
        return "none"
    return suggestion


def load_list_rows() -> list[dict]:
    rows = []
    for split in ("train", "dev", "test"):
        with (PROCESSED_DIR / f"{split}.jsonl").open(encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                if r["output"]["intent"] in LIST_INTENTS:
                    rows.append(r)
    return rows


def start_server(log_path: Path) -> subprocess.Popen:
    """Start llama-server and wait until the model is loaded."""
    log = log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [LLAMA_SERVER, "-m", MODEL, "--host", HOST, "--port", str(PORT),
         "-c", "2048", "-np", "1", "--reasoning", "off", "--no-webui"],
        stdout=log, stderr=subprocess.STDOUT,
    )
    for _ in range(180):  # up to 3 minutes
        if proc.poll() is not None:
            raise RuntimeError(f"llama-server stopped; see {log_path}")
        try:
            with urllib.request.urlopen(f"http://{HOST}:{PORT}/health", timeout=2) as r:
                if r.status == 200:
                    return proc
        except OSError:
            pass  # not ready yet (503 while loading, or not listening)
        time.sleep(1)
    proc.terminate()
    raise TimeoutError(f"llama-server did not become ready; see {log_path}")


def ask(text: str, list_name: str | None) -> str:
    body = {
        "messages": [{"role": "user", "content": PROMPT.format(text=text, list_name=list_name or "none")}],
        "temperature": 0,  # always the same answer for the same sentence
        "max_tokens": 40,
    }
    req = urllib.request.Request(
        f"http://{HOST}:{PORT}/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        answer = json.load(r)["choices"][0]["message"]["content"]
    return clean(answer)


def clean(answer: str) -> str:
    """Keep the first line, drop quotes, code marks and a repeated 'Item:' label."""
    line = answer.strip().strip("`").strip().splitlines()[0] if answer.strip() else ""
    if line.lower().startswith("item:"):
        line = line[5:]
    line = line.strip().strip("\"'“”‘’`.").strip()
    return "none" if line.lower() in ("none", "") else line


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, help="only this many rows (a fixed random sample)")
    parser.add_argument("--extra-train", type=int, default=0,
                        help="with --limit: also this many other train rows (another fixed sample)")
    parser.add_argument("--fresh-train", type=int,
                        help="only this many train rows not used in the earlier 10 + 10 checks (seed 2)")
    args = parser.parse_args()

    # Never overwrite a file that already has hand-made labels
    if OUT_PATH.exists():
        with OUT_PATH.open(encoding="utf-8-sig", newline="") as f:
            if any(row.get("final_item") for row in csv.DictReader(f)):
                sys.exit(f"{OUT_PATH} already has final_item values; not overwriting.")

    rows = load_list_rows()
    if args.limit:
        keep = set(random.Random(0).sample(range(len(rows)), args.limit))
        if args.extra_train:
            other_train = [i for i, r in enumerate(rows) if r["split"] == "train" and i not in keep]
            keep |= set(random.Random(1).sample(other_train, args.extra_train))
        rows = [r for i, r in enumerate(rows) if i in keep]
    elif args.fresh_train:
        # Rebuild the earlier check samples (--limit 10 --extra-train 10) and avoid them,
        # so the filter is tested on rows it was not designed on
        seen = set(random.Random(0).sample(range(len(rows)), 10))
        seen |= set(random.Random(1).sample(
            [i for i, r in enumerate(rows) if r["split"] == "train" and i not in seen], 10))
        fresh = [i for i, r in enumerate(rows) if r["split"] == "train" and i not in seen]
        keep = set(random.Random(2).sample(fresh, args.fresh_train))
        rows = [r for i, r in enumerate(rows) if i in keep]
    print(f"{len(rows)} list rows to label")

    log_path = Path(tempfile.gettempdir()) / "llama_server_suggest_items.log"
    print("Starting llama-server (loading the model)...")
    server = start_server(log_path)
    results, changed = [], 0
    try:
        start = time.perf_counter()
        for i, r in enumerate(rows, 1):
            raw = ask(r["text"], r["output"]["list_text"])
            suggestion = filter_suggestion(raw, r["output"]["list_text"])
            changed += suggestion != raw
            if len(rows) <= 50:  # small checks: show what the model said and what the filter kept
                print(f"  {r['id']} | {r['text']} | list={r['output']['list_text']} | model={raw} | final={suggestion}")
            results.append({
                "id": r["id"], "split": r["split"], "text": r["text"],
                "list_text": r["output"]["list_text"] or "",
                "suggested_item": suggestion, "final_item": "",
            })
            if i % 25 == 0 or i == len(rows):
                print(f"  {i}/{len(rows)} done")
        seconds = time.perf_counter() - start
    finally:
        server.terminate()
        server.wait()

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig: Excel then shows Telugu correctly when the file is opened
    with OUT_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(results)

    nones = sum(r["suggested_item"] == "none" for r in results)
    not_copied = sum(r["suggested_item"] != "none" and r["suggested_item"] not in r["text"] for r in results)
    print(f"\nWrote {OUT_PATH.relative_to(PROJECT_ROOT)}")
    print(f"{seconds:.0f} s total, {seconds / len(results):.1f} s per row")
    print(f"'none': {nones} (of which set by the code filter: {changed})  | item: {len(results) - nones}"
          f"  | not an exact copy of the sentence: {not_copied}")


if __name__ == "__main__":
    main()
