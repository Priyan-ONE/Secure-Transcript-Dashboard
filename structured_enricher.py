import os
import json
import re
from google import genai

def validate_field(field_name: str, value: str) -> bool:
    """Validate LLM output before merging."""
    if not value or not str(value).strip():
        return False
    val_str = str(value).strip()
    
    if field_name == "STUDENT ID":
        # Must be alphanumeric and reasonable length
        return val_str.isalnum() and 3 <= len(val_str) <= 20
        
    if field_name == "GPA":
        # Must be numeric (e.g., 3.8, 4.00, 2.84)
        return bool(re.match(r'^\d+(\.\d+)?$', val_str))
        
    if field_name == "ADDRESS":
        # Loose check for location patterns (length, numbers/letters)
        return len(val_str) >= 5
        
    return True

def looks_like_ocr_noise(value: str) -> bool:
    """Detect if an existing JSON value is broken or noisy."""
    val_str = str(value).strip()
    if not val_str:
        return True
        
    # High ratio of special non-alphanumeric chars
    special_chars = sum(1 for c in val_str if not c.isalnum() and not c.isspace())
    if len(val_str) > 0 and (special_chars / len(val_str)) > 0.3:
        return True
        
    # Suspiciously short
    if len(val_str) <= 2: 
        return True
        
    return False

def safe_merge(existing_json: dict, gemini_output: dict) -> dict:
    """
    existing_json -> Gemini output -> VALIDATE -> COMPARE -> SAFE MERGE -> enriched_json
    """
    def update_val(section: str, field: str, new_val: str):
        if not new_val:
            return
            
        if section not in existing_json:
            existing_json[section] = {}
            
        if field not in existing_json[section]:
            existing_json[section][field] = {"label": field, "value": ""}
            
        current_val = existing_json[section][field].get("value", "")
        
        # 1. VALIDATION
        if not validate_field(field, new_val):
            print(f"  [Enrichment-Skip] Invalid LLM value for {field}: '{new_val}'")
            return
            
        # 2. COMPARE & CONFIDENCE PREFERENCE
        # Prefer existing deterministic OCR JSON unles missing or obvious noise
        is_missing = not current_val or str(current_val).strip() == ""
        is_noisy = looks_like_ocr_noise(current_val)
        
        if is_missing or is_noisy:
            # 3. SAFE MERGE
            if str(current_val).strip() != str(new_val).strip():
                print(f"  [UPDATE] {field}: '{current_val}' -> '{new_val}'")
                existing_json[section][field]["value"] = new_val
        else:
            # Deterministic > AI
            pass

    stud_out = gemini_output.get("student", {})
    update_val("studentinfo", "STUDENT NAME", stud_out.get("name"))
    update_val("studentinfo", "STUDENT ID", stud_out.get("student_id"))
    update_val("studentinfo", "ADDRESS", stud_out.get("address"))
    
    inst_out = gemini_output.get("institution", {})
    update_val("collegeInfo", "INSTITUTION NAME", inst_out.get("name"))
    update_val("collegeInfo", "CITY", inst_out.get("location"))
    
    acad_out = gemini_output.get("academic", {})
    update_val("studentinfo", "PROGRAM", acad_out.get("program")) 
    update_val("studentinfo", "MAJOR", acad_out.get("major"))
    update_val("studentinfo", "degree", acad_out.get("degree"))
    update_val("gpaSummary", "GPA", acad_out.get("gpa"))

    return existing_json

def enrich_structured_data(cleaned_text: str, existing_json: dict) -> dict:
    """
    Call Gemini 1.5 Flash to enrich structured data without corrupting academic records.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE":
        print("  [Enrichment] GEMINI_API_KEY not found. Skipping enrichment step.")
        return existing_json
        
    client = genai.Client(api_key=api_key)
    
    prompt = '''You are an expert system that improves structured transcript data.

You are given:
1. Cleaned transcript text
2. Existing structured JSON data

Your job:
* Fill missing fields
* Correct noisy or broken values
* Merge multi-line entities (especially addresses)
* Improve readability and correctness

Return STRICT JSON in this format:
{
"student": {
"name": "",
"student_id": "",
"address": ""
},
"institution": {
"name": "",
"location": ""
},
"academic": {
"program": "",
"major": "",
"degree": "",
"gpa": ""
}
}

Rules:
* DO NOT extract course data
* DO NOT modify or recreate academic records
* ONLY improve or fill missing values
* Prefer existing JSON values if already correct
* Use transcript text only when needed
* Do NOT hallucinate
* Return ONLY JSON (no explanation)'''

    input_text = f"--- CLEANED TEXT ---\n{cleaned_text}\n\n--- EXISTING JSON ---\n{json.dumps(existing_json, indent=2)}"
    
    print("  [Enrichment] Calling Gemini to enrich low-quality/missing data fields...")
    try:
        response = client.models.generate_content(
            model='gemini-1.5-flash',
            contents=[prompt, input_text]
        )
        
        resp_text = response.text.strip()
        
        # Parse potential Markdown wrapper
        if resp_text.startswith("```json"):
            resp_text = resp_text[7:]
        elif resp_text.startswith("```"):
            resp_text = resp_text[3:]
            
        if resp_text.endswith("```"):
            resp_text = resp_text[:-3]
            
        gemini_output = json.loads(resp_text.strip())
        
        print("  [Enrichment] Applying deterministic validations and safe merges...")
        enriched_json = safe_merge(existing_json, gemini_output)
        return enriched_json

    except Exception as e:
        print(f"  [Enrichment] Gemini failure or JSON parsing error. Aborting layer safely: {e}")
        return existing_json
