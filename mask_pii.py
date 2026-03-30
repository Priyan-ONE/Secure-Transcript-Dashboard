import os
import time
import pdfplumber
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
from dotenv import load_dotenv
from google import genai
from presidio_analyzer import AnalyzerEngine, PatternRecognizer, Pattern
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig
from gliner import GLiNER
from text_cleaner import clean_transcript_text

# Load environment variables
load_dotenv()

# Initialize Google Gemini
api_key = os.environ.get("GEMINI_API_KEY")
gemini_client = None
if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE":
    print("WARNING: Valid GEMINI_API_KEY not found in .env. OCR will fail.")
else:
    gemini_client = genai.Client(api_key=api_key)

# Initialize AI Models
print("Loading GLiNER Model...")
gliner_model = GLiNER.from_pretrained("urchade/gliner_medium-v2.1")

print("Loading Presidio Analyzer...")
analyzer = AnalyzerEngine()
anonymizer = AnonymizerEngine()

# ============================================================
# Custom deny recognizer to protect academic numeric patterns
# from being flagged as PHONE_NUMBER by Presidio's NLP model.
#
# Blocked patterns:
#   - 7-digit course codes (e.g. 1002381, 0701320)
#   - GPA values          (e.g. 2.9110, 3.55)
#   - Grade scale ranges  (e.g. 90 - 100, 0-64)
#   - Florida student IDs start with a fixed pattern we want to keep
# ============================================================
academic_deny_pattern = PatternRecognizer(
    supported_entity="PHONE_NUMBER",
    deny_list=[],
    patterns=[
        # 7-digit standalone course codes
        Pattern("COURSE_CODE", r"\b\d{7}\b", 0.01),
        # GPA / decimal ratios (e.g. 2.9110, 3.55, 4.0000)
        Pattern("GPA_VALUE", r"\b\d\.\d{2,4}\b", 0.01),
        # Grade scale ranges: "90 - 100", "0-64"
        Pattern("GRADE_RANGE", r"\b\d{1,3}\s*[-–]\s*\d{1,3}\b", 0.01),
    ]
)
analyzer.registry.add_recognizer(academic_deny_pattern)

# Paths
client_dir = r"c:\Users\Priyanshu\OneDrive\Desktop\Transcript_Dashboard_POC\Cleint_Nova"

# Define the PII entities for Presidio (Safety Net)
# NOTE: LOCATION excluded — Presidio over-masks university names/cities.
# NOTE: EMAIL_ADDRESS excluded from Presidio here — GLiNER was miss-tagging
#       CEEB school codes as 'email'. Real emails are caught by Presidio
#       but we re-add it with a HIGHER threshold to reduce false positives.
entities_to_mask = ["PERSON", "PHONE_NUMBER", "DATE_TIME", "EMAIL_ADDRESS"]

# Operator configuration for Presidio output tags  
operators = {
    "PERSON":         OperatorConfig("replace", {"new_value": "<PERSON>"}),
    "EMAIL_ADDRESS":  OperatorConfig("replace", {"new_value": "<EMAIL_ADDRESS>"}),
    "PHONE_NUMBER":   OperatorConfig("replace", {"new_value": "<PHONE_NUMBER>"}),
    "DATE_TIME":      OperatorConfig("replace", {"new_value": "<DATE_TIME>"}),
}

# ===========================================================================
# GLiNER Zero-Shot NLP Masking
# ===========================================================================

def chunk_text(text: str, max_words: int = 250) -> list:
    """
    Split text into chunks of lines, preventing semantic truncation inside addresses
    and key-value pairs (which are already on single lines due to text_cleaner).
    """
    lines = text.split('\n')
    chunks = []
    current_chunk = []
    current_length = 0
    
    for line in lines:
        line_words = len(line.split())
        
        # Flush if adding the new line exceeds the soft margin
        if current_length + line_words > max_words and current_chunk:
            chunks.append('\n'.join(current_chunk))
            current_chunk = []
            current_length = 0
            
        current_chunk.append(line)
        current_length += line_words
        
        # Natural break points
        is_break = (not line.strip()) or (line.isupper() and len(line) > 10)
        
        # If we hit a natural break and the chunk is a decent size, flush early
        if is_break and current_length > 100:
            chunks.append('\n'.join(current_chunk))
            current_chunk = []
            current_length = 0
            
    if current_chunk:
        chunks.append('\n'.join(current_chunk))
        
    return chunks

def apply_gliner_masking(text: str) -> str:
    """
    Apply GLiNER zero-shot NER to detect domain-specific PII.
    NOTE: 'email' intentionally excluded from GLiNER labels — GLiNER mis-tags
    CEEB school codes and numeric IDs as email. Presidio handles real emails.
    """
    labels = ['student name', 'student id', 'home address', 'phone number']
    
    chunks = chunk_text(text, max_words=250)
    
    unique_entities = {}
    
    # Words that must never be removed even if detected inside an entity
    PROTECTED_WORDS = {
        "nova", "southeastern", "university", "college", "school",
        "florida", "institute", "campus", "foundation"
    }
    
    # Maximum reasonable entity lengths by label (chars)
    MAX_ENTITY_LEN = {
        "student id":   25,   # IDs are short — "N01982113" is 9 chars
        "student name": 60,   
        "home address": 120,
        "phone number": 20,
    }
    
    # Collect entities from all chunks
    for chunk in chunks:
        chunk_entities = gliner_model.predict_entities(chunk, labels)
        for entity in chunk_entities:
            val = entity["text"].strip()
            label = entity["label"]
            
            # Guard: skip empty or single-char
            if not val or len(val) <= 1:
                continue
            
            # Guard: skip over-long entities (line-merge absorption artifact)
            max_len = MAX_ENTITY_LEN.get(label, 80)
            if len(val) > max_len:
                continue
            
            # Guard: skip if the entity text contains a protected institution word
            val_lower = val.lower()
            if any(pw in val_lower.split() for pw in PROTECTED_WORDS):
                continue
            
            if val not in unique_entities:
                unique_entities[val] = label

    masked_text = text
    
    from entity_consistency import build_entity_consistency_map, apply_consistent_replacements
    import json
    
    # 1. Synthesize explicit replacement mapping
    replacement_map, tracking_log = build_entity_consistency_map(unique_entities)
    
    # 2. Log safe canonical mapping groupings
    print(f"  [Consistency] Group tracking map: {json.dumps(tracking_log, indent=2)}")
    
    # 3. Secure \b Regex Descending Length Tag Replacement
    masked_text = apply_consistent_replacements(text, replacement_map)
            
    return masked_text


# ===========================================================================
# Presidio NLP Masking (Safety Net)
# ===========================================================================

def apply_presidio_masking(text: str) -> str:
    """
    Passes text through Presidio as a safety net to catch standard entities
    like DATE_TIME that GLiNER might miss or wasn't explicitly prompted for.
    """
    analyzer_results = analyzer.analyze(
        text=text,
        entities=entities_to_mask,
        language="en",
        score_threshold=0.45,   # Raise from default 0.35 to reduce PHONE_NUMBER false positives
    )
    anonymized_result = anonymizer.anonymize(
        text=text,
        analyzer_results=analyzer_results,
        operators=operators
    )
    return anonymized_result.text


# ===========================================================================
# Main Processing Pipeline
# ===========================================================================

def process_pdfs(transcripts_dir, raw_transcripts_dir, masked_transcripts_dir):
    for filename in os.listdir(transcripts_dir):
        if not filename.lower().endswith(".pdf"):
            continue

        pdf_path = os.path.join(transcripts_dir, filename)
        base_filename = os.path.splitext(filename)[0]  # e.g., "Univ_1"

        print(f"\n{'='*60}")
        print(f"Processing: {filename}")

        # --- OCR: Extract Raw Text ---
        extracted_text = ""
        try:
            with pdfplumber.open(pdf_path) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        extracted_text += page_text + "\n"
        except Exception as e:
            print(f"  Error reading {filename} natively: {e}")

        if not extracted_text.strip():
            print(f"  No native text found, sending to Google Gemini OCR...")
            if not gemini_client:
                print("  Skipping: GEMINI_API_KEY not initialized.")
                continue
            try:
                print(f"  -> Uploading {filename} to Gemini...")
                uploaded_file = gemini_client.files.upload(file=pdf_path)

                print(f"  -> Waiting for Google to process the file...")
                while uploaded_file.state.name == "PROCESSING":
                    time.sleep(2)
                    uploaded_file = gemini_client.files.get(name=uploaded_file.name)

                if uploaded_file.state.name == "FAILED":
                    print(f"  -> Gemini processing FAILED for {filename}.")
                    continue

                print(f"  -> Extracting text via Gemini Vision...")
                prompt = (
                    "Analyze this academic transcript and extract all of the text exactly as it appears. "
                    "Ensure formatting, grades, names, dates, and courses are perfectly preserved. "
                    "Do not add any conversational filler or explanations."
                )
                response = gemini_client.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=[uploaded_file, prompt]
                )
                extracted_text = response.text

            except Exception as e:
                print(f"  Gemini API failed for {filename}: {e}")
                continue

        if not extracted_text.strip():
            print(f"  Could not extract any text from {filename}. Skipping.")
            continue

        # Save the raw text before any masking
        raw_filepath = os.path.join(raw_transcripts_dir, f"{base_filename}_raw.txt")
        with open(raw_filepath, "w", encoding="utf-8") as f:
            f.write(extracted_text)
        print(f"  -> Raw text saved: {raw_filepath}")

        # --- Text Preprocessing ---
        print(f"  [Preprocessing] Cleaning raw OCR text...")
        cleaned_text = clean_transcript_text(extracted_text)
        
        # Save the cleaned text for debugging
        cleaned_filepath = os.path.join(raw_transcripts_dir, f"{base_filename}_cleaned.txt")
        with open(cleaned_filepath, "w", encoding="utf-8") as f:
            f.write(cleaned_text)
        print(f"  -> Cleaned text saved: {cleaned_filepath}")

        # --- Data Enrichment Layer (Phase 2) ---
        uni_path = os.path.dirname(transcripts_dir)
        json_path = os.path.join(uni_path, "Jsons", f"{base_filename}.json.txt")
        
        if os.path.exists(json_path):
            try:
                import json
                with open(json_path, 'r', encoding='utf-8') as jf:
                    existing_json = json.load(jf)
                    
                print(f"  [Preprocessing] Running LLM Enrichment Layer on structured JSON...")
                from structured_enricher import enrich_structured_data
                enriched_json = enrich_structured_data(cleaned_text, existing_json)
                
                enriched_out_path = os.path.join(uni_path, "Jsons", f"{base_filename}_enriched.json")
                with open(enriched_out_path, 'w', encoding='utf-8') as ef:
                    json.dump(enriched_json, ef, indent=4)
                print(f"  -> Enriched JSON saved: {enriched_out_path}")
            except Exception as e:
                print(f"  [Enrichment Error] Failed to enrich JSON for {base_filename}: {e}")
        else:
            print(f"  [Enrichment] No JSON found at {json_path}. Skipping.")

        # --- GLiNER NLP Masking ---
        print(f"  [Layer 1] Running GLiNER zero-shot NER...")
        gliner_masked_text = apply_gliner_masking(cleaned_text)

        # --- Presidio NLP Masking (Safety Net) ---
        print(f"  [Layer 2] Running Presidio safety net...")
        final_masked_text = apply_presidio_masking(gliner_masked_text)

        # --- Post-masking artifact cleanup ---
        # Fix hyphenated and space-separated OCR ID artifacts: e.g. <STUDENT_ID>-Jones or <STUDENT_ID> Jones
        import re as _re
        final_masked_text = _re.sub(r'(<(?:STUDENT_ID|ID_\d+)>)-\b[A-Za-z]+\b', r'\1', final_masked_text)
        final_masked_text = _re.sub(r'(<(?:STUDENT_ID|ID_\d+)>)\s+[A-Za-z]{2,}', r'\1', final_masked_text)

        # Save the final masked output
        masked_filepath = os.path.join(masked_transcripts_dir, f"{base_filename}_masked.txt")
        with open(masked_filepath, "w", encoding="utf-8") as f:
            f.write(final_masked_text)

        print(f"  ✓ Done: {filename} -> {base_filename}_masked.txt")


if __name__ == "__main__":
    def process_client_directory():
        if not os.path.exists(client_dir):
            print(f"Client directory not found: {client_dir}")
            return

        print(f"Starting Multi-Tenant Batch Processing in: {client_dir}")

        for uni_folder in os.listdir(client_dir):
            uni_path = os.path.join(client_dir, uni_folder)
            if not os.path.isdir(uni_path):
                continue

            transcripts_dir = os.path.join(uni_path, "Transcripts")
            if not os.path.exists(transcripts_dir):
                continue

            masked_transcripts_dir = os.path.join(uni_path, "Masked_Transcripts")
            raw_transcripts_dir = os.path.join(uni_path, "Raw_Transcripts")

            # Create output directories if they don't exist
            os.makedirs(masked_transcripts_dir, exist_ok=True)
            os.makedirs(raw_transcripts_dir, exist_ok=True)

            print(f"\n{'='*70}")
            print(f"Processing University: {uni_folder}")
            print(f"{'='*70}")

            process_pdfs(transcripts_dir, raw_transcripts_dir, masked_transcripts_dir)

    process_client_directory()
    print("\nAll masking complete across all universities.")
