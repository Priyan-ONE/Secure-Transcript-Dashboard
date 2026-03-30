import re
import hashlib
from typing import List, Optional
from collections import Counter

def normalize_text(text: str) -> List[str]:
    """
    Remove excessive spaces, handle tabs, and split into lines.
    Idempotent operation.
    """
    text = text.replace('\t', ' ')
    text = re.sub(r'\r\n', '\n', text)
    text = re.sub(r'\r', '\n', text)
    
    lines = []
    for line in text.split('\n'):
        # Collapse multiple spaces but preserve single spaces
        clean_line = re.sub(r' +', ' ', line.strip())
        lines.append(clean_line)
    return lines

def normalize_post_merge(lines: List[str]) -> List[str]:
    """
    After merging, clean up duplicate or poorly spaced commas and spacing.
    """
    cleaned = []
    for line in lines:
        # Remove duplicate commas
        line = re.sub(r',+', ',', line)
        # Fix spacing around commas
        line = re.sub(r'\s+,\s+', ', ', line)
        line = re.sub(r'\s+,', ', ', line)
        line = re.sub(r',\s+', ', ', line)
        # Final space collapse
        line = re.sub(r' +', ' ', line)
        cleaned.append(line.strip())
    return cleaned

def is_protected_line(line: str) -> bool:
    """
    Check if a line contains protected academic structure.
    Never merge these lines.
    """
    if not line:
        return True # Protect empty lines
        
    line_upper = line.upper()
    
    # Course codes (e.g., "HRM 5310", "SFTM 5310")
    if re.search(r'\b[A-Z]{2,4}\s+\d{3,4}[A-Z]?\b', line):
        return True
    
    # Academic/Grade indicators
    if re.search(r'\b(EHRS|GPA-HRS|QPTS|GPA|CREDIT|GRADE|TRANSFER|INSTITUTION)\b', line_upper):
        return True
        
    # Grade formats like "3.00 A-", "11.25", "3.62"
    if re.search(r'^\d+\.\d{2}(\s+[A-DFP][+\-]?)?$', line):
        return True
        
    # Tabular components (mostly numbers/decimals with short text)
    if re.match(r'^\d{1,3}\.\d{2}$', line): # Just a number
        return True
        
    return False

def is_meta_line(line: str) -> bool:
    """Check for system/meta lines that should not be merged into."""
    if not line:
        return False
    # Avoid generic "Date" to prevent blocking "Date of Birth"
    return bool(re.search(r'\b(Page|Issued|Transcript)\b', line, re.IGNORECASE))
    
def is_numbers_heavy(line: str) -> bool:
    """Check if the line contains a high ratio of digits to characters."""
    if not line:
        return False
    digits = sum(c.isdigit() for c in line)
    return (digits / len(line)) > 0.25

def classify_line(line: str, prev_line: Optional[str] = None, next_line: Optional[str] = None) -> str:
    """
    Context-aware classification of a single line.
    Categories: COURSE_CODE, GRADE, ADDRESS, KEY_VALUE, HEADER, TEXT
    """
    if not line:
        return "TEXT"
        
    if is_protected_line(line):
        if re.search(r'\b[A-Z]{2,4}\s+\d{3,4}[A-Z]?\b', line):
            return "COURSE_CODE"
        return "GRADE"
        
    # KEY_VALUE: "Record of:", "Issued To:", "Student No:"
    # Use re.match to ensure it starts with label, not mid-line colon
    if line.endswith(':') or re.match(r'^[A-Za-z][A-Za-z\s]{1,30}:', line):
        return "KEY_VALUE"
        
    # Context-aware KEY_VALUE detection (if prev line ended in ':' and this is a short text)
    if prev_line and prev_line.endswith(':') and len(line) < 30 and not is_numbers_heavy(line):
        return "KEY_VALUE_TARGET"

    # ADDRESS
    # Looks like a street address (Generic keywords)
    address_kws = [' st', ' ct', ' blvd', ' rd', ' ave', ' ln', ' dr', ' street', ' road', ' lane', ' nagar', ' sector']
    if re.match(r'^\d+\s+[A-Za-z]+', line) and any(kw in line.lower() for kw in address_kws):
        return "ADDRESS"
    # Looks like City, State Zip
    if re.search(r'\b[A-Z]{2}\s+\d{5}(?:-\d{4})?\b', line):
        return "ADDRESS"
        
    # Context-aware ADDRESS: if next line is City, State Zip and this starts with a number
    if next_line and re.search(r'\b[A-Z]{2}\s+\d{5}(?:-\d{4})?\b', next_line) and re.match(r'^\d+\s+[A-Za-z]+', line):
        return "ADDRESS"
        
    # HEADER
    # Mostly uppercase and reasonably long, or specific keywords
    uppercase_ratio = sum(c.isupper() for c in line) / len(line) if len(line) > 0 else 0
    if len(line) > 10 and uppercase_ratio > 0.7:
        return "HEADER"
        
    return "TEXT"

def block_hash(block: List[str]) -> str:
    return hashlib.md5('\n'.join(block).encode('utf-8')).hexdigest()

def is_header_like_block(block: List[str]) -> bool:
    """Determine if a block is mostly headers or repetitive meta text."""
    if not block: return False
    header_lines = sum(1 for line in block if classify_line(line) == "HEADER" or is_meta_line(line))
    return (header_lines / len(block)) > 0.4

def deduplicate_blocks(lines: List[str], debug: bool = False) -> List[str]:
    """
    Split text into logical blocks (based on blank lines or known boundaries).
    Deduplicate only header/footer-like repetitive blocks.
    Avoid removing blocks with academic data.
    """
    blocks = []
    current_block = []
    
    # Boundary markers to help chunk OCR that lacks blank lines
    boundary_markers = ["NOVA SOUTHEASTERN", "Page: ", "FEDERAL LAW PROHIBITS", "TO VERIFY:", "Student No:"]
    
    for line in lines:
        # Improved boundary detection
        is_boundary = not line or any(bm in line for bm in boundary_markers) or (line.isupper() and len(line) > 10)
        
        if is_boundary:
            if current_block:
                blocks.append(current_block)
                current_block = []
        if line:
            current_block.append(line)
            
    if current_block:
        blocks.append(current_block)
        
    # First pass: count block frequencies
    block_counts = Counter()
    block_hashes = []
    
    for block in blocks:
        b_hash = block_hash(block)
        block_counts[b_hash] += 1
        block_hashes.append((block, b_hash))
        
    seen_hashes = set()
    kept_lines = []
    
    for block, b_hash in block_hashes:
        is_academic = any(is_protected_line(l) for l in block)
        
        if is_academic:
            # Never deduplicate academic blocks
            kept_lines.extend(block)
            continue
            
        # Remove only if block appears >= 2 times AND is HEADER-like
        if block_counts[b_hash] >= 2 and is_header_like_block(block):
            if b_hash in seen_hashes:
                if debug:
                    print(f"[DEBUG] Deduplicated repeating header/footer block starting with: '{block[0] if block else ''}'")
                continue
            seen_hashes.add(b_hash)
            
        kept_lines.extend(block)
        
    return kept_lines

def noise_removal(lines: List[str], debug: bool = False) -> List[str]:
    """
    Remove known repetitive disclaimers line-by-line before complex merging.
    Extended to handle low-value disclaimer text.
    """
    known_noise = [
        "TRANSLUCENT GLOBE ICONS MUST BE VISIBLE",
        "FEDERAL LAW PROHIBITS THE DISTRIBUTION",
        "EXPLANATORY LEGEND AND AUTHENTICITY STATEMENT",
        "REJECT DOCUMENT IF SIGNATURE BELOW IS ALTERED",
        "This officially sealed and signed transcript",
        "SCRIP-SAFE",
        "printed in white type across the face",
        "seal is not required. When photocopied",
        "and the name of the university should appear.",
        "WHITE OR A COLOR COPY SHOULD NOT BE ACCEPTED.",
        "TO TEST FOR AUTHENTICITY",
        "ADDITIONAL TESTS",
        "ALTERATION OF THIS DOCUMENT MAY BE A CRIMINAL OFFENSE"
    ]
    
    extra_noise_keywords = [
        "printed on", "official document", "not be accepted", 
        "security paper", "void", "authentication"
    ]
    
    cleaned = []
    for line in lines:
        if any(noise.lower() in line.lower() for noise in known_noise):
            if debug:
                print(f"[DEBUG] Removed explicit noise line: '{line}'")
            continue
            
        # Extraneous noise detection for long qualitative text
        if len(line) > 60 and sum(1 for kw in extra_noise_keywords if kw in line.lower()) >= 2:
            if debug:
                print(f"[DEBUG] Removed implicit disclaimer noise line: '{line}'")
            continue
            
        cleaned.append(line)
    return cleaned

def merge_lines(lines: List[str], debug: bool = False) -> List[str]:
    """
    Scoring-based merging with hard safety constraints (max 2 lines).
    Do not merge protected lines, meta lines, or conflicting key-value pairs.
    """
    if not lines:
        return []
        
    merged = []
    skip_next = False
    merge_count = 0
    
    for i in range(len(lines)):
        if skip_next:
            skip_next = False
            continue
            
        line1 = lines[i]
        line2 = lines[i+1] if i + 1 < len(lines) else None
        
        if not line2:
            merged.append(line1)
            break
            
        prev_line = lines[i-1] if i > 0 else None
        next_line = lines[i+2] if i + 2 < len(lines) else None
        
        type1 = classify_line(line1, prev_line, line2)
        type2 = classify_line(line2, line1, next_line)
        
        # Guard 0: MAX LINE LENGTH GUARD
        if len(line1) + len(line2) > 200:
            if debug:
                print(f"[DEBUG] SKIPPED (MAX_LENGTH): '{line1[:20]}...' | '{line2[:20]}...'")
            merged.append(line1)
            continue
            
        # 1. HARD GUARD: PROTECTED LINES
        if is_protected_line(line1) or is_protected_line(line2):
            if debug and False: # Optional deep trace
                print(f"[DEBUG] SKIPPED (PROTECTED): '{line1}' | '{line2}'")
            merged.append(line1)
            continue
            
        # 2. HARD GUARD: META LINES
        if is_meta_line(line2):
            if debug:
                print(f"[DEBUG] SKIPPED (META_LINE): '{line1}' | '{line2}'")
            merged.append(line1)
            continue
            
        # 3. HARD GUARD: CROSS KEY-VALUE MERGING
        has_colon1 = ':' in line1
        has_colon2 = ':' in line2
        if (has_colon1 and has_colon2) or (type1 == "KEY_VALUE" and type2 == "KEY_VALUE"):
            if debug:
                print(f"[DEBUG] SKIPPED (KEY_VALUE_CONFLICT): '{line1}' | '{line2}'")
            merged.append(line1)
            continue
            
        # 4. HARD GUARD: KEY-VALUE + ADDRESS MIXING
        if has_colon2 and type1 == "ADDRESS":
            if debug:
                print(f"[DEBUG] SKIPPED (KEY_VALUE_CONFLICT against ADDRESS): '{line1}' | '{line2}'")
            merged.append(line1)
            continue
            
        score = 0
        merge_char = ' '
        reason = ""
        
        # Scoring: Address Merging
        if type1 == "ADDRESS" and type2 == "ADDRESS":
            score += 3
            merge_char = ', '
            reason = "ADDRESS"
        elif type1 == "ADDRESS" and re.search(r'\b[A-Z]{2}\s+\d{5}', line2):
            score += 2
            merge_char = ', '
            reason = "ADDRESS"
            
        # Scoring: Key-Value Merging
        if type1 == "KEY_VALUE" and type2 in ["TEXT", "KEY_VALUE_TARGET"]:
            score += 3
            merge_char = ' '
            reason = "KEY_VALUE"
            
        # Scoring: Sentence Merging (TEXT + TEXT only)
        if type1 == "TEXT" and type2 == "TEXT":
            adj_prev_prot = is_protected_line(prev_line) if prev_line else False
            adj_next_prot = is_protected_line(next_line) if next_line else False
            
            # Neither adjacent to protected lines, neither numbers-heavy
            if not adj_prev_prot and not adj_next_prot and not is_numbers_heavy(line1) and not is_numbers_heavy(line2):
                # Ensure line1 is a proper split sentence (at least a few words) to avoid catching structured headers
                if not re.search(r'[.!?:]$', line1) and len(line1.split()) > 3:
                    score += 2
                if line2 and line2[0].islower():
                    score += 1
                reason = "TEXT"
            else:
                score -= 5 # Force skip

        # Threshold to merge
        if score >= 2:
            if debug:
                print(f"[DEBUG] MERGED ({reason}) Score [{score}]: '{line1}' + '{line2}'")
            merged.append(f"{line1}{merge_char}{line2}")
            skip_next = True # Max 2 lines merged at a time (no cascading)
            merge_count += 1
        else:
            if debug and score > 0:
                print(f"[DEBUG] SKIPPED (LOW_SCORE={score}): '{line1}' | '{line2}'")
            merged.append(line1)
            
    if debug:
        print(f"[DEBUG] Total Merges Performed: {merge_count}")
        
    return merged

def clean_transcript_text(raw_text: str, debug: bool = False) -> str:
    """
    Main orchestrator for transcript text preprocessing.
    """
    lines = normalize_text(raw_text)
    lines = noise_removal(lines, debug)
    lines = deduplicate_blocks(lines, debug)
    lines = merge_lines(lines, debug)
    lines = normalize_post_merge(lines)
    
    return '\n'.join(lines)

if __name__ == "__main__":
    import os
    
    sample_path = r"C:\Users\Priyanshu\OneDrive\Desktop\Transcript_Dashboard_POC\Cleint_Nova\Nova Southeastern University\Raw_Transcripts\Univ_1_raw.txt"
    if os.path.exists(sample_path):
        with open(sample_path, 'r', encoding='utf-8') as f:
            raw = f.read()
            
        print("=== BEFORE ===")
        print(f"Total characters: {len(raw)}")
        
        cleaned = clean_transcript_text(raw, debug=True)
        
        print("\n=== AFTER ===")
        print(f"Total characters: {len(cleaned)}")
        
        out_path = sample_path.replace("txt", "cleaned.txt")
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(cleaned)
        print(f"\nCleaned output saved to {out_path}")
    else:
        print(f"Sample file not found at {sample_path}")
