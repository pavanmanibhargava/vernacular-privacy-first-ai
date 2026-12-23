"""The final test: three separate parts, each run once at the very end.

    massive : 740 MASSIVE test rows              untrained model, version 1 and version 2
    clips   : friends 3 to 6, voice clips        Shruti once, then version 1 and version 2
    typed   : typed messages, not friends 1, 2   version 1 and version 2

Nothing here needs the internet: every part can run with Wi-Fi off.

Each part needs --final to touch final data. With --dry-run it uses other data instead:
    massive : 5 dev rows                clips : friends 1 and 2                typed : 5 dev rows in English letters

Every answer is saved straight away. If the laptop crashes, run the same command again: saved answers are
skipped, and a line that was cut off is repaired. When everything is saved, the same command only scores
again and loads no model. If the prompt, a model, a sentence or a correct answer changes, it stops, so old
and new answers cannot mix.

The screen shows only totals, never a friend's words. Answers to friends' sentences stay in data/friends/
(ignored by git). Totals, and the answers to MASSIVE rows, go to results/final/.

Run from the project root with the project's .venv, with the app closed:
    .venv\\Scripts\\python.exe scripts\\final_test.py clips --dry-run
    .venv\\Scripts\\python.exe scripts\\final_test.py typed --check      # checks the typed labels, loads no model
    .venv\\Scripts\\python.exe scripts\\final_test.py massive --final
"""

import argparse
import csv
import json
import os
import statistics
import sys
import time
from pathlib import Path

import run_baseline as rb
import test_voice as tv
from build_dataset import GROUP_FIELDS
from compare_versions import MIN_FREE_GB, V1_MODEL, all_right, find_v2, fingerprint
from score import FIELDS, clean, parse_prediction, score, show

TEST_PATH = rb.PROJECT_ROOT / "data" / "processed" / "test.jsonl"
DEV_LETTERS = rb.PROJECT_ROOT / "data" / "processed" / "dev100_b.jsonl"
PRIVATE_DIR = rb.PROJECT_ROOT / "data" / "friends"
TYPED_PATH = PRIVATE_DIR / "typed_messages.csv"
PUBLIC_DIR = rb.RESULTS_DIR / "final"
DRY_ROWS = 5
VERSIONS = {"massive": ("untrained", "v1", "v2"), "clips": ("v1", "v2"), "typed": ("v1", "v2")}
INTENTS = ["alarm_set", "alarm_query", "alarm_remove", "calendar_set", "calendar_query", "calendar_remove",
           "lists_createoradd", "lists_query", "lists_remove", "unsupported"]


def model_path(version: str) -> str:
    return {"untrained": lambda: rb.MODEL, "v1": lambda: V1_MODEL, "v2": find_v2}[version]()


# ---------------------------------------------------------------- typed messages

def check_typed() -> list[dict]:
    """The labelled typed messages. Problems are shown as row and column only, never the words."""
    columns = ["friend", "message", "intent", *FIELDS]
    if not TYPED_PATH.exists():
        with TYPED_PATH.open("w", encoding="utf-8-sig", newline="") as f:  # utf-8-sig: Excel then reads Telugu
            csv.writer(f).writerow(columns)
        sys.exit(f"Made an empty table: {TYPED_PATH}. Fill one row per message, then run this again.")
    with TYPED_PATH.open(encoding="utf-8-sig", newline="") as f:
        table = list(csv.DictReader(f))
    if not table or list(table[0]) != columns:
        sys.exit(f"{TYPED_PATH.name} has no messages yet, or its columns are not: {', '.join(columns)}")

    rows, problems = [], []
    for n, r in enumerate(table, 2):  # row 1 in Excel is the header
        r = {k: clean(v or "") for k, v in r.items() if k in columns}
        wrong = [k for k in ("friend", "message") if not r[k]]
        if r["friend"] and not r["friend"].isdigit():
            wrong.append("friend (a number)")
        if r["intent"] not in INTENTS:
            problems.append(f"row {n}: intent")
            continue
        fields = GROUP_FIELDS.get(r["intent"].split("_")[0], ())
        said = tv.words(r["message"] or "")
        for k in FIELDS:
            if r[k] and k not in fields:
                wrong.append(f"{k} (this intent does not have it)")
            elif r[k] and not all(any(s.startswith(w) for s in said) for w in tv.words(r[k])):  # "7" is fine for "7ki"
                wrong.append(f"{k} (not copied from the message)")
        problems += [f"row {n}: {w}" for w in wrong]
        rows.append({"id": f"typed-{n}", "friend": r["friend"], "text": r["message"],
                     "output": {"intent": r["intent"], **{k: r[k] for k in fields}}})
    if problems:
        sys.exit("Please fix these first:\n  " + "\n  ".join(problems))
    final = [r for r in rows if int(r["friend"]) not in tv.TUNING_FRIENDS]
    print(f"Typed messages: {len(rows)}, labels fine. In the final test: {len(final)} "
          f"from {len({r['friend'] for r in final})} friends (friends 1 and 2 are left out).")
    return final


# ---------------------------------------------------------------- answers, saved one by one

def save(path: Path, row: dict) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())  # really on disk now, not waiting in memory


def ask_all(version: str, questions: list[tuple[str, str]], gold: dict, path: Path) -> dict[str, dict]:
    """One model answers every (id, sentence) that is not saved yet. Returns all its answers by id."""
    messages, model = rb.build_messages()["zeroshot"], model_path(version)
    run_id = fingerprint(messages, model, Path(model).stat().st_size, rb.MAX_TOKENS, questions, gold)
    done = rb.load_done(path, run_id)  # repairs a cut-off line; stops if anything changed
    todo = [q for q in questions if q[0] not in done]
    print(f"{version}: {len(done)} saved, {len(todo)} to do", flush=True)
    if todo:
        server = rb.start_server(model)
        try:
            rb.ask(messages, "hello")  # untimed: the server reads the long fixed prompt once
            for n, (row_id, text) in enumerate(todo, 1):
                start = time.perf_counter()
                answer, finish = rb.ask(messages, text)
                save(path, {"id": row_id, "prediction": answer, "seconds": round(time.perf_counter() - start, 2),
                            "finish": finish, "prompt_id": run_id})
                if n % 20 == 0 or n == len(todo):
                    print(f"  {n}/{len(todo)}", flush=True)
        finally:
            server.terminate()
            server.wait()
    return {a["id"]: a for a in rb.load_rows(path)}


def hear_all(clips: list[dict], path: Path) -> dict[str, dict]:
    """Shruti's text for every clip. Both versions get the same text."""
    run_id = fingerprint(tv.MODEL_DIR, tv.LANGUAGE, tv.PAD_SECONDS, [c["clip_file"] for c in clips])
    done = rb.load_done(path, run_id)
    todo = [c for c in clips if c["clip_file"] not in done]
    print(f"Shruti: {len(done)} saved, {len(todo)} to do", flush=True)
    if todo:
        from shruti_onnx import Shruti
        shruti = Shruti.load("te", model=tv.MODEL_DIR)
        wav_dir = tv.CLIPS_DIR / "wav"
        wav_dir.mkdir(exist_ok=True)
        for c in todo:
            src = tv.CLIPS_DIR / "audio" / c["clip_file"]
            wav, _ = tv.to_16k_mono_wav(src, wav_dir / f"{src.stem}.wav")
            start = time.perf_counter()
            text = shruti.transcribe(str(wav), language=tv.LANGUAGE)["text"]
            save(path, {"id": c["clip_file"], "text": text, "seconds": round(time.perf_counter() - start, 2),
                        "prompt_id": run_id})
        del shruti  # free its memory before the big model loads
    return {a["id"]: a for a in rb.load_rows(path)}


# ---------------------------------------------------------------- scores

def totals(gold: dict[str, dict], answers: dict[str, dict]) -> dict:
    """Counts only. "Details said" also counts rows with a wrong intent, as in the Day 5 voice test."""
    raw = {i: answers[i]["prediction"] for i in gold}
    said = right = 0
    for i, g in gold.items():
        pred = parse_prediction(raw[i]) or {}
        for f in FIELDS:
            if clean(g.get(f)) is not None:
                said, right = said + 1, right + (clean(pred.get(f)) == clean(g[f]))
    whole = sum(all_right(gold[i], raw[i]) for i in gold)
    seconds = [answers[i]["seconds"] for i in gold]
    return {"whole_answer": {"count": whole, "total": len(gold), "rate": whole / len(gold)},
            "details_said": {"count": right, "total": said, "rate": right / said if said else None},
            **score(gold, raw), "cut_off": sum(answers[i]["finish"] != "stop" for i in gold),
            "seconds": {"median": statistics.median(seconds), "slowest": max(seconds)}}


def changes(gold: dict, old: dict, new: dict) -> dict:
    """How many whole answers the newer model fixed and broke."""
    a, b = ({i for i in gold if all_right(gold[i], x[i]["prediction"])} for x in (old, new))
    return {"newly_right": len(b - a), "newly_wrong": len(a - b)}


def print_table(res: dict[str, dict]) -> None:
    print(f"\n{'':<28}" + "".join(f"{name:<22}" for name in res))
    for label, key in (("Whole answer right", "whole_answer"), ("Intent right", "intent_accuracy"),
                       ("Details said, right", "details_said"), ("Invented (lower better)", "invented_overall"),
                       ("Unsupported right", "unsupported_accuracy"), ("JSON parsed", "json_parse")):
        print(f"{label:<28}" + "".join(f"{show(r[key]).strip():<22}" for r in res.values()))
    print(f"{'Seconds, median / slowest':<28}" + "".join(
        f"{'{median:.1f} / {slowest:.1f}'.format(**r['seconds']):<22}" for r in res.values()))


# ---------------------------------------------------------------- the three parts

def run_text(part: str, rows: list[dict], answers_dir: Path) -> dict:
    """massive and typed: every model answers every sentence."""
    gold, questions = {r["id"]: r["output"] for r in rows}, [(r["id"], r["text"]) for r in rows]
    answers = {v: ask_all(v, questions, gold, answers_dir / f"{part}_{v}.jsonl") for v in VERSIONS[part]}
    res = {v: totals(gold, answers[v]) for v in answers}
    print_table(res)
    return {"rows": len(rows), "scores": res, "v2_against_v1": changes(gold, answers["v1"], answers["v2"])}


def run_clips(clips: list[dict], answers_dir: Path) -> dict:
    """Each model answers twice per clip: from Shruti's text and from the words a person wrote down."""
    heard = hear_all(clips, answers_dir / "clips_shruti.jsonl")
    gold = {c["clip_file"]: json.loads(c["expected_json"]) for c in clips}
    questions = [(f"{c['clip_file']}/{kind}", text) for c in clips
                 for kind, text in (("true", c["true_text"]), ("voice", heard[c["clip_file"]]["text"]))]
    res, voice = {}, {}
    for v in VERSIONS["clips"]:
        answers = ask_all(v, questions, gold, answers_dir / f"clips_{v}.jsonl")
        for kind, title in (("voice", "speech text"), ("true", "true words")):
            part = {i: answers[f"{i}/{kind}"] for i in gold}
            res[f"{v}, {title}"] = totals(gold, part)
            if kind == "voice":
                voice[v] = part
    pairs = [(tv.words(c["true_text"]), tv.words(heard[c["clip_file"]]["text"])) for c in clips]
    same_script = [(tv.one_script(c["true_text"]).split(), tv.one_script(heard[c["clip_file"]]["text"]).split()) for c in clips]
    n = sum(len(t) for t, _ in pairs)
    wer = {"words": n, "errors": sum(tv.word_errors(*p) for p in pairs),
           "errors_without_script_differences": sum(tv.word_errors(*p) for p in same_script)}
    print_table(res)
    print(f"Shruti word errors: {wer['errors']}/{n} = {wer['errors'] / n:.1%}, "
          f"or {wer['errors_without_script_differences']}/{n} without script differences")
    return {"clips": len(clips), "scores": res, "word_errors": wer, "v2_against_v1": changes(gold, voice["v1"], voice["v2"])}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="The final test, in three separate parts.")
    parser.add_argument("part", choices=VERSIONS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="other data: dev rows, or friends 1 and 2")
    mode.add_argument("--final", action="store_true", help="the real final data: run once, at the very end")
    mode.add_argument("--check", action="store_true", help="typed only: check the labels, load no model")
    args = parser.parse_args()
    if args.check:
        if args.part != "typed":
            parser.error("--check is only for typed")
        check_typed()
        return

    sys.path.insert(0, str(rb.PROJECT_ROOT / "src"))
    from model import free_memory_gb
    if (free := free_memory_gb()) < MIN_FREE_GB:
        sys.exit(f"Only {free:.1f} GB of memory is free. Close the app and other programs first.")

    # Dry runs and friends' words stay in the private folder
    answers_dir = PRIVATE_DIR / "dry_run" if args.dry_run else PUBLIC_DIR if args.part == "massive" else PRIVATE_DIR / "final"
    totals_dir = PRIVATE_DIR / "dry_run" if args.dry_run else PUBLIC_DIR
    for folder in (answers_dir, totals_dir):
        folder.mkdir(parents=True, exist_ok=True)
    print(f"{'DRY RUN' if args.dry_run else 'FINAL TEST'}, {args.part}. Free memory: {free:.1f} GB")
    start = time.perf_counter()
    if args.part == "clips":
        res = run_clips(tv.load_clips(tv.TUNING_FRIENDS if args.dry_run else tv.FINAL_FRIENDS), answers_dir)
    else:
        if args.dry_run:
            rows = rb.pick_sample(rb.load_rows(rb.GOLD_PATH if args.part == "massive" else DEV_LETTERS), DRY_ROWS)
        else:
            rows = rb.load_rows(TEST_PATH) if args.part == "massive" else check_typed()
        res = run_text(args.part, rows, answers_dir)
    path = totals_dir / f"{args.part}.json"
    path.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nThis run took {time.perf_counter() - start:.0f} s. Totals saved in {path.relative_to(rb.PROJECT_ROOT).as_posix()}")


if __name__ == "__main__":
    main()
