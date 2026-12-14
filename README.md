# Vernacular, Low-Bandwidth & Privacy-First Workflows

> Offline-capable small language models (3B–8B) fine-tuned for regional languages, code-mixed speech and messy real-world records, running on consumer laptops and edge devices with no cloud dependency.

![Status](https://img.shields.io/badge/status-in%20development-orange)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

---

## 📌 Problem

Most AI tools today assume English, fast internet and willingness to send data to a third-party cloud. That leaves out:

- **Rural health workers** who record patient notes in Telugu, Hindi or mixed "Hinglish/Tenglish"
- **Small businesses** that keep handwritten ledgers and voice notes, not clean databases
- **Privacy-sensitive users** (clinics, NGOs, government offices) who cannot share data with external APIs
- **Low-connectivity regions** where cloud API calls are slow, unreliable or too expensive

## 💡 Solution

A compact, open-source language model is **fine-tuned** on domain-specific, multilingual and structured-output data. It runs **locally** and turns messy input (voice notes, photos of handwritten forms, code-mixed text) into **predictable, structured records** (JSON), without internet access or recurring API costs.

```
 Voice note / Photo / Text  ──►  Local ASR / OCR  ──►  Fine-tuned SLM  ──►  Validated JSON record
   (regional language)           (on-device)          (3B–8B, quantized)     (saved locally)
```

## ✨ Key Features

- 🗣️ **Vernacular-first**: supports regional languages and code-mixed input
- 📴 **Offline**: runs fully on a laptop or edge device after setup
- 🔒 **Privacy-first**: no data leaves the device
- 🧾 **Structured output**: produces schema-validated JSON, not free-form text
- 💸 **Low cost**: no per-request cloud API fees
- ⚡ **Low latency**: quantized models (4-bit/8-bit) for fast CPU/GPU inference

## 🏗️ Architecture

| Stage | Purpose | Candidate tools |
|-------|---------|-----------------|
| 1. Input capture | Voice, image or text input | Simple CLI / Streamlit UI |
| 2. Speech-to-text | Transcribe regional speech | Whisper (small/medium), IndicWhisper |
| 3. OCR | Read handwritten/printed forms | Tesseract, PaddleOCR |
| 4. Language model | Extract fields into a schema | Fine-tuned Llama / Qwen / Gemma (3B–8B) |
| 5. Validation | Check output against schema | Pydantic / JSON Schema |
| 6. Storage | Save records locally | SQLite / CSV |

## 🧠 Model Training Approach

1. **Base model**: open-weight SLM in the 3B–8B range
2. **Dataset**: multilingual + code-mixed examples paired with target JSON outputs
3. **Fine-tuning**: parameter-efficient fine-tuning (LoRA / QLoRA) using Hugging Face `transformers` + `peft`
4. **Quantization**: convert to GGUF (4-bit/8-bit) for local inference via `llama.cpp` or Ollama
5. **Evaluation**: field-level accuracy, JSON validity rate, latency on CPU

## 🛠️ Tech Stack

- **Language**: Python 3.10+
- **ML**: PyTorch, Hugging Face Transformers, PEFT, Datasets
- **Inference**: llama.cpp / Ollama
- **Speech & OCR**: Whisper, Tesseract / PaddleOCR
- **Validation**: Pydantic
- **UI (optional)**: Streamlit

## 📁 Project Structure

```
vernacular-privacy-first-ai/
├── data/
│   ├── raw/              # original samples (not committed if sensitive)
│   └── processed/        # cleaned training data
├── notebooks/            # experiments and EDA
├── src/
│   ├── asr/              # speech-to-text
│   ├── ocr/              # image-to-text
│   ├── model/            # fine-tuning and inference
│   ├── schemas/          # output JSON schemas
│   └── app.py            # entry point
├── tests/
├── requirements.txt
├── .gitignore
├── LICENSE
└── README.md
```

## 🚀 Getting Started

```bash
# 1. Clone the repository
git clone https://github.com/pavanmanibhargava/vernacular-privacy-first-ai.git
cd vernacular-privacy-first-ai

# 2. Create a virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run the app (once implemented)
python src/app.py
```

## 🗺️ Roadmap

- [ ] Define target use case and output schema (e.g., patient visit record)
- [ ] Collect / create a small multilingual dataset
- [ ] Baseline: run a pre-trained SLM with prompting only
- [ ] Fine-tune with LoRA / QLoRA
- [ ] Add Whisper-based voice input
- [ ] Add OCR for handwritten forms
- [ ] Quantize and benchmark on a CPU-only laptop
- [ ] Build a simple offline UI
- [ ] Write evaluation report

## 📊 Results

_To be added after experiments: accuracy, JSON validity rate, latency and memory usage._

## 🌍 Impact

Brings reliable AI decision support to rural healthcare workers, local small businesses and privacy-sensitive communities that English-only cloud AI excludes, helping close the digital divide.

## 🤝 Contributing

Contributions, issues and suggestions are welcome. Please open an issue first to discuss what you'd like to change.

## 📄 License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.

## 👤 Author

**Daddanala Pavan Mani Bhargava**
B.Tech CSE, KL University
GitHub: [@pavanmanibhargava](https://github.com/pavanmanibhargava)
