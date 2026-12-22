# Version 2 training data: approved plan

Approved on Day 7 (22 Dec 2026). Goal: teach the model mixed Telugu-English and English-letter
commands. MASSIVE has only Telugu script.

## Rows

| Rows | Count | What changes | Example |
|---|---|---|---|
| Original | 2,987 | nothing: all version 1 train rows are kept | రేపు ఉదయం అలారం పెట్టు |
| Style (a) | 700 | English words written in English letters, as the speech model often writes them | రేపు ఉదయం alarm పెట్టు |
| Style (b) | 1,500 | the whole sentence in English letters, as people type. Half also use the swaps | repu udayam alarm pettu |
| Style (c) | 800 | common Telugu words swapped for English ones. Half in English letters, half in Telugu letters | tomorrow morning alarm పెట్టు / టుమారో మార్నింగ్ అలారం పెట్టు |
| **Total** | **5,987** | | |

## Rules

1. New rows are made from **train rows only**. The version 1 files stay unchanged.
2. Every change is made **word by word from a mapping** in `data/mappings/`. The same mapping is
   applied to the text and to its labels, so labels stay exact copies of the text.
3. If a word has two spellings, one is picked per row and used in both the text and the label.
4. The mappings come from general word lists and the train data, **never from friends' clips**.
5. Unsupported rows are copied too. Otherwise the model could learn that English letters always
   mean a supported command.
6. Fixed random seed. Each style keeps the same mix of intents as train.
7. Numbers become digits ("ఏడు" -> 7), unless two numbers are side by side ("ఇరవై ఐదు" ->
   "twenty five", not "20 5"). In rows with hundreds or thousands they are not swapped.
8. Dev copies are made the same way, **for scoring and for the dev loss only**, never for training:
   the same 100 scored rows in each style, and a 200-row dev loss set with 50 rows per style
   (original, a, b, c). The two sets come from different dev rows.

## Mappings (`data/mappings/`)

| File | What it holds |
|---|---|
| `english_words.csv` | English words that MASSIVE writes in Telugu letters: అలారం -> alarm |
| `swaps.csv` | common Telugu words -> English, in English letters and in Telugu letters |
| `spellings.csv` | hand-checked English-letter spellings, with a second common spelling if there is one |

All other words are spelled by letter rules in `scripts/build_v2_dataset.py`.

## Corrections made during review

- Swaps removed: తర్వాత (after), ముందు (before), గంట (hour), పరీక్ష (exam: wrong for medical
  tests), వారాంతంలో (weekend: it would lose the ending లో).
- Swaps changed: మొత్తం is "all" (ఆల్), not "total". భోజనం is "food", not "lunch".
- వివాహం and పెళ్లి stay "marriage".
- Spellings: ఈ is "ee" or "e". ఏ is only "ye", so "e" has one meaning. ఈరోజు is "eeroju" or "eroju".
- Spelling fixes: శ is "sh" (shukravaram), అప్ డేట్ is "update", మాక్సిమం is "maximum".

## Checks before training

Every new label is an exact copy of its text. No new train row matches a dev or test sentence,
original or converted. No exact duplicates. No text with two different labels. The longest row
fits in 512 tokens.

## Known issues (kept on purpose)

Both were already in the version 1 training data. They are kept so that version 1 and version 2
share the same original rows and the comparison is fair.

- **26 repeated rows:** short commands that MASSIVE has more than once, such as "అలారం పెట్టు".
- **One sentence with two labels:** "ఉదయం ఐదు గంటలు కి అలారం పెట్టు" has `time_text`
  "ఉదయం ఐదు గంటలు" in one row and "ఉదయం ఐదు" in another.

**ప్రతి (every) with a weekday is labelled in three ways.** This one was found later, on 22 December,
while trying the app. 60 train rows have ప్రతి, prathi or every just before a weekday:

| Label | Version 1 rows | Added copies | Total |
|---|---|---|---|
| In `repeat_text`: "ప్రతి సోమవారం" (correct) | 19 | 26 | 45 |
| In `date_text`: "ప్రతి ఆదివారం" | 5 | 5 | 10 |
| ప్రతి left out: only "సోమవారం" in `date_text` | 3 | 2 | 5 |

Only one of the 60 is an alarm, and its label leaves ప్రతి out. This is probably why version 1
answers "ప్రతి సోమవారం ఉదయం 7 గంటలకు అలారం పెట్టు" with the date "సోమవారం" and no repeat. Version 2
has the same labels, so it may do the same. The data was not changed. Instead the app warns about
the missed word and asks "Repeat every Monday?" before it saves.

None of the new rows repeats another row or has two labels. `scripts/check_v2_dataset.py` reports
the first two as KNOWN, and fails if their number ever changes.

Also: 66 version 1 rows have a joined or part-word label, so no copies were made from them. Style
(a) has 7 fewer `lists_query` rows than planned (too few contain an English word); other list rows
fill the gap.

## Training

Same settings as version 1 (`notebooks/day4_train_v1.ipynb`). Only the training data, the output
name and the dev loss set change, so the comparison is fair. 5,987 rows x 2 epochs / batch 8 =
1,498 steps, about 1 h 45 min (version 1: 53 min for 748 steps).
