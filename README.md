# Vernacular, Low-Bandwidth & Privacy-First Workflows

> An offline Telugu voice and text assistant. You speak or type an alarm, calendar or list command in Telugu or mixed Telugu-English, and it saves a structured record on your laptop. After setup, it needs no internet.

![Status](https://img.shields.io/badge/status-in%20development-orange)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

> **Status:** Work in progress (16 to 25 December 2026). Everything below describes the **planned** system. Results will be added once they are measured.

---

## 📌 Problem

Most voice assistants assume English, a fast internet connection and that you are happy to send your voice to a cloud server. Many Telugu speakers:

- mix Telugu and English in one sentence ("repu morning 7 ki alarm pettu")
- type Telugu in English letters as well as in Telugu script
- have slow or unreliable internet
- do not want their voice or personal plans to leave their device

## 💡 Planned Solution

A small language model is **fine-tuned** to turn Telugu and code-mixed commands into a **predictable JSON record**. A ready-made speech model handles voice. Everything runs **locally** on a normal Windows laptop with no GPU.

```text
Voice -> ready-made speech model -> text --+
                                           +-> fine-tuned text model -> JSON -> checks -> user edits -> saved
Typed text --------------------------------+
```

Example input: `repu morning 7 ki alarm pettu` ("set an alarm for 7 tomorrow morning")

```json
{"intent": "alarm_set", "date_text": "repu", "time_text": "morning 7"}
```

The model only copies the words it heard ("repu" = tomorrow). Ordinary Python code, not the model, turns "repu" into a real date. The exact JSON fields will be fixed after studying the dataset labels.

## ✨ Planned Features

- 🗣️ **Telugu and code-mixed input**: Telugu script, Telugu in English letters, and mixed Telugu-English
- 🎙️ **Voice or typing**: speak a command or type it
- ⏰ **Three kinds of commands**: alarms, calendar events and lists
- 🚫 **Honest "unsupported" answers**: commands outside these three kinds get `"unsupported"` instead of a guess
- ❓ **No invented details**: missing details (for example no time given) stay empty and the user is asked
- ✏️ **User review**: the user can check and edit the record before it is saved
- 📴 **Offline and private**: after setup, nothing leaves the laptop

## 🏗️ Planned Architecture

| Stage | Purpose | Tool (backup) |
|-------|---------|---------------|
| 1. Input | Voice or typed text | Streamlit app (Gradio) |
| 2. Speech to text | Transcribe Telugu speech | Shruti Telugu, ready-made, not trained (Whisper-small Telugu) |
| 3. Text model | Turn the command into JSON | Fine-tuned Gemma 4 E2B (Qwen3.5 2B or 4B) |
| 4. Checks | Validate the JSON, turn "repu" into a date | Plain Python |
| 5. Review | User confirms or edits the record | Streamlit app |
| 6. Storage | Save records on the laptop | Local file |

## 🧠 Planned Training Approach

1. **Base model**: Gemma 4 E2B, a small open-weight model
2. **Data**: the Telugu (te-IN) part of Amazon's MASSIVE dataset, keeping only alarm, calendar and list commands, plus extra examples in English letters and mixed Telugu-English
3. **Fine-tuning**: QLoRA with Unsloth on a free Kaggle GPU (Google Colab as backup). Only the text model is trained.
4. **Running locally**: convert to a 4-bit GGUF file and run it with `llama.cpp` on the CPU, also testing the Vulkan backend on Intel Iris Xe
5. **Fair testing**: final test data (MASSIVE test split and held-out friends' messages) is never used for training or tuning

## 📊 Results

_To be measured._ Three versions will be compared: the untrained model, version 1 (trained on Telugu script) and version 2 (also trained on English-letter and mixed text).

| Measure | Untrained | v1 | v2 |
|---|---|---|---|
| Correct action (intent) | TBM | TBM | TBM |
| Correct details (per field) | TBM | TBM | TBM |
| Invented values in fields that should be empty | TBM | TBM | TBM |

Each will be reported separately for: MASSIVE Telugu-script test data, typed messages from friends, and voice clips from friends.

Also to be measured: speech word error rate, peak RAM, seconds per command, and a demo with Wi-Fi turned off.

**Known limitation:** the training data labels ప్రతి (every) with a weekday in three different ways, so the model can drop the repeat. The app warns and asks. Details: [docs/v2_data_plan.md](docs/v2_data_plan.md#known-issues-kept-on-purpose).

Test laptop: Windows, Intel i5-1155G7, 12 GB RAM, Intel Iris Xe graphics, no NVIDIA GPU.

## 🛠️ Tech Stack

- **Language**: Python
- **Training**: Unsloth, Hugging Face Transformers, PEFT, Datasets (on Kaggle)
- **Inference**: llama.cpp (4-bit GGUF)
- **Speech**: Shruti Telugu (backup: Whisper-small Telugu)
- **App**: Streamlit

## 📁 Project Structure

```text
vernacular-privacy-first-ai/
├── data/
│   ├── raw/          # downloaded MASSIVE files (not committed)
│   ├── processed/    # filtered alarm, calendar and list data
│   └── friends/      # friends' voice clips and messages (private, not committed)
├── models/           # model files (not committed)
├── notebooks/        # Kaggle training notebooks
├── scripts/          # one-off scripts, e.g. downloading data
├── src/              # app, speech, text model and checks code
├── results/          # scores and charts
├── tests/
├── requirements.txt
└── README.md
```

## 🚀 Getting Started

_Setup instructions will be completed as the project is built._

```powershell
git clone https://github.com/pavanmanibhargava/vernacular-privacy-first-ai.git
cd vernacular-privacy-first-ai
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 🗺️ Roadmap

- [ ] Download MASSIVE Telugu; run the untrained model and the speech model on the laptop
- [ ] Filter to alarm, calendar and list commands; fix the JSON format
- [ ] Write scoring code; score the untrained model
- [ ] Train and score version 1 (Telugu script)
- [ ] Collect and label friends' voice clips and messages (with their permission)
- [ ] Add English-letter and mixed data; train and score version 2
- [ ] Run v2 on the laptop; measure memory and speed; connect voice
- [ ] Build the app with an edit button; run the final tests once
- [ ] Charts, results and a Wi-Fi-off demo video

## 🙏 Acknowledgements

This project uses the **MASSIVE** dataset by Amazon (FitzGerald et al., 2022), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Source: [github.com/alexa/massive](https://github.com/alexa/massive). The files in `data/processed/` are modified: filtered to te-IN alarm, calendar and list commands plus a sample of other commands, and converted to this project's format (see [docs/schema.md](docs/schema.md)).

## 📄 License

The code in this project is licensed under the MIT License. See [LICENSE](LICENSE) for details. Datasets and models keep their own licences.

## 👤 Author

**Daddanala Pavan Mani Bhargava**
B.Tech CSE, KL University
GitHub: [@pavanmanibhargava](https://github.com/pavanmanibhargava)
