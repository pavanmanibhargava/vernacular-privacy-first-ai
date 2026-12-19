"""Day 3 baseline: ask the UNTRAINED Gemma for JSON on 100 dev rows, in two versions.

zeroshot: a system prompt with the format (docs/schema.md) and the allowed intents
3shot   : the same prompt plus 3 fixed train examples (alarm, calendar, unsupported)

What it does:
    1. Picks 100 dev rows (fixed seed, same mix of intents as dev) and saves them to
       results/gold_dev100.jsonl, the gold file for score.py. The test split is never read.
    2. Starts llama-server once, on this computer only, so the 3 GB model loads once.
    3. Saves each raw answer and its time straight away to results/preds_<version>.jsonl.

If the laptop crashes, run the same command again: rows already saved are skipped.

Run from the project root:
    python scripts/run_baseline.py --limit 3    # try the first 3 rows of each version
    python scripts/run_baseline.py              # all 100 rows of each version
Then score each version:
    python scripts/score.py results/gold_dev100.jsonl results/preds_zeroshot.jsonl --run-name baseline_zeroshot
    python scripts/score.py results/gold_dev100.jsonl results/preds_3shot.jsonl --run-name baseline_3shot

To test a trained model, give its GGUF and a short name. It gets the zero-shot prompt only,
on the same 100 rows, and its answers go to results/preds_<name>.jsonl:
    python scripts/run_baseline.py --model D:/models/v1/gemma-4-E2B-v1-Q4_K_M.gguf --name v1
"""

import argparse
import hashlib
import json
import os
import random
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TRAIN_PATH = PROJECT_ROOT / "data" / "processed" / "train.jsonl"
DEV_PATH = PROJECT_ROOT / "data" / "processed" / "dev.jsonl"
RESULTS_DIR = PROJECT_ROOT / "results"
GOLD_PATH = RESULTS_DIR / "gold_dev100.jsonl"

LLAMA_SERVER = r"D:\tools\llama.cpp\b13364\llama-server.exe"  # CPU-only build
MODEL = r"D:\hf-cache\unsloth\gemma-4-E2B-it-GGUF\gemma-4-E2B-it-Q4_K_M.gguf"
HOST, PORT = "127.0.0.1", 8089  # local only: nothing leaves the laptop

SEED = 0
SAMPLE_SIZE = 100
MAX_TOKENS = 300  # well above the longest correct answer; stops a runaway answer
EXAMPLE_IDS = ("massive-4717", "massive-6844", "massive-874")  # alarm, calendar, unsupported

SYSTEM_PROMPT = """You turn one command, in Telugu or mixed Telugu-English, into one JSON object.
Reply with the JSON object only: no explanation and no code block.

Allowed intents, and the keys each one uses after "intent":
- alarm_set (set an alarm), alarm_query (ask about alarms), alarm_remove (delete an alarm):
  date_text, time_text, repeat_text
- calendar_set (add an event or reminder), calendar_query (ask about events), calendar_remove (delete an event):
  date_text, time_text, repeat_text, event_text, people_text, place_text
- lists_createoradd (make a list or add to it), lists_query (ask about a list), lists_remove (delete a list or an item in it):
  list_text, item_text
- unsupported (anything else, such as weather, music, news or email):
  no other keys

Meaning of the keys:
- date_text: which day
- time_text: clock time or part of day
- repeat_text: how often
- event_text: what the event is
- people_text: who it is with
- place_text: where
- list_text: which list
- item_text: what to add to or remove from a list

Rules:
- Use only the intents above, spelled exactly the same.
- Always include every key of the intent, in the order shown, and no other keys.
- Copy the user's own words exactly. Do not translate or convert them.
- If the user did not say a detail, its value is null. Never guess a value."""


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def pick_sample(rows: list[dict], n: int) -> list[dict]:
    """Pick n rows with the same share of each intent as in rows."""
    by_intent = defaultdict(list)
    for r in rows:
        by_intent[r["output"]["intent"]].append(r)

    # Exact shares are fractions (70/526 of 100 = 13.3). Round all down, then give the
    # places left over to the intents that lost the biggest fraction.
    exact = {i: n * len(group) / len(rows) for i, group in by_intent.items()}
    quota = {i: int(share) for i, share in exact.items()}
    by_fraction = sorted(exact, key=lambda i: (quota[i] - exact[i], i))
    for i in by_fraction[: n - sum(quota.values())]:
        quota[i] += 1

    rng = random.Random(SEED)
    keep = {r["id"] for i in sorted(by_intent) for r in rng.sample(by_intent[i], quota[i])}
    return [r for r in rows if r["id"] in keep]


def build_messages() -> dict[str, list[dict]]:
    """The fixed start of the chat for each version. The command is added at the end."""
    system = {"role": "system", "content": SYSTEM_PROMPT}
    train = {r["id"]: r for r in load_rows(TRAIN_PATH)}
    shots = []
    for example_id in EXAMPLE_IDS:
        r = train[example_id]
        shots.append({"role": "user", "content": r["text"]})
        shots.append({"role": "assistant", "content": json.dumps(r["output"], ensure_ascii=False)})
    return {"zeroshot": [system], "3shot": [system, *shots]}


def load_done(path: Path, prompt_id: str) -> set[str]:
    """Ids already answered. A line cut off by a crash is removed, so its row runs again."""
    if not path.exists():
        return set()
    good = []
    lines = path.read_bytes().splitlines()
    for line in lines:
        try:
            good.append(json.loads(line))
        except ValueError:
            print(f"  {path.name}: removing a damaged line")
    if any(r["prompt_id"] != prompt_id for r in good):
        sys.exit(f"{path.name} was made with a different prompt or model. Move or delete it first.")
    # Always rewrite: this also restores a missing final line break
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in good)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return {r["id"] for r in good}


def start_server(model: str = MODEL) -> subprocess.Popen:
    """Start llama-server and wait until the model is loaded."""
    with socket.socket() as s:
        if s.connect_ex((HOST, PORT)) == 0:
            sys.exit(f"Port {PORT} is in use, probably by a llama-server left over from a crash. "
                     "Close it (Task Manager: llama-server.exe) and run this again.")
    log_path = Path(tempfile.gettempdir()) / "llama_server_baseline.log"
    with log_path.open("w", encoding="utf-8") as log:
        proc = subprocess.Popen(
            [LLAMA_SERVER, "-m", model, "--host", HOST, "--port", str(PORT),
             "-c", "4096", "-np", "1", "--reasoning", "off", "--no-webui"],
            stdout=log, stderr=subprocess.STDOUT,
        )
    try:
        for _ in range(180):  # up to 3 minutes
            if proc.poll() is not None:
                raise RuntimeError(f"llama-server stopped; see {log_path}")
            try:
                with urllib.request.urlopen(f"http://{HOST}:{PORT}/health", timeout=2):
                    return proc
            except OSError:
                time.sleep(1)  # not ready yet
        raise TimeoutError(f"llama-server did not become ready; see {log_path}")
    except BaseException:
        proc.terminate()
        raise


def ask(messages: list[dict], text: str) -> tuple[str, str]:
    """Send one command. Returns the raw answer and why it stopped ("stop" or "length")."""
    body = {
        "messages": [*messages, {"role": "user", "content": text}],
        "temperature": 0,  # always take the most likely word
        "max_tokens": MAX_TOKENS,
    }
    req = urllib.request.Request(
        f"http://{HOST}:{PORT}/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        choice = json.load(r)["choices"][0]
    return choice["message"]["content"], choice["finish_reason"]


def run_version(name: str, messages: list[dict], prompt_id: str, rows: list[dict], done: set) -> None:
    """Answer every row that is not done yet, saving after each one."""
    todo = [r for r in rows if r["id"] not in done]
    print(f"\n{name}: {len(rows) - len(todo)} already done, {len(todo)} to do")
    if not todo:
        return
    # Untimed: the server reads the long fixed prompt once and remembers it, so the first
    # timed row is not slower than the others
    ask(messages, "hello")
    with (RESULTS_DIR / f"preds_{name}.jsonl").open("a", encoding="utf-8", newline="\n") as f:
        for i, r in enumerate(todo, 1):
            start = time.perf_counter()
            answer, finish = ask(messages, r["text"])
            seconds = time.perf_counter() - start
            f.write(json.dumps({"id": r["id"], "prediction": answer, "seconds": round(seconds, 2),
                                "finish": finish, "prompt_id": prompt_id}, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())  # really on disk now, not waiting in memory
            if i % 10 == 0 or i == len(todo):
                print(f"  {i}/{len(todo)} done", flush=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, help="only the first N of the 100 rows")
    parser.add_argument("--model", default=MODEL, help="another GGUF file; needs --name")
    parser.add_argument("--name", help="with --model: save answers as results/preds_<name>.jsonl")
    args = parser.parse_args()
    if (args.model != MODEL) != bool(args.name):
        parser.error("use --model and --name together")
    if not Path(args.model).is_file():
        parser.error(f"model file not found: {args.model}")

    RESULTS_DIR.mkdir(exist_ok=True)
    rows = pick_sample(load_rows(DEV_PATH), SAMPLE_SIZE)
    with GOLD_PATH.open("w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    rows = rows[: args.limit]

    versions = build_messages()
    if args.name:
        if args.name in versions:
            parser.error(f"--name {args.name} is already used for the untrained model")
        versions = {args.name: versions["zeroshot"]}
    # A short fingerprint of everything that shapes the answers, so a rerun after a prompt
    # change cannot mix old and new answers in one file
    prompt_ids = {name: hashlib.sha256(json.dumps([messages, args.model, MAX_TOKENS]).encode()).hexdigest()[:12]
                  for name, messages in versions.items()}
    done = {name: load_done(RESULTS_DIR / f"preds_{name}.jsonl", prompt_ids[name]) for name in versions}

    if any(r["id"] not in done[name] for name in versions for r in rows):
        print("Starting llama-server (loading the model)...", flush=True)
        server = start_server(args.model)
        try:
            for name, messages in versions.items():
                run_version(name, messages, prompt_ids[name], rows, done[name])
        finally:
            server.terminate()
            server.wait()

    print("\nSeconds per row:")
    for name in versions:
        preds = load_rows(RESULTS_DIR / f"preds_{name}.jsonl")
        times = [p["seconds"] for p in preds]
        cut = sum(p["finish"] != "stop" for p in preds)
        print(f"  {name:<9} rows {len(times)}  mean {statistics.mean(times):.1f}  "
              f"median {statistics.median(times):.1f}  max {max(times):.1f}  cut off: {cut}")


if __name__ == "__main__":
    main()
