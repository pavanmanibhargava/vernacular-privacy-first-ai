"""Build the version 2 training data: the version 1 rows plus copies in three new styles.

Style a: English words in English letters            (అలారం -> alarm)
Style b: the whole sentence in English letters       (repu udayam alarm pettu); half also use swaps
Style c: common Telugu words swapped for English     (half in English letters, half in Telugu letters)

Every change is word by word from data/mappings/*.csv, and the same change is made to the text
and to its labels, so a label stays an exact copy of its text. See docs/v2_data_plan.md.

Reads : data/processed/train.jsonl, dev.jsonl; data/raw/massive/te-IN.jsonl (only to keep any
        dev or test sentence out of the new rows)
Writes: data/processed/train_v2.jsonl       2,987 original rows + 3,000 copies
        data/processed/dev100_{a,b,c}.jsonl the 100 scored dev rows in each style (scoring only)
        data/processed/dev_loss_v2.jsonl    200 other dev rows, 50 per style (dev loss only)

Run from the project root, then check the result:
    python scripts/build_v2_dataset.py
    python scripts/check_v2_dataset.py
"""

import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from run_baseline import DEV_PATH, SAMPLE_SIZE, TRAIN_PATH, load_rows, pick_sample

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAPPINGS = PROJECT_ROOT / "data" / "mappings"
RAW_PATH = PROJECT_ROOT / "data" / "raw" / "massive" / "te-IN.jsonl"
OUT_DIR = PROJECT_ROOT / "data" / "processed"

SEED = 0
SECOND_SPELLING = 0.3  # how often a word's second spelling is used
# The five ways to convert a row, and how many train copies of each
COPIES = {"a": 700, "b": 750, "b_swap": 750, "c_en": 400, "c_te": 400}
DEV_LOSS_PER_STYLE = 50


def key(word: str) -> str:
    """The word without invisible joiner characters, so both ways of typing it match.
    A rare two-part way of typing the vowel "ai" is also made the normal one."""
    return word.replace("\u200c", "").replace("\u200d", "").replace("\u0c46\u0c56", "\u0c48")


def read_mapping(name: str) -> list[list[str]]:
    with (MAPPINGS / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))[1:]


ENGLISH = {te: en for te, en in read_mapping("english_words.csv")}
SWAPS = {te: (en, te_letters) for te, en, te_letters in read_mapping("swaps.csv")}
SPELLINGS = {te: [s for s in (first, second) if s] for te, first, second in read_mapping("spellings.csv")}

# Telugu endings that may follow an English word: "alarm" + "లో" -> "alarmlo"
ENDINGS = {
    "": "", "లో": "lo", "లోని": "loni", "లోకి": "loki", "కు": "ku", "కి": "ki", "ని": "ni", "ను": "nu", "తో": "tho",
    "ల": "la", "లు": "lu", "లను": "lanu", "లకు": "laku", "లకి": "laki", "లతో": "latho", "గా": "ga", "స్": "s",
    "న": "na", "నుండి": "nundi", "లన్నీ": "lanni", "లన్నింటినీ": "lannintini",
}
# Telugu words that only look like an English word + ending ("సార్లు" = times, not "sir")
NOT_ENGLISH = {"మేలు", "మేల", "మేకు", "మేని", "మేను", "సార్లు"}
PHRASES = {"అప్ డేట్": "అప్డేట్"}  # one English word that MASSIVE wrote as two

DIGITS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
    "nine": "9", "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13", "fifteen": "15", "sixteen": "16",
    "seventeen": "17", "eighteen": "18", "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50",
}
NUMBER_WORDS = {te for te, (en, _) in SWAPS.items() if en in DIGITS}
BIG_NUMBERS = ("వంద", "వేల", "వెయ్యి")  # hundred, thousands, thousand

# Letter rules for every word without a hand-checked spelling
CONSONANTS = dict(zip("కఖగఘఙచఛజఝఞటఠడఢణతథదధనపఫబభమయరఱలళవశషసహ",
                      "k kh g gh n ch chh j jh n t th d dh n t th d dh n p f b bh m y r r l l v sh sh s h".split()))
VOWELS = dict(zip("అఆఇఈఉఊఋఎఏఐఒఓఔ", "a a i i u u ru e e ai o o au".split()))
VOWEL_SIGNS = dict(zip("ాిీుూృెేైొోౌ", "a i i u u ru e e ai o o au".split()))
NO_VOWEL = "్"
ABBREVIATIONS = {  # clock times: a.m. and p.m.
    "ఏ.ఎం.": "a.m.", "పి.ఎం.": "p.m.", "ఏ.ఎం": "a.m", "పి.ఎం": "p.m", "ఏ.": "a.", "పి.": "p.", "ఎం.": "m.",
    "మ్.": "m.", "ఎం": "m", "పి": "p",
}


def english_word(word: str) -> tuple[str, str] | None:
    """(English spelling, Telugu ending) if the word is a listed English word, else None."""
    k = key(word)
    if k in NOT_ENGLISH:
        return None
    for cut in range(len(k), 1, -1):  # longest match first
        if k[:cut] in ENGLISH and k[cut:] in ENDINGS:
            return ENGLISH[k[:cut]], k[cut:]
    return None


def spell_by_rules(word: str) -> str:
    """Telugu letters -> English letters, one letter at a time."""
    k, out = key(word), ""
    for i, ch in enumerate(k):
        following = k[i + 1] if i + 1 < len(k) else ""
        if ch in CONSONANTS:
            out += CONSONANTS[ch]
            if following not in VOWEL_SIGNS and following != NO_VOWEL:
                out += "a"  # a bare Telugu consonant carries an "a"
        elif ch in VOWEL_SIGNS:
            out += VOWEL_SIGNS[ch]
        elif ch in VOWELS:
            out += VOWELS[ch]
        elif ch == "ం":
            out += "m" if not following or following in "పఫబభమ." else "n"
        elif ch == "ః":
            out += "h"
        elif ch != NO_VOWEL:
            out += ch.lower()  # digits, dots, English letters
    return out.replace("chch", "cch").replace("shsh", "ssh").replace("jn", "gn")


def convert(row: dict, style: str, usual_spelling: bool = False) -> tuple[str, dict]:
    """The row's text and labels in one of the five styles. The word map is fixed for the whole
    row, so a word always gets the same spelling in the text and in the labels."""
    words = [key(w) for w in row["text"].split()]
    big_number = any(w.startswith(BIG_NUMBERS) for w in words)
    side_by_side = any(a in NUMBER_WORDS and b in NUMBER_WORDS for a, b in zip(words, words[1:]))
    rng = random.Random(f"{SEED}-{style}-{row['id']}")
    chosen = {}  # Telugu word -> the spelling picked for this row

    def swap(word: str, te_letters: bool) -> str | None:
        k = key(word)
        if k not in SWAPS or (big_number and k in NUMBER_WORDS):
            return None
        english, in_telugu = SWAPS[k]
        if te_letters:
            return in_telugu
        return english if side_by_side else DIGITS.get(english, english)

    def in_english_letters(word: str) -> str:
        k = key(word)
        if k in SPELLINGS:
            if k not in chosen:
                options = SPELLINGS[k]
                second = len(options) > 1 and not usual_spelling and rng.random() < SECOND_SPELLING
                chosen[k] = options[1] if second else options[0]
            return chosen[k]
        if k in ABBREVIATIONS:
            return ABBREVIATIONS[k]
        if hit := english_word(word):
            return hit[0] + ENDINGS[hit[1]]
        return spell_by_rules(word)

    def change(word: str) -> str:
        if style in ("b", "b_swap"):
            new = (swap(word, False) if style == "b_swap" else None) or word
            return " ".join(in_english_letters(w) for w in new.split())  # "add చేయి" -> "add cheyi"
        if style in ("c_en", "c_te") and (new := swap(word, style == "c_te")):
            return new
        if style in ("a", "c_en") and (hit := english_word(word)) and not hit[1]:
            return hit[0]  # only words without an ending: "alarm", but "అలారంలు" stays
        return word

    def change_all(text: str) -> str:
        for two, one in PHRASES.items():
            text = text.replace(two, one)
        return " ".join(change(w) for w in text.split())

    labels = {f: v if f == "intent" or v is None else change_all(v) for f, v in row["output"].items()}
    return change_all(row["text"]), labels


def labels_are_copies(text: str, output: dict) -> bool:
    """Is every value a run of whole words in the text?"""
    words = text.split()
    for field, value in output.items():
        if field == "intent" or value is None:
            continue
        v = value.split()
        if not any(words[i:i + len(v)] == v for i in range(len(words))):
            return False
    return True


def really_changes(row: dict, style: str) -> bool:
    """Style a needs an English word to change; the swap styles need a word to swap."""
    if style == "a":
        return convert(row, "a")[0] != row["text"]
    if style == "b":
        return True
    return any(key(w) in SWAPS for w in row["text"].split())


def same(text: str) -> str:
    """Form used to compare sentences: no joiners, small letters, single spaces."""
    return " ".join(key(text).lower().split())


def make_row(row: dict, style: str) -> dict:
    text, output = convert(row, style)
    return {**row, "id": f"{row['id']}-{style}", "source": "massive-converted", "style": style,
            "from_id": row["id"], "text": text, "output": output}


def pick_copies(rows: list[dict], style: str, n: int, taken_ids: set, allowed) -> list[dict]:
    """Pick n rows for one style, with the same share of each intent as in rows, and convert them.
    allowed(row, new_row) says whether the copy may be used. If an intent has too few usable rows,
    the missing ones come from the other intents of its group (alarm, calendar or lists)."""
    quota = Counter(r["output"]["intent"] for r in pick_sample(rows, n))
    by_intent = defaultdict(list)
    for r in rows:
        by_intent[r["output"]["intent"]].append(r)
    for intent in by_intent:
        random.Random(f"{SEED}-{style}-{intent}").shuffle(by_intent[intent])
    picked = []

    def take(intent: str, wanted: int) -> int:
        """Take up to wanted rows of one intent. Returns how many are still missing."""
        for r in by_intent[intent]:
            if wanted == 0:
                break
            if r["id"] in taken_ids or not really_changes(r, style):
                continue
            new = make_row(r, style)
            if allowed(r, new):
                picked.append(new)
                taken_ids.add(r["id"])
                wanted -= 1
        return wanted

    missing = {i: take(i, quota[i]) for i in sorted(quota)}
    for intent, n_missing in missing.items():
        if not n_missing:
            continue
        print(f"style {style}: {n_missing} {intent} rows missing, taken from the same group")
        for other in sorted(by_intent):
            if other != intent and other.split("_")[0] == intent.split("_")[0]:
                n_missing = take(other, n_missing)
        if n_missing:
            sys.exit(f"style {style}, {intent}: {n_missing} rows still missing")
    return picked


def write(name: str, rows: list[dict]) -> None:
    with (OUT_DIR / name).open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"wrote data/processed/{name}: {len(rows)} rows")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    train, dev = load_rows(TRAIN_PATH), load_rows(DEV_PATH)

    # Every dev and test sentence, as it is and in each style. A train row whose usual-spelling
    # copy is in here is skipped, whatever spelling it would really get.
    held_out = [{"id": "x", "text": r["utt"], "output": {}} for r in load_rows(RAW_PATH) if r["partition"] != "train"]
    banned = {same(r["text"]) for r in held_out}
    banned |= {same(convert(r, s, usual_spelling=True)[0]) for r in held_out for s in COPIES}

    used = {same(r["text"]) for r in train}  # no copy may repeat an original or another copy
    skipped = Counter()

    def allowed(row: dict, new: dict) -> bool:
        reason = None
        if not labels_are_copies(row["text"], row["output"]) or not labels_are_copies(new["text"], new["output"]):
            reason = "label is not whole words copied from the text"
        elif {same(new["text"]), same(convert(row, new["style"], usual_spelling=True)[0])} & banned:
            reason = "matches a dev or test sentence"
        elif same(new["text"]) in used:
            reason = "repeats another train row"
        if reason:
            skipped[reason] += 1
            return False
        used.add(same(new["text"]))
        return True

    copies = []
    taken = {"a": set(), "b": set(), "c": set()}  # a sentence is used once per style at most
    for style, n in COPIES.items():
        copies += pick_copies(train, style, n, taken[style[0]], allowed)
    write("train_v2.jsonl", train + copies)

    # Dev copies for scoring: the same 100 rows as Days 3 and 4. b and c alternate their two halves.
    scored = pick_sample(dev, SAMPLE_SIZE)
    write("dev100_a.jsonl", [make_row(r, "a") for r in scored])
    write("dev100_b.jsonl", [make_row(r, ("b", "b_swap")[i % 2]) for i, r in enumerate(scored)])
    write("dev100_c.jsonl", [make_row(r, ("c_en", "c_te")[i % 2]) for i, r in enumerate(scored)])

    # Dev loss rows: 50 per style, all different, none of them scored
    scored_ids = {r["id"] for r in scored}
    rest = [r for r in dev if r["id"] not in scored_ids]
    half = DEV_LOSS_PER_STYLE // 2
    loss_rows, taken_ids = [], set()
    for style, n in (("a", 2 * half), ("b", half), ("b_swap", half), ("c_en", half), ("c_te", half)):
        loss_rows += pick_copies(rest, style, n, taken_ids, lambda row, new: True)
    originals = pick_sample([r for r in rest if r["id"] not in taken_ids], DEV_LOSS_PER_STYLE)
    write("dev_loss_v2.jsonl", originals + loss_rows)

    print("\nTrain copies per style:", dict(Counter(r["style"] for r in copies)))
    print("Candidates skipped while picking:", dict(skipped))


if __name__ == "__main__":
    main()
