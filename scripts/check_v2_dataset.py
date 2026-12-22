"""Check the version 2 data before training. Prints PASS or FAIL for each rule in
docs/v2_data_plan.md and stops with an error code if any rule fails.

It reads the finished files, so it also catches mistakes made by the builder.

Run from the project root (--tokens also measures row length with llama-server, about 1 minute):
    python scripts/check_v2_dataset.py --tokens
"""

import argparse
import json
import re
import subprocess
import sys
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from build_v2_dataset import COPIES, OUT_DIR, PROJECT_ROOT, RAW_PATH, convert, labels_are_copies, same
from run_baseline import HOST, PORT, SAMPLE_SIZE, SYSTEM_PROMPT, load_rows, pick_sample, start_server

MAX_TOKENS = 512
TELUGU = re.compile("[\u0c00-\u0c7f]")
failed = []


def check(name: str, problems: list, note: str = "") -> None:
    print(f"{'FAIL' if problems else 'PASS'}  {name}: {len(problems)} problems{' | ' + note if note else ''}")
    for p in problems[:5]:
        print("        ", p)
    if problems:
        failed.append(name)


def known(name: str, problems: list, expected: int) -> None:
    """An issue in the version 1 rows that we keep on purpose (docs/v2_data_plan.md).
    It fails only if the number of cases is not the one written down."""
    if len(problems) == expected:
        print(f"KNOWN {name}: {expected}, kept on purpose")
    else:
        check(f"{name} (expected {expected})", problems or ["none found"])


def repeats(rows: list[dict]) -> list[str]:
    seen, out = set(), []
    for r in rows:
        if same(r["text"]) in seen:
            out.append(f"{r['id']}: {r['text']}")
        seen.add(same(r["text"]))
    return out


def two_labels(rows: list[dict]) -> list[str]:
    labels = defaultdict(set)
    for r in rows:
        labels[same(r["text"])].add(json.dumps(r["output"], ensure_ascii=False))
    return [f"{text}: {sorted(x)}" for text, x in labels.items() if len(x) > 1]


def longest_row(rows: list[dict]) -> tuple[int, str]:
    """Tokens in the longest training text, counted with the real Gemma tokenizer."""
    def count(r: dict) -> tuple[int, str]:
        text = (f"<|turn>system\n{SYSTEM_PROMPT}<turn|>\n<|turn>user\n{r['text']}<turn|>\n"
                f"<|turn>model\n{json.dumps(r['output'], ensure_ascii=False)}<turn|>\n")
        body = json.dumps({"content": text, "add_special": True, "parse_special": True}).encode()
        request = urllib.request.Request(f"http://{HOST}:{PORT}/tokenize", data=body,
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as reply:
            return len(json.load(reply)["tokens"]), r["id"]

    server = start_server()
    try:
        with ThreadPoolExecutor(4) as pool:
            return max(pool.map(count, rows))
    finally:
        server.terminate()
        server.wait()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--tokens", action="store_true")
    args = parser.parse_args()

    v1, dev = load_rows(OUT_DIR / "train.jsonl"), load_rows(OUT_DIR / "dev.jsonl")
    v2 = load_rows(OUT_DIR / "train_v2.jsonl")
    old, new = v2[: len(v1)], v2[len(v1):]
    dev100 = {s: load_rows(OUT_DIR / f"dev100_{s}.jsonl") for s in "abc"}
    dev_loss = load_rows(OUT_DIR / "dev_loss_v2.jsonl")

    # 1. The version 1 files and rows are unchanged
    changed = subprocess.run(["git", "status", "--porcelain", "--", "data/processed/train.jsonl", "data/processed/dev.jsonl",
                              "data/processed/test.jsonl"], cwd=PROJECT_ROOT, capture_output=True, text=True, check=True).stdout
    check("version 1 files unchanged", changed.splitlines())
    check("all version 1 rows kept", [] if old == v1 else ["the first rows differ from train.jsonl"], f"{len(old)} rows")

    # 2. Counts, and only train rows used
    counts = Counter(r["style"] for r in new)
    check("copies per style", [] if counts == COPIES else [str(counts)], str(dict(counts)))
    sources = {r["id"]: r for r in v1}
    check("new rows come from train", [r["id"] for r in new if r["from_id"] not in sources or r["split"] != "train"])

    # 3. Labels
    check("new labels are exact copies of the text", [r["id"] for r in new if not labels_are_copies(r["text"], r["output"])])
    check("intent and empty fields unchanged", [r["id"] for r in new if r["output"]["intent"] != sources[r["from_id"]]["output"]["intent"]
          or [(k, v is None) for k, v in r["output"].items()] != [(k, v is None) for k, v in sources[r["from_id"]]["output"].items()]])
    check("style b has no Telugu letters", [f"{r['id']}: {r['text']}" for r in new if r["style"][0] == "b" and TELUGU.search(r["text"])])
    not_copies = sum(not labels_are_copies(r["text"], r["output"]) for r in old)
    print(f"INFO  version 1 rows with a joined or part-word label (kept as they are): {not_copies}")

    # 4. Nothing from dev or test
    held_out = [{"id": "x", "text": r["utt"], "output": {}} for r in load_rows(RAW_PATH) if r["partition"] != "train"]
    banned = {same(r["text"]) for r in held_out}
    banned |= {same(convert(r, s, usual_spelling=True)[0]) for r in held_out for s in COPIES}
    banned |= {same(r["text"]) for rows in (*dev100.values(), dev_loss) for r in rows}
    check("no new row matches a dev or test sentence", [f"{r['id']}: {r['text']}" for r in new if same(r["text"]) in banned],
          f"compared with {len(banned):,} sentences")
    in_old = {same(r["text"]) for r in old}
    hits = [f"{r['id']}: {r['text']}" for rows in dev100.values() for r in rows if same(r["text"]) in in_old]
    check("no scored dev copy matches a version 1 row", hits)

    # 5. Repeats. Version 1 rows are reported separately from the new ones.
    old_repeats, all_repeats = repeats(old), repeats(v2)
    check("no repeats among or against the new rows", all_repeats[len(old_repeats):])
    known("repeated version 1 rows", old_repeats, 26)
    old_two = two_labels(old)
    check("no text with two labels, new rows", [t for t in two_labels(v2) if t not in old_two])
    known("version 1 sentences with two labels", old_two, 1)

    # 6. Dev sets
    scored = {r["id"] for r in pick_sample(dev, SAMPLE_SIZE)}
    check("dev copies use the 100 scored rows", [s for s, rows in dev100.items() if {r["from_id"] for r in rows} != scored])
    ids = [r.get("from_id", r["id"]) for r in dev_loss]
    check("dev loss rows are 200 different, unscored dev rows", [i for i in ids if i in scored] + ([] if len(set(ids)) == 200 else ["repeats"]))
    print("INFO  dev loss rows per style:", dict(Counter(r.get("style", "original") for r in dev_loss)))
    print("INFO  scored dev rows that changed:", {s: sum(r["text"] != o["text"] for r, o in zip(rows, pick_sample(dev, SAMPLE_SIZE))) for s, rows in dev100.items()})

    if args.tokens:
        longest, row_id = longest_row(v2 + dev_loss)
        check(f"longest row is under {MAX_TOKENS} tokens", [row_id] if longest >= MAX_TOKENS else [], f"longest {longest} ({row_id})")

    print("\nAll checks passed" if not failed else f"\n{len(failed)} FAILED: {', '.join(failed)}")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
