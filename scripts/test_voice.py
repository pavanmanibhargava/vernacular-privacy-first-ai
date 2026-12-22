"""Test the voice path on friends' clips: speech -> text (Shruti) -> JSON (our trained model).

For each clip the model answers twice:
    true  : from true_text, the words a person wrote down (as if speech recognition were perfect)
    voice : from Shruti's text (what the app will really get)
The gap between the two shows how much the speech errors cost.

By default only friends 1 and 2 are used: we may look at their mistakes and improve things.
Friends 3 to 6 are the final test. They need --final, which should be run once, at the end.

Everything is written to data/friend_clips/ (ignored by git), because friends' words are private.
If the laptop crashes, run the same command again: finished steps are skipped.

Run from the project root:
    python scripts/test_voice.py            # friends 1 and 2
    python scripts/test_voice.py --version v2   # the same with version 2
    python scripts/test_voice.py --final    # friends 3 to 6: final test only
"""

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time

import run_baseline as rb
from compare_versions import find_v2
from build_dataset import GROUP_FIELDS
from score import clean, parse_prediction, score, show
from transcribe_clip import LANGUAGE, MODEL_DIR, PAD_SECONDS, to_16k_mono_wav

CLIPS_DIR = rb.PROJECT_ROOT / "data" / "friend_clips"
LABELS_PATH = CLIPS_DIR / "labels_locked.csv"
V1_MODEL = r"D:\models\v1\gemma-4-E2B-v1-Q4_K_M.gguf"
TUNING_FRIENDS = {1, 2}
FINAL_FRIENDS = {3, 4, 5, 6}

# The same word in two scripts. Only used to MARK a mistake as "script only": the scores
# never use it. Written before looking at any Shruti output.
ENGLISH_TO_TELUGU = {
    "alarm": "అలారం", "alarms": "అలారమ్స్", "calendar": "క్యాలెండర్", "list": "లిస్ట్",
    "to": "టు", "do": "డూ", "todo": "టు డూ", "shopping": "షాపింగ్", "add": "యాడ్",
    "doctor": "డాక్టర్", "appointment": "అపాయింట్మెంట్", "meeting": "మీటింగ్", "team": "టీమ్",
    "event": "ఈవెంట్", "events": "ఈవెంట్స్", "delete": "డిలీట్", "remove": "రిమూవ్",
    "cancel": "క్యాన్సిల్", "set": "సెట్", "phone": "ఫోన్", "play": "ప్లే", "friend": "ఫ్రెండ్",
    "restaurant": "రెస్టారెంట్", "milk": "మిల్క్", "rice": "రైస్", "vegetables": "వెజిటేబుల్స్",
}


def load_clips(friends: set[int]) -> list[dict]:
    with LABELS_PATH.open(encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if int(r["friend"]) in friends]


def words(text: str) -> list[str]:
    """Split into words for comparing: no punctuation, no invisible joiners, lower case."""
    text = text.replace("\u200c", "").replace("\u200d", "").lower()
    return re.sub(r"[^\w\u0c00-\u0c7f]+", " ", text).split()


def one_script(text: str) -> str:
    """Rewrite known English words in Telugu letters ("alarm" -> "అలారం")."""
    joined = " ".join(words(text))
    return re.sub(r"[a-z]+", lambda m: ENGLISH_TO_TELUGU.get(m[0], m[0]), joined)


def word_errors(truth: list[str], heard: list[str]) -> int:
    """Fewest words to change, add or remove to turn heard into truth (edit distance)."""
    row = list(range(len(heard) + 1))
    for i, t in enumerate(truth, 1):
        previous, row[0] = row[0], i
        for j, h in enumerate(heard, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (t != h))
    return row[-1]


def difference(gold, pred) -> str:
    """Compare one value: "right", "script" (same words, other letters), "spacing" or "wrong"."""
    gold, pred = clean(gold), clean(pred)
    if gold == pred:
        return "right"
    if not isinstance(gold, str) or not isinstance(pred, str):
        return "wrong"
    if one_script(gold) == one_script(pred):
        return "script"
    if one_script(gold).replace(" ", "") == one_script(pred).replace(" ", ""):
        return "spacing"
    return "wrong"


def run_steps(clips: list[dict], out_path, model: str) -> dict[str, dict]:
    """Transcribe every clip, then ask the model twice per clip. Save after every step."""
    messages = rb.build_messages()["zeroshot"]
    texts = [[c["clip_file"], c["true_text"]] for c in clips]
    run_id = hashlib.sha256(json.dumps(
        [messages, model, rb.MAX_TOKENS, MODEL_DIR, LANGUAGE, PAD_SECONDS, texts]).encode()).hexdigest()[:12]
    rb.load_done(out_path, run_id)  # repairs a line cut off by a crash; stops if the setup changed
    done = {r["id"]: r for r in rb.load_rows(out_path)} if out_path.exists() else {}

    def save(step_id: str, text: str, seconds: float) -> None:
        row = {"id": step_id, "text": text, "seconds": round(seconds, 2), "prompt_id": run_id}
        with out_path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        done[step_id] = row
        print(f"  {step_id} done", flush=True)

    todo = [c for c in clips if f"{c['clip_file']}/shruti" not in done]
    if todo:
        from shruti_onnx import Shruti
        print("Loading Shruti...", flush=True)
        asr = Shruti.load("te", model=MODEL_DIR)
        wav_dir = CLIPS_DIR / "wav"
        wav_dir.mkdir(exist_ok=True)
        for c in todo:
            src = CLIPS_DIR / "audio" / c["clip_file"]
            wav, _ = to_16k_mono_wav(src, wav_dir / f"{src.stem}.wav")
            start = time.perf_counter()
            text = asr.transcribe(str(wav), language=LANGUAGE)["text"]
            save(f"{c['clip_file']}/shruti", text, time.perf_counter() - start)
        del asr  # free its memory before the big model loads

    questions = [(f"{c['clip_file']}/{kind}", text) for c in clips
                 for kind, text in (("true", c["true_text"]), ("voice", done[f"{c['clip_file']}/shruti"]["text"]))]
    questions = [(step_id, text) for step_id, text in questions if step_id not in done]
    if questions:
        print("Loading the trained model...", flush=True)
        server = rb.start_server(model)
        try:
            rb.ask(messages, "hello")  # untimed: the server reads the fixed prompt once
            for step_id, text in questions:
                start = time.perf_counter()
                answer, _ = rb.ask(messages, text)
                save(step_id, answer, time.perf_counter() - start)
        finally:
            server.terminate()
            server.wait()
    return done


def report(clips: list[dict], done: dict[str, dict], version: str) -> dict:
    """Print every clip and the totals. Returns the totals."""
    errors = script_free_errors = total_words = 0
    gold = {c["clip_file"]: json.loads(c["expected_json"]) for c in clips}
    marks = {"right": "ok", "script": "SCRIPT ONLY", "spacing": "SPACING ONLY", "wrong": "WRONG"}
    counts = {kind: dict.fromkeys(marks, 0) for kind in ("true", "voice")}

    for c in clips:
        name = c["clip_file"]
        heard = done[f"{name}/shruti"]["text"]
        n = len(words(c["true_text"]))
        e = word_errors(words(c["true_text"]), words(heard))
        e2 = word_errors(one_script(c["true_text"]).split(), one_script(heard).split())
        errors, script_free_errors, total_words = errors + e, script_free_errors + e2, total_words + n
        print(f"\n=== {name}\n  true_text: {c['true_text']}\n  Shruti   : {heard}"
              f"\n  word errors: {e}/{n}, or {e2} without script differences")
        for kind in ("true", "voice"):
            raw = done[f"{name}/{kind}"]["text"]
            print(f"  {version} from {kind}: {raw}")
            pred = parse_prediction(raw)
            if pred is None:
                print("    not valid JSON")
                continue
            for field, value in gold[name].items():
                result = difference(value, pred.get(field))
                counts[kind][result] += 1
                extra = "" if result == "right" else f"   label {value!r}, {version} {pred.get(field)!r}"
                print(f"    {field:<12}{marks[result]}{extra}")

    totals = {"clips": len(clips),
              "word_errors": errors, "words": total_words,
              "word_errors_without_script_differences": script_free_errors,
              "values": counts}
    print(f"\nShruti word error rate: {errors}/{total_words} = {errors / total_words:.1%}"
          f"\n  without script differences: {script_free_errors}/{total_words}"
          f" = {script_free_errors / total_words:.1%}")

    results = {kind: score(gold, {n: done[f"{n}/{kind}"]["text"] for n in gold}) for kind in ("true", "voice")}
    totals["score"] = results
    all_fields = list(dict.fromkeys(f for fields in GROUP_FIELDS.values() for f in fields))
    print(f"\n{'score.py':<26}{'from true_text':<20}{'from Shruti text':<20}")
    lines = [("JSON parsed", "json_parse"), ("Intent right", "intent_accuracy"),
             ("Unsupported right", "unsupported_accuracy"), ("Invented (lower better)", "invented_overall")]
    for label, key in lines:
        print(f"{label:<26}" + "".join(f"{show(results[k][key]).strip():<20}" for k in results))
    for field in all_fields:
        print(f"{field + ' when said':<26}" + "".join(
            f"{show(results[k]['field_match_when_said'][field]).strip():<20}" for k in results))
    for kind, c in counts.items():
        print(f"Values from {kind}: {c}")
    for step in ("shruti", "true", "voice"):
        times = [done[f"{n}/{step}"]["seconds"] for n in gold]
        print(f"Seconds per clip, {step}: mean {sum(times) / len(times):.1f}, max {max(times):.1f}")
    return totals


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--final", action="store_true",
                        help="use friends 3 to 6. Final test: run once, after all changes are done")
    parser.add_argument("--version", choices=("v1", "v2"), default="v1", help="which trained model answers")
    args = parser.parse_args()

    name = "final" if args.final else "tuning"
    model = V1_MODEL if args.version == "v1" else find_v2()
    clips = load_clips(FINAL_FRIENDS if args.final else TUNING_FRIENDS)
    print(f"{name}: {len(clips)} clips from friends {sorted({int(c['friend']) for c in clips})}")
    if args.version != "v1":  # version 1's files keep their old names
        name = f"{name}_{args.version}"
    done = run_steps(clips, CLIPS_DIR / f"voice_{name}_answers.jsonl", model)
    totals = report(clips, done, args.version)
    (CLIPS_DIR / f"voice_{name}_scores.json").write_text(
        json.dumps(totals, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
