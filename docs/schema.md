# Output format (schema) and data rules

Decided on Day 2 (17 Dec 2026). The model reads one Telugu or mixed Telugu-English
command and writes one JSON object in this format. The dataset builders are
`scripts/build_dataset.py` (version 1) and `scripts/build_v2_dataset.py` (version 2, section 8).

## 1. Fields

| Field | Meaning | Filled from MASSIVE slots |
|---|---|---|
| `intent` | what the user wants | the MASSIVE intent, or `"unsupported"` |
| `date_text` | which day | `date` |
| `time_text` | clock time or part of day | `time`, `timeofday` |
| `repeat_text` | how often | `general_frequency` |
| `event_text` | what the event is | `event_name`; `meal_type` only if there is no `event_name` |
| `people_text` | who it is with | `person`, `relation` |
| `place_text` | where | `place_name`, `business_name` |
| `list_text` | which list | `list_name` |
| `item_text` | what to add to or remove from a list | not labelled in MASSIVE: added by hand (section 6) |

**`_text` means "the user's own words, copied exactly".** The model never converts
anything. Ordinary Python code later turns "రేపు" into a real date and "ఆరు గంటలకు" into 06:00.
Copying is much easier for a small model than date arithmetic, and the code can be tested.

## 2. Which intents use which fields

Every field of the intent's group is **always present**, in this order.

| Intents | Fields |
|---|---|
| `alarm_set`, `alarm_query`, `alarm_remove` | `date_text`, `time_text`, `repeat_text` |
| `calendar_set`, `calendar_query`, `calendar_remove` | `date_text`, `time_text`, `repeat_text`, `event_text`, `people_text`, `place_text` |
| `lists_createoradd`, `lists_query`, `lists_remove` | `list_text`, `item_text` |
| `unsupported` | none |

Examples:

```json
{"intent": "alarm_set", "date_text": "రేపు", "time_text": "ఉదయం 7", "repeat_text": null}
{"intent": "calendar_remove", "date_text": "రేపటికి", "time_text": null, "repeat_text": null, "event_text": "సమావేశాన్ని", "people_text": null, "place_text": null}
{"intent": "lists_createoradd", "list_text": "కిరాణా", "item_text": "కాఫీని"}
{"intent": "unsupported"}
```

Why only the group's fields, not all 8 every time: the laptop writes about 11 tokens a
second, so every extra `"x": null` costs time.

## 3. Null rules (missing details)

- A detail the user did not say is `null`. Never an empty string, never left out, never guessed.
- "Invented value" = the label is `null` but the model wrote text. This is scored separately.
- The app, not the model, decides what to ask. Example: `alarm_set` with `time_text: null`
  makes the app ask "What time?".
- `unsupported` has no fields at all, so it cannot invent any.

## 4. Slot merge rules

1. Slots are read from MASSIVE's `annot_utt`, e.g. `[date : రేపు] [time : ఉదయం ఏడు] కి అలారం పెట్టు`.
2. Each slot goes to its field from the table in section 1.
3. If several slots go to the same field (e.g. `timeofday` + `time`, or `time` twice),
   their words are joined with one space **in sentence order**: "ఉదయం" + "ఏడు" → "ఉదయం ఏడు".
4. `meal_type` goes to `event_text` only when the sentence has no `event_name`
   ("అమ్మతో లంచ్" → `event_text: "లంచ్"`).
5. A slot whose field is not in the intent's group is dropped (e.g. a `date` in a list
   command, or an `event_name` in an alarm command). The builder prints how many.
6. All other slot types (`alarm_type`, `sport_type`, `app_name`, ... 20 types, each in
   fewer than 15 rows) are dropped: too rare to learn, and some are mislabelled.
7. **Endings are kept exactly as labelled** ("ఆరు గంటలకు", "రేపటికి"). The date and time code
   strips endings such as కి / కు / న with a tested rule, instead of editing labels by hand.
8. Spaces are tidied: leading and trailing spaces removed, runs of spaces made one.

## 5. Cleaning and sampling rules

- **Scope:** rows from MASSIVE scenarios `alarm`, `calendar`, `lists` keep their intent.
- **Split overlap:** any **train** row whose sentence also appears in dev or test is dropped,
  so a test sentence can never be trained on. Dev and test rows are never dropped.
- **Unsupported:** sampled from the other 15 MASSIVE scenarios (music, weather, email, ...),
  **spread evenly across scenarios**, with a fixed random seed (`SEED = 0`):
  - train: 400 rows (about 27 per scenario)
  - dev: 70 and test: 100, about the same share of each split as in train, so
    "unsupported" can be scored. These are only used for scoring, never for training.
- **Known wrong labels** (e.g. questions labelled `calendar_set`) are kept for now.
  Day 3 scores will show whether they matter.

## 6. `item_text` labelling

MASSIVE almost never labels list items ("షాపింగ్ జాబితాకు **పాలు** జోడించాను" only tags
షాపింగ్). So `item_text` comes from a separate, hand-reviewed file:

- For `lists_createoradd` and `lists_remove` rows, the untrained Gemma suggests the item,
  copied from the sentence (`scripts/suggest_items.py`). A person reviews and corrects
  every suggestion in `data/labels/item_suggestions.csv`, column `final_item`.
- `scripts/build_dataset.py` reads `final_item` into `item_text`; `none` becomes `null`.
  Every lists_createoradd/lists_remove row must have a reviewed label, or the build stops.
- `lists_query` rows read a list, they do not name an item, so `item_text` stays `null`.
- Train: reviewed suggestions become training labels.
- Dev and test: reviewed suggestions become **scoring labels only**. Dev and test are
  never used for training, prompt examples or tuning.

## 7. Files

`data/processed/{train,dev,test}.jsonl`, one row per line:

```json
{"id": "massive-8331", "split": "train", "source": "massive", "scenario": "calendar",
 "text": "రేపటికి నా సమావేశాన్ని తొలగించు", "output": {...}}
```

Unsupported rows also have `"orig_intent"` (e.g. `"weather_query"`) for error analysis.

## 8. Version 2 styles (Day 7)

The JSON format is the same. Version 2 adds copies of train rows in three new styles of text.
The plan and the review corrections are in `docs/v2_data_plan.md`, the word lists in `data/mappings/`.

| `style` | What changes | Example | Train copies |
|---|---|---|---|
| (none) | nothing: the version 1 row | రేపు ఉదయం అలారం పెట్టు | 2,987 (all) |
| `a` | English words in English letters | రేపు ఉదయం alarm పెట్టు | 700 |
| `b` | whole sentence in English letters | repu udayam alarm pettu | 750 |
| `b_swap` | the same, with common words in English | tomorrow morning alarm pettu | 750 |
| `c_en` | common Telugu words swapped for English, in English letters | tomorrow morning alarm పెట్టు | 400 |
| `c_te` | the same, in Telugu letters | టుమారో మార్నింగ్ అలారం పెట్టు | 400 |

- **Labels are still the user's own words.** The same word-by-word change is made to the text and
  to its labels: "repu udayam alarm pettu" has `date_text: "repu"`, never "రేపు".
- A word with two spellings ("repu", "reepu") gets one of them for the whole row.
- Only rows whose labels are whole words copied from the text are used for copies.
- Nothing that matches a dev or test sentence, in any style, is added.

New files in `data/processed/`:

| File | Rows | Use |
|---|---|---|
| `train_v2.jsonl` | 5,987 | training version 2 |
| `dev100_a.jsonl`, `dev100_b.jsonl`, `dev100_c.jsonl` | 100 each | scoring only: the 100 scored dev rows in each style |
| `dev_loss_v2.jsonl` | 200 | choosing the best checkpoint: 50 original, 50 a, 50 b, 50 c, none of them scored |

Copies also have `"style"` and `"from_id"` (the row they were made from).
Check the data with `python scripts/check_v2_dataset.py --tokens`.

Data: MASSIVE by Amazon (FitzGerald et al., 2022), CC BY 4.0, modified.
