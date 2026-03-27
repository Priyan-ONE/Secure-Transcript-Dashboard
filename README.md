# 🎓 Secure Transcript Dashboard — Privacy-First Academic Data Pipeline

> An automated, multi-tenant data privacy pipeline that ingests academic PDFs, uses Vision AI for OCR, and applies State-of-the-Art Transformer-based Zero-Shot NER (GLiNER) backed by Presidio to redact PII while perfectly preserving academic data integrity.

---

## 📌 Project Overview

Handling student academic records demands the highest level of data responsibility. This tool automates the full pipeline — from raw PDF ingestion to anonymized, audit-ready transcripts — and surfaces them in an interactive dashboard designed for both engineers and stakeholders.

**Key capabilities:**
- 📄 Ingests academic transcript PDFs for multiple universities in a single batch run
- 🧠 Uses **Google Gemini 2.5 Flash Vision AI** for OCR on scanned/image-based PDFs
- 🤖 Applies **GLiNER (Zero-Shot NER)** for highly accurate, context-aware AI redaction, with Presidio acting as a safety net
- 📊 Renders an interactive dashboard for reviewing masked vs. raw transcripts side-by-side
- ⬇️ Supports one-click download of the masked output for compliance workflows

---

## 🏛️ Anonymization Architecture

The pipeline utilizes a bleeding-edge dual-layer AI strategy moving far beyond traditional regex patterns:

```
PDF → [OCR: pdfplumber / Gemini] → Raw Text → [Layer 1: GLiNER Transformer] → [Layer 2: Presidio Safety Net] → ✅ Masked Text
```

### Layer 1: GLiNER (Generalist and Lightweight NER)
Instead of rigidly coding regex rules that break when universities format IDs differently, the pipeline leverages **GLiNER** (`urchade/gliner_medium-v2.1`), a bidirectional transformer. We prompt it dynamically to zero-shot discover:
- `student name` → `<PERSON>`
- `student id` → `<STUDENT_ID>`
- `home address` → `<STREET_ADDRESS>`
- `phone number` → `<PHONE_NUMBER>`
- `email` → `<EMAIL_ADDRESS>`

### Layer 2: Presidio NLP (Safety Net)
The partially masked text is then passed through **Microsoft Presidio** to act as a fallback safety net. It looks for universal formats that don't require complex context, such as `DATE_TIME` or leftover partial `LOCATION`s.

All detected entities are replaced with bracketed tags so the structural integrity of the transcript is perfectly preserved for standard academic review.

---

## 🛠️ Tech Stack

| Component | Technology |
|---|---|
| **Dashboard UI** | [Streamlit](https://streamlit.io/) |
| **Vision AI / OCR** | [Google Gemini 2.5 Flash](https://ai.google.dev/) |
| **Zero-Shot AI Redaction** | [GLiNER Transformers](https://github.com/urchade/GLiNER) |
| **Safety Net Anonymization** | [Microsoft Presidio](https://microsoft.github.io/presidio/) |
| **Native PDF Text Extraction** | [pdfplumber](https://github.com/jsvine/pdfplumber) |
| **Environment Management** | `python-dotenv` |

---

## ✨ Features

- **Multi-University Batch Processing** — Automatically discovers all university subdirectories and processes every PDF transcript found, creating isolated output folders per institution.
- **Gemini Vision AI Fallback** — If `pdfplumber` finds no native text (scanned/image PDF), the file is automatically uploaded to the Gemini Files API for OCR extraction.
- **Transformer-Powered PII Redaction** — Uses GLiNER's zero-shot model architecture to seamlessly extract PII regardless of university schema-mutations and layout differences.
- **Interactive Diff Checker** — Side-by-side comparison of raw and masked transcripts in the browser, with PII tags highlighted in red for instant visual auditing.
- **Academic Data Table** — Renders structured course/grade data per term. The student name is always shown as `<REDACTED>`.
- **Masked Data Download** — One-click export of the anonymized `.txt` for compliance workflows.

---

## 📁 Expected Directory Structure

```
Cleint_Nova/
└── Nova Southeastern University/       # One folder per university
    ├── Transcripts/                    # INPUT: Raw PDF transcripts go here
    │   └── Univ_5.pdf
    ├── Jsons/                          # (Optional) Structured JSON data for dashboard display
    │   └── Univ_5.json.txt
    ├── Raw_Transcripts/                # OUTPUT (auto-created): OCR text before masking
    │   └── Univ_5_raw.txt
    └── Masked_Transcripts/             # OUTPUT (auto-created): Anonymized text
        └── Univ_5_masked.txt
```

> ⚠️ The `Transcripts/` directory must be populated with PDFs before running the pipeline.

---

## 🚀 Getting Started

### Prerequisites

- Python 3.9+
- A valid **Google Gemini API Key** (required only for image/scanned PDFs)

### 1. Clone the Repository

```bash
git clone https://github.com/your-username/Transcript_Dashboard_POC.git
cd Transcript_Dashboard_POC
```

### 2. Create and Activate a Virtual Environment

```bash
# Create the environment
python -m venv .venv

# Activate on Windows
.venv\Scripts\activate

# Activate on macOS/Linux
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install streamlit pdfplumber pandas python-dotenv presidio-analyzer presidio-anonymizer google-genai spacy gliner

# Download the required spaCy English model for Presidio's NLP engine
python -m spacy download en_core_web_lg
```

### 4. Configure Your Environment Variables

Create a `.env` file in the project root:

```env
GEMINI_API_KEY=your_google_gemini_api_key_here
```

> 🔑 Get your free API key at [https://aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey)

### 5. Add Your Data

Place your PDF transcripts in the correct subdirectory as described in the [Directory Structure](#-expected-directory-structure) section above.

### 6. Run the Batch Masking Pipeline

```bash
python mask_pii.py
```

**Example terminal output:**
```
Starting Multi-Tenant Batch Processing in: Cleint_Nova
======================================================================
Processing University: Nova Southeastern University
======================================================================

============================================================
Processing: Univ_5.pdf
  -> Raw text saved: .../Raw_Transcripts/Univ_5_raw.txt
  [Layer 1] Running GLiNER zero-shot NER...
  [Layer 2] Running Presidio safety net...
  ✓ Done: Univ_5.pdf -> Univ_5_masked.txt

All masking complete across all universities.
```

### 7. Launch the Dashboard

```bash
streamlit run dashboard.py
```

The dashboard will open automatically in your browser at `http://localhost:8501`.

---

## 🖥️ Dashboard Walkthrough

| Tab | Description |
|---|---|
| **📄 Transcript Viewer** | Displays masked and raw text in nested tabs. Includes one-click download of the anonymized output. |
| **🔍 Diff Checker** | Side-by-side raw vs. masked comparison in monospace font. All `<PII_TAG>` tokens are highlighted in red. |
| **📊 Academic Data** | Parses and renders course/grade JSON data into styled tables grouped by term. Student name is always `<REDACTED>`. |

---

## 🔐 Security & Privacy Notes

- **No PII is stored or transmitted by the dashboard.** It reads from local `.txt` files only.
- The Gemini API call uploads the **raw PDF** to Google's Files API for OCR. Files are not retained after processing per Google's data policy.
- The **GLiNER Transformer Model** runs purely locally and does not transmit data back to external servers.
- The `.env` file containing your `GEMINI_API_KEY` is listed in `.gitignore` and **must never be committed to version control.**

### Recommended `.gitignore` entries

```gitignore
.env
.venv/
__pycache__/
*.pyc
Cleint_Nova/      # Never commit raw or masked transcript data
*.pdf
*.json.txt
```

---

## 📄 License

This project is a Proof of Concept (POC) developed for internal research and evaluation purposes.

---

*Built with 🔒 privacy-first principles.*
