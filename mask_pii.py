import os
import time
import pdfplumber
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
from dotenv import load_dotenv
from google import genai
from presidio_analyzer import AnalyzerEngine
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig
from gliner import GLiNER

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
# Option: urchade/gliner_medium-v2.1 is the standard robust medium model
gliner_model = GLiNER.from_pretrained("urchade/gliner_medium-v2.1")

print("Loading Presidio Analyzer...")
analyzer = AnalyzerEngine()
anonymizer = AnonymizerEngine()

# Paths
client_dir = r"c:\Users\Priyanshu\OneDrive\Desktop\Transcript_Dashboard_POC\Cleint_Nova"

# Define the PII entities for Presidio (Safety Net)
entities_to_mask = ["PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER", "DATE_TIME", "LOCATION"]

# Operator configuration for Presidio output tags
operators = {
    "PERSON":         OperatorConfig("replace", {"new_value": "<PERSON>"}),
    "EMAIL_ADDRESS":  OperatorConfig("replace", {"new_value": "<EMAIL_ADDRESS>"}),
    "PHONE_NUMBER":   OperatorConfig("replace", {"new_value": "<PHONE_NUMBER>"}),
    "DATE_TIME":      OperatorConfig("replace", {"new_value": "<DATE_TIME>"}),
    "LOCATION":       OperatorConfig("replace", {"new_value": "<LOCATION>"})
}

# ===========================================================================
# GLiNER Zero-Shot NLP Masking
# ===========================================================================

def apply_gliner_masking(text: str) -> str:
    """
    Uses GLiNER for zero-shot Transformer NER to find academic PII.
    """
    labels = ['student name', 'student id', 'home address', 'phone number', 'email']
    
    # Map GLiNER labels to our standard Presidio-style tags
    label_to_tag = {
        'student name': '<PERSON>',
        'student id': '<STUDENT_ID>',
        'home address': '<STREET_ADDRESS>',
        'phone number': '<PHONE_NUMBER>',
        'email': '<EMAIL_ADDRESS>'
    }

    entities = gliner_model.predict_entities(text, labels)
    
    masked_text = text
    # Sort entities by length descending so longer matches are replaced first
    # This avoids partial sub-string replacements messing up longer overlapping matches
    entities = sorted(entities, key=lambda e: len(e["text"]), reverse=True)
    
    for entity in entities:
        val = entity["text"]
        label = entity["label"]
        tag = label_to_tag.get(label, f"<{label.upper().replace(' ', '_')}>")
        
        # Guard against replacing very short incidental strings
        if val and len(val.strip()) > 1:
            masked_text = masked_text.replace(val, tag)
            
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

        # --- GLiNER NLP Masking ---
        print(f"  [Layer 1] Running GLiNER zero-shot NER...")
        gliner_masked_text = apply_gliner_masking(extracted_text)

        # --- Presidio NLP Masking (Safety Net) ---
        print(f"  [Layer 2] Running Presidio safety net...")
        final_masked_text = apply_presidio_masking(gliner_masked_text)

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
