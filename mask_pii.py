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

# Define the PII entities for Presidio
entities_to_mask = ["PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER", "DATE_TIME", "STUDENT_ID", "STREET_ADDRESS", "LOCATION"]

# Operator configuration for Presidio output tags
operators = {
    "PERSON":         OperatorConfig("replace", {"new_value": "<PERSON>"}),
    "EMAIL_ADDRESS":  OperatorConfig("replace", {"new_value": "<EMAIL_ADDRESS>"}),
    "PHONE_NUMBER":   OperatorConfig("replace", {"new_value": "<PHONE_NUMBER>"}),
    "DATE_TIME":      OperatorConfig("replace", {"new_value": "<DATE_TIME>"}),
    "STUDENT_ID":     OperatorConfig("replace", {"new_value": "<STUDENT_ID>"}),
    "STREET_ADDRESS": OperatorConfig("replace", {"new_value": "<STREET_ADDRESS>"}),
    "LOCATION":       OperatorConfig("replace", {"new_value": "<LOCATION>"})
}


# ===========================================================================
# Presidio NLP Masking
# ===========================================================================

def apply_presidio_masking(text: str) -> str:
    """
    Passes raw OCR text through Presidio to detect and redact PII.
    Uses the built-in NLP engine plus four custom regex recognizers:
    STUDENT_ID, STREET_ADDRESS, PERSON (lookbehind), and LOCATION.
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

        # --- Presidio NLP Masking ---
        print(f"  Running Presidio NLP masking...")
        final_masked_text = apply_presidio_masking(extracted_text)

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
