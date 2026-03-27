# 🎓 Secure Transcript Dashboard — Privacy-First Academic Data Pipeline

> An automated, multi-tenant data privacy pipeline that ingests academic PDFs, uses Vision AI for OCR, and applies a 2-layer anonymization architecture to redact PII while perfectly preserving academic data integrity.

---

## 📌 Project Overview

Handling student academic records demands the highest level of data responsibility. This tool automates the full pipeline — from raw PDF ingestion to anonymized, audit-ready transcripts — and surfaces them in an interactive dashboard designed for both engineers and stakeholders.

**Key capabilities:**
- 📄 Ingests academic transcript PDFs for multiple universities in a single batch run
- 🧠 Uses **Google Gemini 2.5 Flash Vision AI** for OCR on scanned/image-based PDFs
- 🔒 Applies a novel **"Swiss Cheese" 2-Layer PII anonymization architecture**
- 📊 Renders a clean, interactive dashboard for reviewing masked vs. raw transcripts side-by-side
- ⬇️ Supports one-click download of the masked output for compliance workflows

---

## 🏛️ The "Swiss Cheese" Anonymization Architecture

No single anonymization layer is perfect — every approach has holes. This pipeline stacks two complementary layers so the gaps of one are covered by the other.

### Layer 1 — Deterministic JSON-Backed Sniper

The first layer acts as a precision sniper. Before any NLP runs, it parses the structured `.json.txt` data file (already extracted for academic processing) to definitively identify:

| PII Type | Source Key(s) in JSON |
|---|---|
| Full Student Name | `student name`, `candidatename`, `fullname` |
| Student ID / NID | `nid`, `student_id`, `usf_id`, `student no` |
| Mailing Address | `mailing_address`, `address`, `home_address` |

These values are replaced with their respective `<PERSON>`, `<STUDENT_ID>`, `<STREET_ADDRESS>` tags using **exact string replacement** — zero false negatives for known values. The lookup logic is **case-insensitive and schema-drift resistant**, using cascading key fallbacks to handle variations across university data formats.

### Layer 2 — Presidio Probabilistic Dragnet

The partially-masked output from Layer 1 is then passed through **Microsoft Presidio**, an industry-standard NLP-powered anonymization engine, augmented with four custom regex recognizers tuned specifically for academic transcripts:

| Recognizer | Pattern Target | Example |
|---|---|---|
| `STUDENT_ID` | `[A-Z]\d{8}` format | `N12345678` |
| `STREET_ADDRESS` | Civic number + street suffix | `123 Elm Drive` |
| `LOCATION` | City, State ZIP | `Tampa, FL 33620` |
| `PERSON` | "Record of: `<Name>`" lookbehind | `Record of: Jane Doe` |

This layer acts as a probabilistic **dragnet**, catching anything Layer 1 couldn't definitively target: dates of birth, email addresses, phone numbers, and OCR-garbled name variants.

### Why Two Layers?

```
PDF → [OCR] → Raw Text → [Layer 1: JSON Sniper] → [Layer 2: Presidio Dragnet] → ✅ Masked Text
                                  ↑                           ↑
                          Deterministic,                Probabilistic,
                          High Precision               High Recall
```

Layer 1 eliminates false negatives on *known* PII. Layer 2 eliminates false negatives on *unknown* or *ambiguous* PII. Together, they form a highly resilient pipeline.

---

## 🛠️ Tech Stack

| Component | Technology |
|---|---|
| **Dashboard UI** | [Streamlit](https://streamlit.io/) |
| **Vision AI / OCR** | [Google Gemini 2.5 Flash](https://ai.google.dev/) |
| **PII Analysis & Anonymization** | [Microsoft Presidio](https://microsoft.github.io/presidio/) |
| **Native PDF Text Extraction** | [pdfplumber](https://github.com/jsvine/pdfplumber) |
| **Environment Management** | `python-dotenv` |
| **Data Display** | `pandas` |

---

## ✨ Features

- **Multi-University Batch Processing** — Automatically discovers all university subdirectories and processes every PDF transcript found, creating isolated output folders per institution.
- **Gemini Vision AI Fallback** — If `pdfplumber` finds no native text (scanned/image PDF), the file is automatically uploaded to the Gemini Files API for OCR extraction.
- **2-Layer Hybrid Anonymization** — Swiss Cheese architecture ensures high-precision, high-recall PII redaction.
- **Interactive Diff Checker** — Side-by-side comparison of the raw and masked transcripts in the browser, with PII tags highlighted in red for instant visual auditing.
- **Academic Data Table** — Renders the structured JSON academic record (courses, terms, grades, GPA) in a clean, styled table — the student name is always shown as `<REDACTED>`.
- **Masked Data Download** — One-click download button to export the anonymized `.txt` for compliance workflows.

---

## 📁 Expected Directory Structure

After running the batch pipeline, the project data directory should look like this:

```
Cleint_Nova/
└── Nova Southeastern University/       # One folder per university
    ├── Transcripts/                    # INPUT: Raw PDF transcripts go here
    │   └── Univ_5.pdf
    ├── Jsons/                          # INPUT: Structured JSON data files
    │   └── Univ_5.json.txt
    ├── Raw_Transcripts/                # OUTPUT (auto-created): OCR text before masking
    │   └── Univ_5_raw.txt
    └── Masked_Transcripts/             # OUTPUT (auto-created): Anonymized text
        └── Univ_5_masked.txt
```

> ⚠️ The `Transcripts/` and `Jsons/` directories must be populated manually before running the pipeline.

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
pip install streamlit pdfplumber pandas python-dotenv presidio-analyzer presidio-anonymizer google-genai spacy

# Download the required spaCy English model for Presidio's NLP engine
python -m spacy download en_core_web_lg
```

### 4. Configure Your Environment Variables

Create a `.env` file in the project root:

```bash
# On Windows
copy .env.example .env  # if example exists, else create it manually

# On macOS/Linux
cp .env.example .env
```

Open `.env` and set your key:

```env
GEMINI_API_KEY=your_google_gemini_api_key_here
```

> 🔑 Get your free API key at [https://aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey)

### 5. Add Your Data

Place your PDF transcripts and corresponding JSON files into the correct subdirectories as described in the [Directory Structure](#-expected-directory-structure) section above.

### 6. Run the Batch Masking Pipeline

This command processes all universities and all PDFs in a single run:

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
  [Layer 1] Loading PII from JSON: .../Jsons/Univ_5.json.txt
  -> [Layer 1] Replaced 'Jane Doe' -> <PERSON>
  -> [Layer 1] Replaced 'N00123456' -> <STUDENT_ID>
  [Layer 2] Running Presidio on partially-masked text...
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
| **📄 Transcript Viewer** | Displays the masked and raw text side-by-side in nested tabs. Supports one-click download of the anonymized output. |
| **🔍 Diff Checker** | Renders raw vs. masked transcripts in two columns using monospace font. All `<PII_TAG>` tokens are highlighted in red for instant visual review. |
| **📊 Academic Data** | Parses and renders the structured JSON academic record into styled HTML tables, grouped by term. GPA and program are shown at the top; the student name is always `<REDACTED>`. |

---

## 🔐 Security & Privacy Notes

- **No PII is stored or transmitted by the dashboard.** It reads from local `.txt` files only.
- The Gemini API call uploads the **raw PDF** to Google's Files API for OCR. Files are deleted after processing per Google's data retention policy.
- The `.env` file containing your `GEMINI_API_KEY` is listed in `.gitignore` and **must never be committed to version control.**

### Recommended `.gitignore` entries:

```gitignore
.env
.venv/
__pycache__/
*.pyc
Cleint_Nova/           # Never commit raw or masked transcript data
```

---

## 📄 License

This project is a Proof of Concept (POC) developed for internal research and evaluation purposes.

---

*Built with 🔒 privacy-first principles.*
