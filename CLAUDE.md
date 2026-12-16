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

- Day 1:
