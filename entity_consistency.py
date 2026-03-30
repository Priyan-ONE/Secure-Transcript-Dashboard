import re
import string

LABEL_MAPPING = {
    'student name': 'PERSON',
    'student id': 'ID',
    'home address': 'ADDRESS',
    'phone number': 'PHONE',
    'email': 'EMAIL'
}

def normalize_entity(text: str, category: str) -> str:
    """Lowercase, strip spaces, remove punctuation, and apply type-specific normalization."""
    if not text:
        return ""
    text = str(text).strip()
    
    if category == "ID":
        # OCR Error correction for IDs: O->0, I->1, strip separators
        norm = text.upper().replace("O", "0").replace("I", "1").replace(" ", "").replace("-", "")
        return norm
        
    if category == "PERSON":
        # Handle "Last, First" → "First Last" format (East Asian, European, some US)
        if "," in text:
            parts = text.split(",", 1)
            text = parts[1].strip() + " " + parts[0].strip()
        norm = text.lower().translate(str.maketrans('', '', string.punctuation))
        norm = " ".join(norm.split())
        return norm
        
    if category == "ADDRESS":
        norm = text.lower().translate(str.maketrans('', '', string.punctuation))
        norm = " ".join(norm.split())
        return norm
        
    return text.lower().strip()

def build_entity_consistency_map(unique_entities: dict) -> tuple[dict, dict]:
    """
    Evaluates raw entity strings, groups variants safely (using specific boundary subset
    logic only for PERSON tokens > 3 chars), assigns global <TAG_N>, and creates 
    a traceable canonical tracking root.
    """
    category_to_originals = {cat: [] for cat in LABEL_MAPPING.values()}
    
    # Pre-sort original dictionary
    for original_text, label in unique_entities.items():
        cat = LABEL_MAPPING.get(label, "UNKNOWN")
        if cat in category_to_originals:
            category_to_originals[cat].append(original_text)
            
    replacement_map = {}
    tracking_log = {}
    counters = {cat: 1 for cat in LABEL_MAPPING.values()}
    
    for cat, originals in category_to_originals.items():
        if not originals:
            continue
            
        # Descending length evaluation ensures the longest canonical targets act as the base root.
        originals.sort(key=len, reverse=True)
        assigned_groups = [] 
        
        for orig in originals:
            norm = normalize_entity(orig, cat)
            if not norm:
                continue
                
            matched_group = None
            
            # SUBSTRING GROUPING ONLY ALLOWED FOR 'PERSON'
            if cat == "PERSON":
                # DO NOT subset group if token is < 3 chars
                if len(norm) >= 3:
                    for group in assigned_groups:
                        canonical_norm = group["canonical_norm"]
                        try:
                            # MUST be a word boundary match to prevent "Ann" mapping inside "Anna"
                            if re.search(r'\b' + re.escape(norm) + r'\b', canonical_norm):
                                matched_group = group
                                break
                        except re.error:
                            pass
                            
            elif cat == "ID":
                # IDs require exact Normalized matching (neutralizes O/0 masking discrepancies)
                for group in assigned_groups:
                    if group["canonical_norm"] == norm:
                        matched_group = group
                        break
                        
            else:
                # ADDRESS, PHONE, EMAIL require explicit normalized string match
                for group in assigned_groups:
                    if group["canonical_norm"] == norm:
                        matched_group = group
                        break
                        
            if matched_group:
                matched_group["variants"].append(orig)
            else:
                tag = f"<{cat}_{counters[cat]}>"
                counters[cat] += 1
                assigned_groups.append({
                    "canonical_norm": norm,
                    "canonical_orig": orig,
                    "variants": [orig],
                    "tag": tag
                })
                
        # Commit variants mapping to their unified tags
        for group in assigned_groups:
            tag = group["tag"]
            tracking_log[tag] = {
                "canonical": group["canonical_orig"],
                "variants": group["variants"]
            }
            for variant in group["variants"]:
                replacement_map[variant] = tag
                
    return replacement_map, tracking_log

def apply_consistent_replacements(text: str, replacement_map: dict) -> str:
    """
    Globally replaces string variations using \b regex anchors and descending iteration
    preventing replacement inside unrelated subword tokens safely.
    """
    sorted_entities = sorted(replacement_map.keys(), key=len, reverse=True)
    masked_text = text
    
    for entity in sorted_entities:
        tag = replacement_map[entity]
        escaped_entity = re.escape(entity)
        
        # Intelligently construct word boundaries
        # (\b drops if the respective boundary node is a punctuation non-word token)
        pattern = r''
        if len(entity) > 0 and entity[0].isalnum():
            pattern += r'\b'
        pattern += escaped_entity
        if len(entity) > 0 and entity[-1].isalnum():
            pattern += r'\b'
            
        try:
            masked_text = re.sub(pattern, tag, masked_text)
        except re.error:
            # Absolute fallback if regex parsing shatters unexpectedly
            masked_text = masked_text.replace(entity, tag)
            
    return masked_text
