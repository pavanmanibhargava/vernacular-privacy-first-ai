# Vernacular, Low-Bandwidth & Privacy-First Workflows

> An offline Telugu voice and text assistant. You speak or type an alarm, calendar or list command in Telugu or mixed Telugu-English, and it saves a structured record on your laptop. After setup, it needs no internet.

![Status](https://img.shields.io/badge/status-finished-brightgreen)
![Python](https://img.shields.io/badge/python-3.13-blue)
![License](https://img.shields.io/badge/license-MIT-green)

> **Status (25 December 2026):** the project is finished. The app starts and works with Wi-Fi off, by voice and by typing. The final test is done: 740 MASSIVE commands, 60 typed messages from friends and 11 voice clips from friends. Typing works much better than voice. Every score below is labelled **dev** (used while building) or **final** (run once at the end).

<img src="docs/app_command.png" width="560" alt="The Command page. The typed command 'repu udayam 6 ki alarm pettu' became a card: Set alarm, Sat 26 Dec 2026, 6:00 AM, repeat never, with the user's own words under the date and time, and Save and Cancel buttons">

*The app shows what it understood, and saves nothing until you press Save.*

[Watch the demo (recorded with Wi-Fi off)](https://youtu.be/ZtEoFiNxHK0)

![Bar chart of fully correct answers. Untrained model: 37% dev, 34.1% final. Untrained with 3 examples: 39% dev only. Version 1: 68% dev, 69.1% final. Version 2: 72% dev, 70.3% final](results/charts/models.svg)

---

## 📌 Problem

Most voice assistants assume English, a fast internet connection and that you are happy to send your voice to a cloud server. Many Telugu speakers:

- mix Telugu and English in one sentence ("repu morning 7 ki alarm pettu")
- type Telugu in English letters as well as in Telugu script
- have slow or unreliable internet
- do not want their voice or personal plans to leave their device

## 💡 Solution

A small language model (Gemma 4 E2B) is **fine-tuned** to turn a command into a **predictable JSON record**. A ready-made speech model handles voice. Both run **on the processor of a normal Windows laptop**, with no graphics card.

```text
Voice -> ready-made speech model -> text --+
                                           +-> fine-tuned text model -> JSON -> checks -> user edits -> saved
Typed text --------------------------------+
```

"రేపు ఉదయం 7 కి అలారం పెట్టు" ("set an alarm for 7 tomorrow morning") becomes:

```json
{"intent": "alarm_set", "date_text": "రేపు", "time_text": "ఉదయం 7", "repeat_text": null}
```

**The model only copies the user's words.** Ordinary Python code turns "రేపు" (tomorrow) into a real date. Copying is much easier for a small model than working out dates, and ordinary code can be tested. The full format is in [docs/schema.md](docs/schema.md).

## ✨ Features

- **Telugu script, Telugu in English letters, or a mix**
- **Voice or typing:** the text heard appears in a box, so the user can fix it before continuing
- **Alarms, calendar events and lists:** set or add, ask about, and remove. Alarms are saved, but they do not ring.
- **"Unsupported" instead of a guess** for other commands, such as weather or music
- **Questions instead of invented details:** if the time is missing or unclear, the app asks. Save stays off until every question is answered.
- **Warnings:** if the model leaves out a date, time or repeat word, the app says so
- **Private:** records stay in a local SQLite file, recordings are never written to disk, and only this laptop can open the app

## 📊 Results

### Text model

Two sets of Telugu-script commands from MASSIVE, neither used for training:

- **Dev:** 100 commands, used to compare versions while building.
- **Final:** 740 commands, run once at the end. **These are the scores to trust.**

| | Untrained, dev | Untrained, **final** | Version 1, dev | Version 1, **final** | Version 2, dev | Version 2, **final** |
|---|---|---|---|---|---|---|
| **Whole answer right** | 37.0% (37/100) | **34.1% (252/740)** | 68.0% (68/100) | **69.1% (511/740)** | 72.0% (72/100) | **70.3% (520/740)** |
| Correct action (intent) | 84.0% (84/100) | 78.5% (581/740) | 88.0% (88/100) | 91.6% (678/740) | 91.0% (91/100) | 91.2% (675/740) |
| Correct details | 37.5% (42/112) | 37.2% (276/741) | 75.0% (84/112) | 75.8% (562/741) | 78.6% (88/112) | 77.1% (571/741) |
| Invented values (lower is better) | 6.6% (19/287) | 6.8% (152/2243) | 2.1% (6/287) | 3.2% (72/2243) | 2.8% (8/287) | 3.5% (78/2243) |
| Unsupported commands spotted | 84.6% (11/13) | 82.0% (82/100) | 92.3% (12/13) | 94.0% (94/100) | 92.3% (12/13) | 94.0% (94/100) |

- **Training clearly helped:** fully correct answers went from 34% to about 70% on the final test.
- **Version 2 is not clearly better than version 1 on Telugu script.** On the final test it fixed 40 answers and broke 31, which could be chance. Its clear gain, measured on dev only, is for commands in English letters made from word lists (next section). It did not clearly carry over to [real messages from friends](#final-test).
- **Version 2 invents slightly more values than version 1:** 3.5% against 3.2% on the final test.
- **Dev was a fair guide:** the whole-answer scores differ by less than 3 points.

How to read the table:

- **Whole answer right** = the action and every detail match the label exactly, with nothing extra.
- **Correct details** = dates, times, people and so on that the user really said, over all commands.
- **Invented values** = the model filled a detail that should be empty.
- Every answer was valid JSON. All three models got the same prompt, without examples. With 3 examples in the prompt, the untrained model reached 39% whole answers on dev.
- **Version 1** was trained on 2,987 Telugu-script commands. **Version 2** also saw 3,000 copies of them in mixed and English-letter styles.

### Writing styles (dev only)

![Bar chart of fully correct answers for version 1 and version 2. Telugu script: 68% and 72%. English words in English letters: 70% and 72%. All in English letters: 35% and 68%. Common words in English: 65% and 73%](results/charts/styles.svg)

The clear gain is for commands written **fully in English letters: 35% to 68%** (35 answers newly right, 2 newly wrong). The other differences are small and could partly be chance. The final MASSIVE test is all in Telugu script, so it does not check this gain. The [typed messages from friends](#final-test) do, and there the gain was small.

### Voice (development clips)

A small test on 6 clips from 2 friends, recorded with permission. These two friends recorded **sentences that were suggested to them**, and the clips were also used to find mistakes, so treat the numbers as rough. Versions 1 and 2 gave the same answers.

| | Result |
|---|---|
| Words the speech model got wrong | 38% (13 of 34) |
| Correct action, from the speech text | 6 of 6 |
| Correct details, from the speech text | **3 of 9** |
| Correct details, if the speech text had been perfect | 8 of 9 |

The action was always right, but most details were not. This is why the app shows the text it heard before doing anything with it. The [final voice test](#final-test), with 4 other friends, had even more speech errors.

### Speed and memory

Version 2 in the real app, median of each kind of command. Two runs gave the same medians.

| | Result |
|---|---|
| Typed command, from Go to the checked record | 3.5 s |
| Voice command, from the recording to the checked record | 3.2 s |
| Peak memory with voice loaded, without the browser | 3.2 GB |

Laptop: Windows 11, Intel i5-1155G7, 12 GB RAM, no NVIDIA graphics card, on the charger, with only 2.1 to 3.3 GB of memory free. Voice was measured with one short clip. The time a user spends checking the text is not counted.

### Wi-Fi off

With Wi-Fi off, one typed and one spoken alarm command were understood and saved with the right date and time.

For the [demo video](https://youtu.be/ZtEoFiNxHK0), the app was also **started** with Wi-Fi already off, then used with one spoken command and some typed ones.

### Final test

![Bar chart of fully correct answers in the final test, version 1 and version 2. MASSIVE: 69.1% and 70.3%. Friends' typed messages: 60% and 63.3%. Friends' voice, speech text: 27.3% and 27.3%. The same clips, true words: 81.8% and 63.6%](results/charts/final.svg)

Three kinds of data, each run **once** and scored separately. None of it was used for training or for choosing between versions. The MASSIVE scores are in the [first table](#text-model). The two friends' tests are below.

**In short:**

- **Speech recognition is the weakest part.** From the speech text, only 2 of 16 details were right.
- **Version 2 is not a clear win over version 1.** It got more actions and details right on typed messages, but it also invented more.
- **The friends' samples are small:** 60 messages and 11 clips. One answer changes a score by about 2 points for messages and 9 points for clips, so treat these numbers as rough.

#### Typed messages from friends (60 messages, 10 friends)

| | Version 1 | Version 2 |
|---|---|---|
| **Whole answer right** | 60.0% (36/60) | 63.3% (38/60) |
| Correct action (intent) | 76.7% (46/60) | 86.7% (52/60) |
| Correct details | 65.2% (45/69) | 78.3% (54/69) |
| Invented values (lower is better) | 1.9% (2/106) | 5.7% (6/106) |
| Unsupported commands spotted | 100.0% (10/10) | 100.0% (10/10) |

- Version 2 fixed 5 whole answers and broke 3. That is too close to call.
- **Version 2 invented more details:** 6/106 against 2/106 for version 1.
- **The big dev gain for English letters did not show up here.** On dev, version 2 went from 35% to 68%, but those commands were made from word lists. With messages typed by real people, it went from 36/60 to 38/60.

#### Voice clips from friends (11 clips, 4 friends)

Each clip was scored twice. **Speech text** is what the speech model wrote down, as in the app. **True words** is what the person really said, written down by hand, so it shows the text model without speech errors.

| | Version 1, speech text | Version 1, true words | Version 2, speech text | Version 2, true words |
|---|---|---|---|---|
| **Whole answer right** | 27.3% (3/11) | 81.8% (9/11) | 27.3% (3/11) | 63.6% (7/11) |
| Correct action (intent) | 90.9% (10/11) | 100.0% (11/11) | 90.9% (10/11) | 100.0% (11/11) |
| Correct details | 12.5% (2/16) | 62.5% (10/16) | 12.5% (2/16) | 62.5% (10/16) |
| Invented values (lower is better) | 0.0% (0/17) | 0.0% (0/17) | 0.0% (0/17) | 0.0% (0/17) |
| Unsupported commands spotted | 100.0% (2/2) | 100.0% (2/2) | 100.0% (2/2) | 100.0% (2/2) |

| Words the speech model got wrong | |
|---|---|
| All differences | **63.1% (77/122)** |
| Not counting English words written in the other script | 52.5% (64/122) |

- **The app still finds the right action** from the speech text (10 of 11), but the details are mostly wrong. This is why the user can correct the text before anything is saved.
- **With the true words, version 2 got fewer whole answers right than version 1** (7 against 9 of 11). From the speech text they were equal.

### How the friends' data was handled

**Typed messages**

- 60 messages in English letters from 10 friends, 6 each, collected for 12 situations I chose. So they are real messages, but not a random sample of what people would ask.
- **The 12 situations** (a separate list from the 17 in [docs/friend_situations.md](docs/friend_situations.md)): 1 to 3 set, check and remove an alarm; 4 to 6 set, check and remove a calendar event; 7 to 10 create, add to, check and remove from a list; 11 ask about the weather; 12 play a song. Five friends answered 1 to 6, and five other friends answered 7 to 12.
- **Claude and Gemini saw the messages before the test.** The model was already finished, and nothing in it was changed afterwards.
- The correct answers (labels) were drafted by Gemini and corrected with Claude. They were **not fully checked by hand**, so a few may be wrong.

**Voice clips**

- 17 clips from 6 friends. Friends 1 and 2 recorded suggested sentences. Their 6 clips were used to find mistakes, and are not part of the final test.
- The labels were drafted with an AI tool and then checked by me. **While drafting, the AI tool saw the sentences of friends 3 to 6,** who are in the final test. The labels were locked before any voice test.

**Both**

- The friends gave permission and agreed to AI tools being used. Their recordings, messages and names are not published, only the scores.
- Because AI tools that helped build this project had seen the data, the friends' tests are not completely unseen. The models were never trained on any of it.

## ⚠️ Known limitations

- **Speech recognition is the weakest part.** In the final test it got 77 of 122 words wrong, so voice details are often wrong and need checking.
- **The friends' tests are small:** 60 typed messages and 11 voice clips.
- **Version 2 invents slightly more details than version 1,** in the final MASSIVE test and on typed messages.
- **"Every Monday" can lose the "every".** The training data labels ప్రతి (every) with a weekday in three different ways. The app notices and asks. Details: [docs/v2_data_plan.md](docs/v2_data_plan.md#known-issues-kept-on-purpose).
- **Some labels in the dataset are inconsistent,** for example whether గంటలకు ("o'clock") belongs to the time. This limits the score any model can reach.
- **English-letter training data was made by word lists,** not written by people, so real spellings may vary more.

## 🧠 How it was trained

1. **Data:** the Telugu part of Amazon's MASSIVE dataset, keeping alarm, calendar and list commands plus a sample of others as "unsupported". List items were not labelled, so I added those labels myself with help from a model, and reviewed every row.
2. **No overlap:** a sentence that also appears in the dev or test data was removed from training.
3. **Training:** QLoRA with Unsloth on a free Kaggle T4 GPU. Only small added weights are trained, not the whole model.
4. **Running on the laptop:** the result is converted to a 4-bit GGUF file (3.4 GB) and run with `llama.cpp`.

Notebooks: [version 1](notebooks/day4_train_v1.ipynb), [version 2](notebooks/day7_train_v2.ipynb).

## 🏗️ Architecture

| Stage | What it does | Where |
|---|---|---|
| 1. Input | Voice or typed text | Streamlit, `src/app.py` |
| 2. Speech to text | Writes down Telugu speech | Shruti Telugu (ready-made), `src/speech.py` |
| 3. Text model | Turns the command into JSON | Fine-tuned Gemma 4 E2B on `llama.cpp`, `src/model.py` |
| 4. Checks | Rejects words the user never said, warns about missed ones | `src/understand.py` |
| 5. Dates and times | Turns "రేపు" into a date, or asks | `src/date_time_rules.py` |
| 6. Search | Finds records to show or remove | `src/search.py` |
| 7. Storage | Saves records in one SQLite file | `src/storage.py` |

## 🚀 Getting started

Tested only on Windows 11 with Python 3.13.

**The trained model is not published yet,** so running the app means training it first with the [version 2 notebook](notebooks/day7_train_v2.ipynb) on Kaggle.

1. Install the project:

```powershell
git clone https://github.com/pavanmanibhargava/vernacular-privacy-first-ai.git
cd vernacular-privacy-first-ai
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

2. Download the CPU version of [llama.cpp](https://github.com/ggml-org/llama.cpp/releases) for Windows (tested with build b13364) and unzip it.
3. Download the speech model (32 MB):

```powershell
.venv\Scripts\hf download udgamlabs/Shruti-ONNX --include "te/onnx/*" --local-dir models/Shruti-ONNX
```

4. Open `settings.toml` and set `model_path`, `llama_server` and `speech_model` to your own files.
5. Start the app, then open http://127.0.0.1:8501. From here on, no internet is needed.

```powershell
.venv\Scripts\python -m streamlit run src\app.py
```

Run the 112 tests (no model needed):

```powershell
.venv\Scripts\python -m unittest discover -s tests
```

## 📁 Project structure

```text
vernacular-privacy-first-ai/
├── data/
│   ├── labels/       # my reviewed list-item labels
│   ├── mappings/     # word lists used to make the version 2 data
│   └── processed/    # training, dev and test data
├── docs/             # output format and version 2 data plan
├── notebooks/        # Kaggle training notebooks
├── results/          # answers, scores and charts
├── scripts/          # build data, score, compare versions, measure speed, draw charts
├── src/              # the app
├── tests/
├── settings.toml     # where the models are on your laptop
└── requirements.txt
```

Friends' recordings, raw downloads, model files and saved records are never committed.

## 🗺️ Roadmap

- [x] Filter MASSIVE Telugu and fix the JSON format
- [x] Write the scoring code and score the untrained model
- [x] Train and score version 1 (Telugu script)
- [x] Train and score version 2 (mixed and English-letter text)
- [x] Build the app with voice, editing, questions and warnings
- [x] Measure speed and memory, and test with Wi-Fi off
- [x] Run the final test once on the MASSIVE commands
- [x] Run the final test once on friends' voice clips and typed messages
- [x] Record a demo video with Wi-Fi off

## 🙏 Acknowledgements

- **MASSIVE** by Amazon (FitzGerald et al., 2022), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Source: [github.com/alexa/massive](https://github.com/alexa/massive). The files in `data/processed/` are modified: filtered to te-IN alarm, calendar and list commands plus a sample of other commands, converted to this project's format, and, for version 2, partly rewritten in English letters (see [docs/schema.md](docs/schema.md)).
- **Gemma 4 E2B** by Google, **Shruti Telugu** by udgamlabs (Apache-2.0), **Unsloth** and **llama.cpp**.
- The friends who recorded voice clips and typed messages.

## How I used AI tools

Built with help from Claude Code (coding) and Gemini (drafting labels). I chose the problem, collected the friends' data, trained the model on Kaggle and tested the app.

## 📄 License

The code in this project is licensed under the MIT License. See [LICENSE](LICENSE) for details. Datasets and models keep their own licences.

## 👤 Author

**Daddanala Pavan Mani Bhargava**
B.Tech CSE, KL University
GitHub: [@pavanmanibhargava](https://github.com/pavanmanibhargava)
