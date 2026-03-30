# 🎓 Secure Transcript Dashboard — Privacy-First Academic Data Pipeline

> A production-grade, multi-layer transcript anonymization pipeline that ingests academic PDFs, applies AI-powered OCR, heuristic text cleaning, Gemini-based structured enrichment, and a global entity consistency layer before redacting PII with GLiNER + Presidio — all surfaced in an interactive Streamlit dashboard.

---

## 📌 Project Overview

Handling student academic records demands the highest level of data responsibility. This tool automates the full pipeline — from raw PDF ingestion to anonymized, audit-ready transcripts — and surfaces them in an interactive dashboard designed for both engineers and stakeholders.

**Key capabilities:**
- 📄 Batch-processes academic transcript PDFs across multiple universities
- 🧹 Heuristic text cleaner preserves academic table structure while removing OCR noise
- 🧠 **Gemini 1.5 Flash** for Vision OCR (scanned PDFs) + structured JSON enrichment
- 🤖 **GLiNER (Zero-Shot NER)** + **Microsoft Presidio** for dual-layer PII redaction
- 🔗 **Global Entity Consistency Layer** — normalizes and groups PII variants before masking
- ⚡ **Live Process tab** — upload a single PDF + JSON and run the full pipeline on demand
- 📊 Interactive dashboard with side-by-side diff, academic data tables, and download buttons

---

## 🏛️ Pipeline Architecture

```
PDF
 │
 ▼
[Step 1] OCR Layer
   pdfplumber (native) → Gemini Vision (scanned/image fallback)
 │
 ▼
[Step 2] Text Cleaner  (text_cleaner.py)
   · Normalize, deduplicate headers/footers
   · Context-aware line classification (COURSE_CODE, ADDRESS, KEY_VALUE, …)
   · Scoring-based merging with hard safety guards (max 2 lines, no cross-KV merges)
 │
 ▼
[Step 3] Structured Enrichment  (structured_enricher.py)
   · Gemini fills missing/noisy fields in existing JSON
   · Deterministic-first: only overwrites if field is empty or contains OCR noise
   · Field-level validation (student_id must be alphanumeric, GPA must be numeric)
 │
 ▼
[Step 4] GLiNER Zero-Shot NER  (mask_pii.py)
   · Labels: student name, student id, home address, phone number
   · Chunked text to bypass 384-token model limit
   · Entity length guards + protected-word filter (university, nova, florida, …)
 │
 ▼
[Step 5] Global Entity Consistency Layer  (entity_consistency.py)
   · Normalizes name variants: "Li, Haoxi" → "haoxi li" == "Haoxi Li"
   · OCR noise correction: "NO2262358" → "N02262358" (O→0 fix)
   · Word-boundary subset grouping PERSON only (prevents "Ann"/"Anna" merge)
   · Deterministic numbered tags: <PERSON_1>, <ID_2>, <ADDRESS_1>, …
 │
 ▼
[Step 6] Presidio Safety Net  (mask_pii.py)
   · Catches PERSON, EMAIL_ADDRESS, PHONE_NUMBER, DATE_TIME
   · Custom deny recognizer blocks course codes (7-digit), GPA decimals, grade ranges
   · Score threshold 0.45 (reduces false positives vs default 0.35)
   · Post-masking cleanup: strips <ID_N>-Name and <ID_N> Name artifacts
 │
 ▼
✅ Anonymized Transcript  (_masked.txt)
```

---

## 🛠️ Tech Stack

| Component | Technology |
|---|---|
| **Dashboard UI** | [Streamlit](https://streamlit.io/) |
| **Vision AI / OCR** | [Google Gemini 1.5 Flash](https://ai.google.dev/) |
| **Structured Enrichment** | [Google Gemini 1.5 Flash](https://ai.google.dev/) |
| **Zero-Shot NER** | [GLiNER `urchade/gliner_medium-v2.1`](https://github.com/urchade/GLiNER) |
| **Safety Net Anonymization** | [Microsoft Presidio](https://microsoft.github.io/presidio/) |
| **Native PDF Extraction** | [pdfplumber](https://github.com/jsvine/pdfplumber) |
| **Environment Management** | `python-dotenv` |

---

## ✨ Features

- **Multi-University Batch Processing** — Discovers all university subdirectories and processes every PDF, creating isolated output folders per institution.
- **Heuristic Text Cleaner** — Removes repeating headers/footers, normalizes OCR noise, and safely merges broken lines without corrupting course tables.
- **Gemini Enrichment** — Fills missing student/institution fields in existing JSON, with deterministic guardrails (never overwrites good data with AI output).
- **Global Entity Consistency** — All variants of a name/address/ID across the document collapse to one canonical tag (`<PERSON_1>`), preventing partial leakage.
- **Academic Structure Preservation** — Course codes, GPA values, grade scales, and credit tables are never touched by the masking layers.
- **⚡ Live Process Tab** — Upload a single PDF + optional JSON in the dashboard and run the full pipeline instantly, without affecting batch-processed transcripts.
- **Diff Checker** — Side-by-side raw vs. masked view with PII tags highlighted in red.
- **Academic Data Table** — Course/grade data rendered per term from enriched JSON. Student name always shown as `<REDACTED>`.

---

## 📁 Directory Structure

```
Cleint_Nova/
└── Nova Southeastern University/        # One folder per university
    ├── Transcripts/                     # INPUT: Raw PDF transcripts
    │   └── Univ_1.pdf
    ├── Jsons/                           # Structured JSON (pre-existing or enriched)
    │   ├── Univ_1.json.txt              # Original structured JSON
    │   └── Univ_1_enriched.json         # Gemini-enriched JSON (auto-generated)
    ├── Raw_Transcripts/                 # OUTPUT: OCR text before masking
    │   └── Univ_1_raw.txt
    └── Masked_Transcripts/              # OUTPUT: Anonymized text
        └── Univ_1_masked.txt
```

> ⚠️ The `Transcripts/` directory must be populated with PDFs before running `mask_pii.py`.

---

## 🚀 Getting Started

### Prerequisites

- Python 3.9+
- A valid **Google Gemini API Key** (required for scanned PDFs and JSON enrichment; not needed for native digital PDFs)

### 1. Clone the Repository

```bash
git clone https://github.com/your-username/Transcript_Dashboard_POC.git
cd Transcript_Dashboard_POC
```

### 2. Create and Activate a Virtual Environment

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install streamlit pdfplumber pandas python-dotenv \
    presidio-analyzer presidio-anonymizer \
    google-genai spacy gliner

# Required spaCy model for Presidio
python -m spacy download en_core_web_lg
```

### 4. Configure Environment Variables

Create a `.env` file in the project root:

```env
GEMINI_API_KEY=your_google_gemini_api_key_here
```

> 🔑 Get your free API key at [https://aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey)

### 5. Add Your Transcripts

Place PDF transcripts in `Cleint_Nova/<University Name>/Transcripts/`.

### 6. Run the Batch Pipeline

```bash
python mask_pii.py
```

**Example output:**
```
Starting Multi-Tenant Batch Processing in: Cleint_Nova
======================================================================
Processing University: Nova Southeastern University
  Processing: Univ_1.pdf
    -> Raw text saved: .../Raw_Transcripts/Univ_1_raw.txt
    [Clean] text_cleaner applied
    [Enrich] Gemini enrichment complete
    [GLiNER] 12 entities detected
    [Consistency] 3 entity groups built
    [Presidio] Safety net applied
    ✓ Done: Univ_1.pdf -> Univ_1_masked.txt
All masking complete.
```

### 7. Launch the Dashboard

```bash
streamlit run dashboard.py
```

Opens at `http://localhost:8501`.

---

## 🖥️ Dashboard Tabs

| Tab | Description |
|---|---|
| **📄 Transcript Viewer** | Nested tabs for Masked and Raw text. One-click download of anonymized output. |
| **🔍 Diff Checker** | Side-by-side monospace comparison. All `<PII_TAG>` tokens highlighted in red. |
| **📊 Academic Data** | Structured course/grade tables per term. Prefers `_enriched.json` if available. Student name always `<REDACTED>`. |
| **⚡ Live Process** | Upload a single PDF (+ optional JSON), run the full pipeline on-demand, download results. No batch files are touched. |

---

## 🔐 Security & Privacy Notes

- **No PII is stored or transmitted by the dashboard.** It reads from local `.txt` files only.
- Gemini API uploads the raw PDF for OCR; files are not retained after processing per Google's data policy.
- **GLiNER runs entirely locally.** No transcript data is sent to external servers.
- The `.env` file is listed in `.gitignore` and **must never be committed.**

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

Proof of Concept developed for internal research and evaluation purposes.

---

*Built with 🔒 privacy-first principles.*
