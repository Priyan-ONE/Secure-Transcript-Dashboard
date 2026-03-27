import os
import json
import time
import pdfplumber
from dotenv import load_dotenv
from google import genai
from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig

# Load environment variables
load_dotenv()

# Initialize Google Gemini
api_key = os.environ.get("GEMINI_API_KEY")
gemini_client = None
if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE":
    print("WARNING: Valid GEMINI_API_KEY not found in .env. OCR will fail.")
else:
    gemini_client = genai.Client(api_key=api_key)

# Initialize Presidio Analyzer and Anonymizer
analyzer = AnalyzerEngine()
anonymizer = AnonymizerEngine()

# --- Custom Recognizers ---
# 1. Custom Student ID Recognizer
student_id_pattern = Pattern(
    name="student_id_pattern",
    regex=r"\b[A-Z]\d{8}\b",
    score=0.85
)
student_id_recognizer = PatternRecognizer(
    supported_entity="STUDENT_ID",
    patterns=[student_id_pattern],
    context=["Student No", "NO", "ID"]
)
analyzer.registry.add_recognizer(student_id_recognizer)

# 2. Custom Address Recognizer (Strict pattern avoiding academic jargon)
address_pattern = Pattern(
    name="address_pattern",
    regex=r"\b\d{1,5}\s+[A-Z][a-zA-Z\s]+\b(?:Ct|St|Ave|Blvd|Drive|Dr|Lane|Ln|Rd|Road)\b",
    score=0.95
)
address_recognizer = PatternRecognizer(
    supported_entity="STREET_ADDRESS",
    patterns=[address_pattern],
    context=["address", "street", "drive", "avenue", "court"]
)
analyzer.registry.add_recognizer(address_recognizer)

# 3. Custom Student Name Recognizer (via lookbehind on 'Record of:')
name_pattern = Pattern(
    name="record_of_name_pattern",
    regex=r"(?<=Record of:\s)[A-Z][a-zA-Z\s\-]+(?=\n|$)",
    score=0.95
)
name_recognizer = PatternRecognizer(
    supported_entity="PERSON",
    patterns=[name_pattern]
)
analyzer.registry.add_recognizer(name_recognizer)

# 4. Custom Location Recognizer (City, State Zip)
location_pattern = Pattern(
    name="city_state_zip_pattern",
    regex=r"\b[A-Z][a-zA-Z\s]+,\s*[A-Z]{2}\s*\d{5}(?:-\d{4})?\b",
    score=0.95
)
location_recognizer = PatternRecognizer(
    supported_entity="LOCATION",
    patterns=[location_pattern]
)
analyzer.registry.add_recognizer(location_recognizer)

# Paths
client_dir = r"c:\Users\Priyanshu\OneDrive\Desktop\Transcript_Dashboard_POC\Cleint_Nova"

# Define the PII entities for Presidio (Layer 2)
entities_to_mask = ["PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER", "DATE_TIME", "STUDENT_ID", "STREET_ADDRESS", "LOCATION"]

# Operator configuration for Presidio output tags
operators = {
    "PERSON": OperatorConfig("replace", {"new_value": "<PERSON>"}),
    "EMAIL_ADDRESS": OperatorConfig("replace", {"new_value": "<EMAIL_ADDRESS>"}),
    "PHONE_NUMBER": OperatorConfig("replace", {"new_value": "<PHONE_NUMBER>"}),
    "DATE_TIME": OperatorConfig("replace", {"new_value": "<DATE_TIME>"}),
    "STUDENT_ID": OperatorConfig("replace", {"new_value": "<STUDENT_ID>"}),
    "STREET_ADDRESS": OperatorConfig("replace", {"new_value": "<STREET_ADDRESS>"}),
    "LOCATION": OperatorConfig("replace", {"new_value": "<LOCATION>"})
}


# ===========================================================================
# LAYER 1: Deterministic PII Extractor (JSON-backed Sniper)
# ===========================================================================

def get_json_val(section: dict, possible_keys: list) -> str:
    """
    Case-insensitive, schema-drift-resistant value extractor.
    Searches a dict's keys lowercased against a list of lowercase candidate keys.
    Returns the .value string if found, otherwise "".
    """
    if not isinstance(section, dict):
        return ""
    lower_section = {k.lower(): v for k, v in section.items()}
    for key in possible_keys:
        entry = lower_section.get(key.lower())
        if isinstance(entry, dict):
            val = entry.get("value", "")
            if val and str(val).strip():
                return str(val).strip()
    return ""


def extract_pii_from_json(json_path: str) -> dict:
    """
    Loads the JSON file and defensively extracts known PII values.
    Handles schema drift via cascading key fallbacks.
    Returns a dict with keys: name, student_id, address.
    """
    pii = {"name": "", "student_id": "", "address": ""}
    if not os.path.exists(json_path):
        return pii

    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"  -> Warning: Could not load JSON for Layer 1: {e}")
        return pii

    student_info = data.get("studentinfo", {})

    pii["name"] = get_json_val(student_info, [
        "student name", "candidatename", "name", "fullname", "full name"
    ])
    pii["student_id"] = get_json_val(student_info, [
        "nid", "student_id", "student id", "id", "usf_id", "university_id", "student no", "student_no"
    ])
    # Per correction: look in studentinfo for the student's mailing address
    pii["address"] = get_json_val(student_info, [
        "mailing_address", "address", "street_address", "home_address"
    ])

    return pii


def apply_layer1(text: str, pii: dict) -> str:
    """
    Deterministically replaces known PII strings extracted from the JSON.
    Guards against empty-string replacement which would corrupt the text.
    """
    replacements = {
        pii.get("name", ""):       "<PERSON>",
        pii.get("student_id", ""): "<STUDENT_ID>",
        pii.get("address", ""):    "<STREET_ADDRESS>",
    }
    for pii_val, tag in replacements.items():
        # Guard: only replace if value is non-empty and meaningfully long
        if pii_val and len(pii_val.strip()) > 2:
            text = text.replace(pii_val, tag)
            print(f"  -> [Layer 1] Replaced '{pii_val[:30]}...' -> {tag}" if len(pii_val) > 30 else f"  -> [Layer 1] Replaced '{pii_val}' -> {tag}")
    return text


# ===========================================================================
# LAYER 2: Presidio Probabilistic Dragnet
# ===========================================================================

def apply_layer2(text: str) -> str:
    """
    Passes the partially-masked text through Presidio to catch anything
    Layer 1 missed (dates, phones, emails, OCR-garbled name variants).
    """
    analyzer_results = analyzer.analyze(
        text=text,
        entities=entities_to_mask,
        language="en"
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

def process_pdfs(transcripts_dir, jsons_dir, raw_transcripts_dir, masked_transcripts_dir, uni_folder):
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

        # --- LAYER 1: Deterministic JSON-backed Masking ---
        json_path = os.path.join(jsons_dir, f"{base_filename}.json.txt")
        print(f"  [Layer 1] Loading PII from JSON: {json_path}")
        pii_values = extract_pii_from_json(json_path)
        partially_masked_text = apply_layer1(extracted_text, pii_values)

        # --- LAYER 2: Presidio Probabilistic Dragnet ---
        print(f"  [Layer 2] Running Presidio on partially-masked text...")
        final_masked_text = apply_layer2(partially_masked_text)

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
    
            jsons_dir = os.path.join(uni_path, "Jsons")
            masked_transcripts_dir = os.path.join(uni_path, "Masked_Transcripts")
            raw_transcripts_dir = os.path.join(uni_path, "Raw_Transcripts")
            
            # Create output directories if they don't exist
            os.makedirs(masked_transcripts_dir, exist_ok=True)
            os.makedirs(raw_transcripts_dir, exist_ok=True)
            
            print(f"\n{'='*70}")
            print(f"Processing University: {uni_folder}")
            print(f"{'='*70}")
            
            process_pdfs(transcripts_dir, jsons_dir, raw_transcripts_dir, masked_transcripts_dir, uni_folder)

    process_client_directory()
    print("\nAll masking complete across all universities.")
