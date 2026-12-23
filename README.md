# Vernacular, Low-Bandwidth & Privacy-First Workflows

> An offline Telugu voice and text assistant. You speak or type an alarm, calendar or list command in Telugu or mixed Telugu-English, and it saves a structured record on your laptop. After setup, it needs no internet.

![Status](https://img.shields.io/badge/status-final%20test%20partly%20done-orange)
![Python](https://img.shields.io/badge/python-3.13-blue)
![License](https://img.shields.io/badge/license-MIT-green)

> **Status (23 December 2026):** the app works, by voice and by typing, with Wi-Fi off. The final test is done for the 740 MASSIVE commands, but not yet for friends' voice clips and typed messages. Every score below is labelled **dev** (used while building) or **final** (run once at the end).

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
- **Version 2 is not clearly better than version 1 on Telugu script.** On the final test it fixed 40 answers and broke 31, which could be chance. Its clear gain, measured on dev only, is for commands typed in English letters (next section).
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

The clear gain is for commands written **fully in English letters: 35% to 68%** (35 answers newly right, 2 newly wrong). The other differences are small and could partly be chance. The final MASSIVE test is all in Telugu script, so it does not check this gain.

### Voice (development clips)

A small test on 6 clips from 2 friends, recorded with permission. These two friends recorded **sentences that were suggested to them**, and the clips were also used to find mistakes, so treat the numbers as rough. Versions 1 and 2 gave the same answers.

| | Result |
|---|---|
| Words the speech model got wrong | 38% (13 of 34) |
| Correct action, from the speech text | 6 of 6 |
| Correct details, from the speech text | **3 of 9** |
| Correct details, if the speech text had been perfect | 8 of 9 |

**Speech recognition is the weakest part.** The action was always right, but most details were not. This is why the app shows the text it heard before doing anything with it.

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

### Final test

Each kind of data is run once and gets its own score. None of it was used for training or for choosing between versions. The MASSIVE part is done. Version 2:

| Measure | MASSIVE test commands (740) | Voice clips from 4 other friends (11) | Typed messages from friends (being collected) |
|---|---|---|---|
| Whole answer right | **70.3% (520/740)** | not run yet | not run yet |
| Correct action (intent) | 91.2% (675/740) | not run yet | not run yet |
| Correct details | 77.1% (571/741) | not run yet | not run yet |
| Invented values | 3.5% (78/2243) | not run yet | not run yet |

### How the friends' data was handled

- All six friends who recorded clips gave permission. Their recordings and sentences are not published, only the scores.
- Friends 1 and 2 recorded suggested sentences. Their clips were used to find mistakes, and are not part of the final test.
- **The correct answers (labels) for the voice clips were drafted with an AI tool and then checked by me.**
- **While drafting, the AI tool saw the sentences of friends 3 to 6,** who are in the final test. The labels were locked before any voice test, and those clips have not been run through the models yet. Still, that part of the final test is not completely unseen by the tools used to build this project.

## ⚠️ Known limitations

- **Voice details are often wrong** and need checking, as shown above.
- **Some tests are small:** the voice test has 6 clips, and English-letter typing was only tested on 100 dev commands.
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

Run the 105 tests (no model needed):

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
- [ ] Run the final test once on friends' voice clips and typed messages
- [ ] Record a demo video with Wi-Fi off

## 🙏 Acknowledgements

- **MASSIVE** by Amazon (FitzGerald et al., 2022), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Source: [github.com/alexa/massive](https://github.com/alexa/massive). The files in `data/processed/` are modified: filtered to te-IN alarm, calendar and list commands plus a sample of other commands, converted to this project's format, and, for version 2, partly rewritten in English letters (see [docs/schema.md](docs/schema.md)).
- **Gemma 4 E2B** by Google, **Shruti Telugu** by udgamlabs (Apache-2.0), **Unsloth** and **llama.cpp**.
- The friends who recorded voice clips.

## 📄 License

The code in this project is licensed under the MIT License. See [LICENSE](LICENSE) for details. Datasets and models keep their own licences.

## 👤 Author

**Daddanala Pavan Mani Bhargava**
B.Tech CSE, KL University
GitHub: [@pavanmanibhargava](https://github.com/pavanmanibhargava)
