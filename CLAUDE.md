# Offline Telugu Voice and Text Assistant: Project Brief

Repo: `vernacular-privacy-first-ai`
README title: Vernacular, Low-Bandwidth & Privacy-First Workflows
Dates: 16 to 25 December 2026 (10 days), built by one person

## What it does

The user speaks or types an alarm, calendar or list command in Telugu or mixed
Telugu-English. The app turns it into a structured record and saves it on the laptop.
After setup, it works without internet.

```text
Voice -> ready-made speech model -> text --+
                                           +-> my trained model -> JSON -> checks -> user edits -> saved
Typed text --------------------------------+
```

Example: "repu morning 7 ki alarm pettu"

```json
{"intent": "alarm_set", "date_text": "repu", "time_text": "morning 7"}
```

Normal code, not the model, turns "repu" into a real date.
The exact JSON fields will be fixed on Day 2, after looking at the real data labels.

## Decisions already made

- **In scope:** typed text, voice, and alarm, calendar and list commands.
- **Out of scope:** handwriting, health records, shop credit book.
- **Unsupported commands:** the model must answer "unsupported" instead of guessing.
- **Missing details:** leave them empty and ask the user. Never invent a value.
- **Only the text model is trained.** The speech model is ready-made.

## Tools

| Part | Choice | Backup |
|---|---|---|
| Text model | Gemma 4 E2B | Qwen3.5 2B or 4B |
| Training | QLoRA with Unsloth, on Kaggle | Google Colab |
| Running on laptop | llama.cpp, 4-bit GGUF (test CPU and Vulkan) | |
| Speech | Shruti Telugu (not tested on Windows by its authors) | WSL, then a Whisper-small Telugu model |
| App | Streamlit | Gradio |

Laptop: Windows, i5-1155G7, 12 GB RAM, Intel Iris Xe, no NVIDIA GPU, about 36 GB free.

## Data

- **MASSIVE, Telugu (te-IN):** 11,514 train, 2,033 dev, 2,974 test before filtering.
  Licence: CC BY 4.0, so credit it in the README.
  Its Hugging Face loading script may fail on new `datasets` versions. If so, download the raw files.
- **Friends (5 to 7 people):** 15 voice clips and 15 typed messages each.
  Give them a situation and let them use their own words. Get their permission.
  With 7 people: 2 for finding mistakes, 5 for the final test. With 5 people: 2 and 3.
- Never train on, or tune with, any final test data.

## 10-day plan

| Day | Task | Finished when |
|---|---|---|
| 1 (16 Dec) | Download MASSIVE. Run untrained Gemma and the speech model on the laptop. Train on 20 examples on Kaggle. | All three work |
| 2 (17 Dec) | Keep alarm, calendar and list data. Fix the JSON format. Message friends. | Clean dataset ready |
| 3 (18 Dec) | Write scoring code. Test the untrained model with and without examples in the prompt. | First real scores |
| 4 (19 Dec) | Train version 1 on Telugu-script data. | v1 scores |
| 5 (20 Dec) | Collect and label friends' voice clips and messages. | Samples labelled |
| 6 (21 Dec) | Study v1 mistakes. Add training data in English letters and mixed style. | Error table, improved data |
| 7 (22 Dec) | Train version 2 and compare it with v1. | v2 scores |
| 8 (23 Dec) | Put v2 on the laptop. Measure memory and speed. Connect voice. | Voice-to-record works offline |
| 9 (24 Dec) | Build the app with an edit button. Run the final tests once. | App and final results |
| 10 (25 Dec) | README, charts and demo video with Wi-Fi off. | Repo complete |

If behind: finish typed text first, then voice, then a better-looking app.

## Results to report

Compare the untrained model, version 1 and version 2:

- Correct action (intent)
- Correct details (each field)
- Invented values in fields that should be empty
- Scores separately for Telugu script, typed messages from friends, and voice from friends

Also report speech word error rate, peak RAM, seconds per command, and a Wi-Fi-off demo.

## Rules for Claude

1. Work one step at a time and wait for my confirmation before the next step.
2. Explain each file and design choice clearly. I must be able to explain it in an interview.

## Progress log

Update this at the end of each day.

- Day 1 (16 Dec): all three "finished when" checks pass.
  - **MASSIVE te-IN** downloaded from Amazon's raw archive (`scripts/download_massive.py`):
    11,514 train / 2,033 dev / 2,974 test = 16,521. Alarm 550, calendar 2,370, lists 793
    = 3,713 rows (22.5%), 9 intents. Alarm is small (390 train). Some labels are wrong
    (questions labelled `calendar_set`). Slot names vary (`drink_type` for a list item)
    and keep grammar endings (కాఫీని). Everything is Telugu script: no English-letter data.
    Some sentences appear in more than one split: exclude those from training.
  - **Gemma 4 E2B, untrained** (`unsloth/gemma-4-E2B-it-GGUF`, Q4_K_M, 3.11 GB) on llama.cpp
    b13364 CPU build: prompt 133.5 tok/s, generation 10.9 tok/s. It found రేపు and ఉదయం 7.
    3 problems: (1) intent `set_alarm`, not MASSIVE's `alarm_set`: list the allowed intents
    in the prompt; (2) wrapped the JSON in a ```json block despite "JSON only": scorer must
    strip it or count it as a format error; (3) kept the ending in `time_text` ("ఉదయం 7 కి"):
    Day 2 format must decide on endings. (Also: `llama-cli --version` crashes in this build.)
  - **Shruti Telugu** (`udgamlabs/Shruti-ONNX`, `te/onnx`, 32 MB, Apache-2.0) runs on Windows
    via onnxruntime (`scripts/transcribe_clip.py`). 7.04 s test clip: 0.4-0.9 s to transcribe,
    3.5-5.8 s to load once. Auto language detection picked English and wrote English letters,
    so the language is always forced to Telugu. Result: "రేబు ఉదయం ఏడింటికి alarm పెట్టు":
    one error, రేబు for రేపు (b for p). The text model must tolerate such speech errors.
  - **Kaggle QLoRA smoke test** (`notebooks/day1_smoke_train.ipynb`): Gemma 4 E2B in 4-bit,
    LoRA r=16, alpha=16, 25.3M of 5.15B weights trained (0.49%). 20 train examples, 30 steps:
    loss 3.5 to 0.08 in 77 s. Unsloth switched to float32 on the T4 (Gemma 4 cannot use
    float16, and T4 has no bfloat16): slower and more memory on the full run. The 3 training
    sentences asked back matched their labels exactly: it memorised the training data, which
    only proves the pipeline works.
- Day 2 (17 Dec): clean dataset ready. Friends not messaged yet.
  - **Format** (`docs/schema.md`): `intent` + `_text` fields copied from the sentence.
    Alarm: date/time/repeat. Calendar: those + event/people/place. Lists: list/item.
    Every field of the intent's group is always present, `null` when not said.
    Unsupported is `{"intent": "unsupported"}` only. Endings (కి, ని) are kept as labelled:
    normal code strips them later. MASSIVE slots are merged into fields
    (time + timeofday -> `time_text`); slots outside the intent's group and 20 rare slot
    types are dropped. This also fixes Day 1 problem (3).
  - **Dataset** (`scripts/build_dataset.py` -> `data/processed/`): train 2,987, dev 526,
    test 740. 30 train rows dropped because the same sentence is in dev or test.
    Unsupported: 400 / 70 / 100 rows sampled evenly from the 15 other scenarios (seed 0);
    dev and test unsupported rows are for scoring only. 92 values (~3%) are not exact
    copies of the sentence because pieces were joined.
  - **item_text** (MASSIVE does not label list items): untrained Gemma suggested the item
    for all 489 lists_createoradd / lists_remove rows (`scripts/suggest_items.py`). Prompt
    alone: 6/20 right, it never said "none". A code filter (list words, vague words,
    overlap with list_text) raised it to 17/20. Then a Gemini pass and my own review of
    every row in `data/labels/item_suggestions.csv`: 166 items, 323 none, 99 suggestions
    changed. The build reads `final_item` into `item_text` and stops if a label is missing.
    Train labels 114 items / 222 none; dev and test labels are for scoring only.
  - **Still open:** send `docs/friend_situations.md` to friends and get their permission;
    known MASSIVE label errors (questions labelled `calendar_set`) are left as they are
    for now; all data is still Telugu script (English-letter and mixed data comes on Day 6).
    Next: Day 3 scoring code and untrained-model baseline.
- Day 3 (18 Dec): first real scores. Scorer and untrained-model baseline done.
  - **Scorer** (`scripts/score.py`, 5 tests in `tests/test_score.py`): a parse failure counts
    as a wrong intent. Fields are compared only on rows with the right intent. "When said"
    = only rows where gold has a value: use it to judge fields, because an always-null model
    would score high on the plain match. Invented values are counted on every row that parses.
  - **Baseline** (`scripts/run_baseline.py`): untrained Gemma 4 E2B Q4_K_M, CPU, temperature 0,
    100 dev rows (seed 0, same intent mix as dev, 13 unsupported). Test split never read.
    Zero-shot = prompt with format and allowed intents. 3-shot = same prompt + 3 train examples
    (alarm massive-4717, calendar massive-6844, unsupported massive-874).
    Files: `results/gold_dev100.jsonl`, `results/preds_*.jsonl`, `results/baseline_*.json`.

    | Overall | Zero-shot | 3-shot |
    |---|---|---|
    | JSON parse rate | 100% (100/100) | 100% (100/100) |
    | Intent accuracy | 84.0% (84/100) | 75.0% (75/100) |
    | Unsupported accuracy | 84.6% (11/13) | 92.3% (12/13) |
    | Invented values (lower is better) | 6.6% (19/287) | 3.1% (9/287) |
    | Extra values | 2 | 1 |
    | Seconds per row: mean / median / max | 4.7 / 5.1 / 14.9 | 3.6 / 3.0 / 11.1 |

    | Field match when said | Zero-shot | 3-shot |
    |---|---|---|
    | date_text | 64.3% (18/28) | 62.5% (15/24) |
    | time_text | 38.9% (7/18) | 29.4% (5/17) |
    | repeat_text | 50.0% (1/2) | 100% (1/1) |
    | event_text | 26.9% (7/26) | 42.1% (8/19) |
    | people_text | 20.0% (2/10) | 14.3% (1/7) |
    | place_text | 50.0% (2/4) | 33.3% (1/3) |
    | list_text | 28.6% (2/7) | 28.6% (2/7) |
    | item_text | 66.7% (2/3) | 33.3% (1/3) |

    Small counts, and the two field columns cover different rows (each version got different
    intents right), so treat them as rough. Times leave out loading the model and reading
    the fixed prompt.
  - **Mistake patterns:**
    1. Day 1 format problems are gone: no code fences, every intent name is an allowed one.
    2. 3-shot says "unsupported" too often: on 11 real commands, against 5 for zero-shot.
       Perhaps because 1 of its 3 examples is unsupported. Part of the 9-point intent gap
       could be chance (100 rows).
    3. Zero-shot sometimes translates instead of copying ("today", "10 AM", "daily"). Values
       that are not exact copies: 32 of 112 zero-shot, 11 of 92 3-shot.
    4. Many field misses are close: about half overlap the right answer (పెళ్లి for పెళ్లిని).
       Exact match counts them as fully wrong.
    5. Some labels are the problem: MASSIVE includes గంటలకు in the time only sometimes, and
       misses some real events, so a few "invented" values are reasonable. This will also
       limit the trained model's score.
  - **Still open:** friends' samples (Day 5).
    Next: Day 4, train version 1 and score it on the same 100 dev rows. Compare with zero-shot
    for intent and with 3-shot for invented values.
- Day 4 (19 Dec): version 1 trained and scored. It beats the untrained model.
  - **Training** (`notebooks/day4_train_v1.ipynb`, Kaggle T4, 1 h 8 min): QLoRA on Gemma 4 E2B in
    4-bit, r=16, alpha=16, lr 2e-4, batch 8 (2 x 4), seed 0, float32. 2,987 train rows, 2 epochs =
    748 steps. Max length 512, not 256: the system prompt alone is 380 tokens and the longest
    example is 508. Same prompt as the zero-shot baseline; only the JSON answer is learned.
    Dev loss on 200 dev rows that leave out the 100 scored rows.

    | Step | Epoch | Train loss | Dev loss |
    |---|---|---|---|
    | 100 | 0.27 | 0.1125 | 0.0436 |
    | 200 | 0.54 | 0.0370 | 0.0417 |
    | 300 | 0.80 | 0.0376 | 0.0325 |
    | 400 | 1.07 | 0.0295 | 0.0296 |
    | 500 | 1.34 | 0.0230 | 0.0274 |
    | 600 | 1.61 | 0.0227 | 0.0271 |
    | **700 (best, kept)** | 1.87 | 0.0203 | **0.0269** |
    | 748 | 2.00 | 0.0195 | 0.0270 |

    Dev loss is almost flat after step 500, so 2 epochs looks like enough.
    The Q4_K_M export worked: 3.43 GB, at `D:\models\v1\`, outside the repo (never commit it).
  - **Scores** on the same 100 dev rows and prompt as Day 3
    (`scripts/run_baseline.py --model ... --name v1`; `results/preds_v1.jsonl`, `results/v1.json`,
    `results/day4_loss_table.csv`):

    | | Untrained zero-shot | Untrained 3-shot | v1 |
    |---|---|---|---|
    | Whole answer right (intent and every field) | 37% | 39% | **68%** |
    | JSON parse rate | 100% | 100% | 100% |
    | Intent accuracy | 84% | 75% | **88%** |
    | Unsupported accuracy | 84.6% (11/13) | 92.3% (12/13) | 92.3% (12/13) |
    | Invented values (lower is better) | 6.6% (19/287) | 3.1% (9/287) | **2.1%** (6/287) |
    | Extra values | 2 | 1 | 0 |
    | Seconds per row: mean / median / max | 4.7 / 5.1 / 14.9 | 3.6 / 3.0 / 11.1 | 5.4 / 5.3 / 18.3 |
    | date_text when said | 64.3% (18/28) | 62.5% (15/24) | 96.3% (26/27) |
    | time_text when said | 38.9% (7/18) | 29.4% (5/17) | 73.7% (14/19) |
    | repeat_text when said | 50.0% (1/2) | 100% (1/1) | 66.7% (2/3) |
    | event_text when said | 26.9% (7/26) | 42.1% (8/19) | 68.0% (17/25) |
    | people_text when said | 20.0% (2/10) | 14.3% (1/7) | 77.8% (7/9) |
    | place_text when said | 50.0% (2/4) | 33.3% (1/3) | 33.3% (1/3) |
    | list_text when said | 28.6% (2/7) | 28.6% (2/7) | 71.4% (5/7) |
    | item_text when said | 66.7% (2/3) | 33.3% (1/3) | 100% (3/3) |

    "Whole answer right" was counted separately; `score.py` does not report it yet.
    The intent gain over zero-shot is small (9 rows fixed, 5 newly wrong), so it could partly
    be chance. Against 3-shot it is clear (14 fixed, 1 newly wrong).
    **v1 speed was measured with low RAM** (1.1 GB free just before the run), which probably
    slowed it. Do not report it: time it again with other programs closed.
  - **v1's 5 mistake types** (32 wrong rows, sorted by hand; a row can have more than one):
    1. Right detail, wrong edges, 13 rows: label `ఉదయం ఎనిమిది`, v1 `ఉదయం ఎనిమిది గంటలకు`.
    2. "unsupported" for a labelled command, 6 rows: "రేపు రైళ్లు ఎప్పుడు నడుస్తాయి"
       (when do trains run tomorrow), label `calendar_query`.
    3. Fills a field the label leaves empty, 6 rows: "బుధవారం ఉదయం సమావేశాన్ని తీసివేయి",
       v1 gave the event `సమావేశాన్ని`, label is null.
    4. Mixes up two supported intents, 5 rows: "మంగళవారం సమావేశం మధ్యాహ్నం",
       label `calendar_set`, v1 `calendar_query`.
    5. Leaves out or misplaces a detail, 5 rows: "...రాధా ను కలవాలని నన్ను గుర్తుంచుకో",
       the event `కలవాలని` was left null.

    Several mistakes in types 1 to 3 look like inconsistent MASSIVE labels, so more training
    on the same labels may not fix them.
  - **Still open:** friends' samples (Day 5); time v1 again with enough free RAM.
- Day 5 (friends' clips, voice test run on 22 Dec): voice tested on friends 1 and 2 only.
  - 17 clips from 6 friends, labels locked before the test. Friends 1 and 2 (6 clips, 34 words) are
    for finding mistakes. Friends 3 to 6 (11 clips) are the final test and have not been run.
  - `scripts/test_voice.py` asks v1 twice: from the words a person wrote down and from Shruti's text.

    | 6 clips | No silence added | 0.5 s of silence at both ends |
    |---|---|---|
    | Shruti word errors | 17/34 (50.0%) | **13/34 (38.2%)** |
    | Same, not counting English words in the other script | 11/34 | 8/34 |
    | **Details the person said**, right from Shruti's text | 2/9 | **3/9** |
    | Details the person said, right from the true words | 8/9 | 8/9 |
    | All values right from Shruti's text | 21/28 | 22/28 |
    | All values right from the true words | 27/28 | 27/28 |

    The 28 values are 6 intents + 9 details that were said + 13 fields that must stay empty. The
    intents and empty fields were all right, so 22/28 hides the weak part: report 3/9 with it. 2 of the
    6 wrong details differ only in script or a hidden joining character.
  - v1 got the intent right on all 6 clips, also from Shruti's text. So the errors that cost most are
    speech errors in the details. The silence is kept. Very small test: treat the numbers as rough.
- Day 6 (version 2 data, approved on 22 Dec): `docs/v2_data_plan.md`.
  - `train_v2.jsonl`: 5,987 rows = the 2,987 v1 rows + 3,000 copies: 700 with English words in English
    letters (a), 1,500 all in English letters (b), 800 with common words swapped for English (c).
    Made by word mappings from train rows only, never from friends' clips.
  - For scoring: the same 100 dev rows in styles a, b and c. In (a) only 40 rows changed, in (c) 79.
  - **Known limitation:** ప్రతి with a weekday (60 rows) is labelled in three ways: 45 in
    `repeat_text`, 10 in `date_text`, 5 left out. The data was not changed: the app warns and asks.
- Day 7 (22 Dec): date and time rules, app steps 1 to 4, version 2 training started.
  - **Date and time rules** (`src/date_time_rules.py`, plain code): understand 1,320 of the 1,584 date,
    time and repeat values in the v1 train rows (83%) and ask the user about the rest. Slightly
    optimistic: the rules were written while looking at these values.
  - **App** (Streamlit, v1 model, local SQLite): 1. set alarms and add events, 2. query and remove,
    3. lists, 4. voice. Unclear details become questions, and Save stays off until they are answered.
    If the model drops a date, time or repeat word, the app warns. If it puts a repeat phrase such as
    ప్రతి రోజు in the date, the app asks "Repeat every day?". 105 tests pass.
  - **Voice in the app:** my Day 1 clip still has one error (రేబు for రేపు), fixed by hand in the box.
    "రేపు ఉదయం ఆరు గంటలకు అలారం పెట్టు", spoken into my own microphone, was heard correctly.
    The first use takes about 11 s (Shruti loads), then about 2 s.
  - **Bug fixed (voice text vanished after Go):** the browser kept an unsent edit of the box, such as
    clearing it, and Go sent that instead of the voice text shown. Now each voice result gets a new box,
    and an empty box or any failure shows a message. Checked with my own voice.
  - **Memory with both models loaded:** 3.0 GB in use, 3.3 GB at most (v1 2.58 GB; app with Shruti
    0.44 GB, at most 0.74 GB).
  - **Version 2 training** (`notebooks/day7_train_v2.ipynb`, Kaggle): same settings as v1, 5,987 rows
    x 2 epochs = 1,498 steps. Best checkpoint: step 1200, dev loss 0.0350 (not comparable with v1's
    loss: the dev rows are different). At `D:\models\v2\`, outside the repo.
  - **v1 -> v2** on the same 100 dev rows in four styles (`scripts/compare_versions.py`,
    `results/compare_v1_v2.json`). **Bold** = v2 is worse. Fields: when said, right intent only.

    | | Original | (a) English words in English letters | (b) all English letters | (c) words swapped |
    |---|---|---|---|---|
    | Whole answer right | 68 -> 72 | 70 -> 72 | 35 -> 68 | 65 -> 73 |
    | Intent | 88 -> 91 | 88 -> 91 | 72 -> 89 | 88 -> 92 |
    | Unsupported (of 13) | 12 -> 12 | 12 -> 12 | **13 -> 12** | 11 -> 12 |
    | Invented values (of 287, lower is better) | **6 -> 8** | **5 -> 8** | **12 -> 14** | **5 -> 8** |
    | date_text | 26/27 -> 26/27 | 26/27 -> 26/27 | 14/28 -> 27/30 | 25/28 -> 27/28 |
    | time_text | 14/19 -> 17/19 | 15/19 -> 17/19 | 5/18 -> 17/19 | 13/20 -> 17/20 |
    | repeat_text | 2/3 -> 2/3 | 2/3 -> 2/3 | **2/3 -> 1/3** | **2/3 -> 1/3** |
    | event_text | 17/25 -> 19/26 | 18/25 -> 19/26 | 10/24 -> 17/25 | **20/26 -> 20/27** |
    | people_text | **7/9 -> 6/9** | **7/9 -> 6/9** | 4/9 -> 7/8 | **7/9 -> 6/9** |
    | place_text | 1/3 -> 3/4 | 2/3 -> 3/4 | 1/3 -> 2/3 | 2/3 -> 3/4 |
    | list_text | **5/7 -> 3/7** | **5/7 -> 3/7** | 0/3 -> 5/7 | 5/7 -> 5/7 |
    | item_text | 3/3 -> 3/3 | 3/3 -> 3/3 | 1/2 -> 3/3 | 1/3 -> 3/3 |

    Only the changed rows, whole answer right: (a) 32 -> 35 of 40, (c) 53 -> 58 of 79.
    Only the gain in (b) is clear: 35 rows newly right, 2 newly wrong. The others could partly be chance.
  - **Where v2 is worse:** misspells the list name చేయవలసిన as చేవలసిన; puts a person in `place_text`;
    splits వివాహ వార్షికోత్సవం (wedding anniversary); puts ప్రతి రోజు in `date_text`; fills a list name
    (పని) the label leaves empty; in (b) one unsupported command became a list command.
  - **Same as v1:** "ప్రతి సోమవారం ఉదయం 7 గంటలకు అలారం పెట్టు" still loses ప్రతి (the app asks), and all
    6 clips from friends 1 and 2 got the same answers. **Better:** "repu udayam 7 ki alarm pettu" now
    needs no questions.
  - The app now uses v2 (`settings.toml`). v1 is the backup.
  - **Still open:** final test on friends 3 to 6 (once), time v1 and v2 with enough free RAM,
    Wi-Fi-off test.
- Day 8 (23 Dec): speed and memory of version 2 measured in the real app code.
  - **Script** (`scripts/measure_app.py`): 20 typed dev rows and my own test clip 5 times, with a temporary
    database. The first command is kept apart; medians are of the others. Each run is saved to its own
    file (`results/speed_memory_*.json`).
  - **Final numbers to report**, always with the free memory: **3.5 s typed, 3.2 s voice, 3.2 GB peak RAM,
    measured on the charger with 2.1 to 3.3 GB free**.

    | | Run 1 | Run 2 |
    |---|---|---|
    | Free memory before loading | 3.3 GB | 2.1 GB |
    | **Typed: Go to checked record, median** | 3.5 s | 3.5 s |
    | **Voice: clip to checked record, median** | 3.2 s | 3.2 s |
    | Voice: speech to text only, median | 0.4 s | 0.4 s |
    | **Peak RAM with voice loaded (app + llama-server)** | 3.18 GB | 3.17 GB |
    | Peak RAM, typed only | 2.59 GB | 2.59 GB |

    Both files are marked provisional because less than 4 GB was free. The medians and peak RAM agree, so
    they are the final numbers. The slowest typed command (7.3 s, 5.5 s) and the loading times vary more.
    Not counted: the browser, Streamlit's web server, and the time the user spends checking the voice text.
  - **Laptop problem:** many unrelated programs crash with c0000005, also after a restart. llama-server
    crashed once at startup and worked when run again. The cause is very likely in Windows on this laptop,
    not in this project.
  - **Wi-Fi-off test passed:** Wi-Fi was off from 15:30:46 to 15:35:33. In that time one typed command
    ("repu udayam 7 ki alarm pettu") and one spoken command ("రేపు ఉదయం ఆరు గంటలకు alarm పెట్టు") were
    understood and saved with the right date and time. The app was started 21 s before Wi-Fi went off, so
    this did not test starting it offline. That was done on Day 10, for the demo video.
  - **Final test, MASSIVE part: done, accepted as final. Do not run it again.** `scripts/final_test.py`
    (committed first, `fd62bd8`), 740 test rows, same prompt without examples, no errors.
    Files: `results/final/`.

    | Final | Untrained | v1 | v2 |
    |---|---|---|---|
    | Whole answer right | 34.1% (252/740) | 69.1% (511/740) | 70.3% (520/740) |
    | Correct action (intent) | 78.5% (581/740) | 91.6% (678/740) | 91.2% (675/740) |
    | Correct details | 37.2% (276/741) | 75.8% (562/741) | 77.1% (571/741) |
    | Invented values (lower is better) | 6.8% (152/2243) | 3.2% (72/2243) | 3.5% (78/2243) |
    | Unsupported commands spotted | 82.0% (82/100) | 94.0% (94/100) | 94.0% (94/100) |

    "Correct details" counts every detail that was said, also when the intent was wrong. Dev whole-answer
    scores were 37%, 68% and 72%. Training clearly helped (untrained to v2: 284 fixed, 16 broken). v2 is
    not clearly better than v1 on Telugu script (40 fixed, 31 broken, could be chance). Its clear gain is
    for English letters, on dev only. Invented values rose slightly from v1 to v2.
  - **v2's 5 most common mistakes** (220 wrong answers, sorted by simple rules, so approximate; one answer
    can have more than one). Only for explaining the results: never use them to improve the model.
    1. Right detail, different edges, 86: label `వచ్చే సోమవారం`, v2 `సోమవారం`.
    2. Mixed up two supported intents, 44: "పది నిమిషాల తర్వాత నాకు గుర్తు చేయండి", label `calendar_set`,
       v2 `alarm_set`.
    3. Filled a field the label leaves empty, 42: the event `సమావేశం`.
    4. Put words in the wrong field, 33: part of "every Tuesday" (`మంగళవారం`) in the date.
    5. Left out a detail, 16: the list name `సరుకులు`.

    Some of these are questionable labels: label `నెలలో`, v2 `ప్రస్తుత నెలలో` (this month).
  - **Laptop sleep during that run:** it slept from about 16:24 to 18:31, probably because it was unplugged
    at 16:18. The run carried on by itself and the answers are not affected. One untrained answer shows
    7,614 s because of it, so never report the untrained model's slowest time. Medians are fine (3.4 to 3.5 s).
  - **Still open:** final test on friends 3 to 6 and on typed messages from friends (once each), after Windows
    is reinstalled. v1 was not timed again in the app, so do not report a v1 speed.
- Day 10 (25 Dec): project finished. Final test, new look and demo video done.
  Friends' typed messages and voice clips were run once each.
  - **Do not run them again, and do not change the model, rules or labels because of these scores.**
    `scripts/final_test.py`, unchanged since `fd62bd8`. No answer is missing and every answer is valid JSON.
    Totals only: `results/final/typed.json`, `results/final/clips.json`. Answers stay in `data/friends/`.
  - **Typed messages:** 60 in English letters, 10 friends x 6, collected for 12 situations I chose
    (listed in the README, separate from the 17 in `docs/friend_situations.md`).
    Claude and Gemini saw them before the test, but the model was already finished. Labels were drafted by
    Gemini and corrected with Claude, but not fully checked by hand. The friends agreed to AI tools being used.

    | | v1 | v2 |
    |---|---|---|
    | **Whole answer right** | 60.0% (36/60) | 63.3% (38/60) |
    | Correct action (intent) | 76.7% (46/60) | 86.7% (52/60) |
    | Correct details | 65.2% (45/69) | 78.3% (54/69) |
    | Invented values (lower is better) | 1.9% (2/106) | 5.7% (6/106) |
    | Unsupported commands spotted | 100.0% (10/10) | 100.0% (10/10) |

    Whole answers, v1 to v2: 5 fixed, 3 broken. v2 got more actions and details right but invented more
    (6/106 against 2/106). The big dev gain for English letters (35 to 68) did not show up: those
    dev commands were made from word lists, not typed by people.
  - **Voice clips:** 11 from friends 3 to 6.

    | | v1, speech text | v1, true words | v2, speech text | v2, true words |
    |---|---|---|---|---|
    | **Whole answer right** | 27.3% (3/11) | 81.8% (9/11) | 27.3% (3/11) | 63.6% (7/11) |
    | Correct action (intent) | 90.9% (10/11) | 100.0% (11/11) | 90.9% (10/11) | 100.0% (11/11) |
    | Correct details | 12.5% (2/16) | 62.5% (10/16) | 12.5% (2/16) | 62.5% (10/16) |
    | Invented values (lower is better) | 0.0% (0/17) | 0.0% (0/17) | 0.0% (0/17) | 0.0% (0/17) |
    | Unsupported commands spotted | 100.0% (2/2) | 100.0% (2/2) | 100.0% (2/2) | 100.0% (2/2) |

    Shruti word errors: 63.1% (77/122), or 52.5% (64/122) without script differences. On friends 1 and 2,
    who recorded suggested sentences, it was 38.2% (13/34).
  - **What to say about it:** speech recognition is the weakest part (details 2/16 from the speech text, 10/16
    from the true words). v2 is not a clear win over v1. The samples are small, so the numbers are rough.
  - README, `docs/friend_situations.md` (typed messages are shown to AI tools) and a new chart,
    `results/charts/final.svg`, are updated.
  - **New look for the app** (`.streamlit/config.toml`, `src/app.py`): only the screens changed, not the model,
    prompt, rules, storage, speech or search code.
    - Light theme in teal and grey, with fonts Windows already has, so nothing is downloaded. The page loaded
      nothing from outside the laptop. Two small CSS rules colour the cards: Streamlit has no setting for that.
    - Command page: microphone, box and Go in one card, with 4 example buttons that only fill the box.
      The result is a card with everything that will be saved, the "You said" words, Save and Cancel.
      "Change details" opens by itself for a question, a missed word, a note or a missing detail.
    - Saved page: cards for what is coming up, and past items in a closed "Past (n)" section.
      Repeating ones are never past. "You said" is not shown for list items: the storage code does not return it.
    - 7 new screen tests, 112 in total, all pass. Real v2 understood the 4 examples.
      The README screenshot uses made-up data.
  - **Demo video:** https://youtu.be/ZtEoFiNxHK0, linked in the README under the screenshot. The app was started
    and used with Wi-Fi off, with the new look, one spoken command and some typed ones. This was the last
    offline test still open.
  - **Nothing in the 10-day plan is still open.** Left as they are, and said in the README: the trained model is not
    published, and speech recognition is the weakest part.
