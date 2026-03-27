import os
import json
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import difflib

st.set_page_config(page_title="Transcript Dashboard POC", layout="wide")
st.title("🎓 Secure Transcript Dashboard")

# Define the root of the data folder
BASE_DIR = r"c:\Users\Priyanshu\OneDrive\Desktop\Transcript_Dashboard_POC\Cleint_Nova"

# --- SIDEBAR DIRECTORY TRAVERSAL ---
st.sidebar.header("📁 Transcript Selector")

# 1. Select Client Folder (Base Dir contains Clients, but here base dir IS the client folder conceptually. 
# We'll treat directories inside BASE_DIR as Universities)
if not os.path.exists(BASE_DIR):
    st.error(f"Base Directory not found: {BASE_DIR}")
    st.stop()

# Get universities
universities = [d for d in os.listdir(BASE_DIR) if os.path.isdir(os.path.join(BASE_DIR, d))]
if not universities:
    st.sidebar.error("No University folders found.")
    st.stop()

selected_university = st.sidebar.selectbox("Select University", universities)
university_dir = os.path.join(BASE_DIR, selected_university)

# 2. Find Transcripts
# A transcript is considered "available" if there is a JSON file and a Masked output.
jsons_dir = os.path.join(university_dir, "Jsons")
masked_dir = os.path.join(university_dir, "Masked_Transcripts")

if not os.path.exists(jsons_dir) or not os.path.exists(masked_dir):
    st.sidebar.warning("Make sure both 'Jsons' and 'Masked_Transcripts' folders exist.")
    st.stop()

# List available transcripts from the Masked_Transcripts folder
# Assuming formatting: Univ_X_masked.txt
masked_files = [f for f in os.listdir(masked_dir) if f.endswith("_masked.txt")]
if not masked_files:
    st.sidebar.info("No masked transcripts found yet. Run `mask_pii.py` first.")
    st.stop()
    
# Extract base names (e.g., "Univ_1")
transcript_names = sorted([f.replace("_masked.txt", "") for f in masked_files])
selected_transcript = st.sidebar.selectbox("Select Transcript", transcript_names)


# --- MAIN VIEW ---
tab_view, tab_diff, tab_data = st.tabs(["📄 Transcript Viewer", "🔍 Diff Checker", "📊 Academic Data"])

# Pre-load texts for across tabs
masked_file_path = os.path.join(masked_dir, f"{selected_transcript}_masked.txt")
raw_dir = os.path.join(university_dir, "Raw_Transcripts")
raw_file_path = os.path.join(raw_dir, f"{selected_transcript}_raw.txt")

masked_text = ""
raw_text = ""

if os.path.exists(masked_file_path):
    with open(masked_file_path, "r", encoding="utf-8") as file:
        masked_text = file.read()
if os.path.exists(raw_file_path):
    with open(raw_file_path, "r", encoding="utf-8") as file:
        raw_text = file.read()

with tab_view:
    st.subheader(f"📄 Text Viewer: {selected_transcript}")
    
    inner_tab1, inner_tab2 = st.tabs(["🔒 Masked Text", "🔓 Raw Text"])
    
    with inner_tab1:
        if masked_text:
            st.download_button("📥 Download Masked Text", masked_text, file_name=f"{selected_transcript}_masked.txt", type="primary")
            st.text_area("Presidio Anonymized Output", masked_text, height=600, disabled=True, label_visibility="collapsed")
        else:
            st.error("Masked transcript file not found.")
            
    with inner_tab2:
        if raw_text:
            st.text_area("Raw Extracted Output", raw_text, height=600, disabled=True, label_visibility="collapsed")
        else:
            st.warning("Raw transcript not found. Run mask_pii.py to generate it.")

with tab_diff:
    st.subheader("🔍 Diff Checker (Side-by-Side Comparison)")
    if raw_text and masked_text:
        col_raw, col_masked = st.columns(2)
        
        # Regex highlight helper for Presidio tags
        def highlight_tags(text):
            import re
            return re.sub(
                r'<[A-Z_]+>', 
                r'<span style="background-color: #ff4b4b; color: white; border-radius: 3px; padding: 0px 4px; font-weight: bold;">\g<0></span>', 
                text
            )
        
        # Preserve newlines by mapping to <br> for HTML mode
        raw_text_html = raw_text.replace('\n', '<br>')
        masked_text_html = highlight_tags(masked_text).replace('\n', '<br>')
        
        # Wrap everything in an extra div to ensure fonts match terminal logs, improving readability
        wrapper_style = "font-family: 'Courier New', monospace; font-size: 0.85rem;"
        
        with col_raw:
            st.markdown("### 🔓 Raw Transcript")
            st.markdown(f"<div style=\"{wrapper_style}\">{raw_text_html}</div>", unsafe_allow_html=True)
            
        with col_masked:
            st.markdown("### 🔒 Masked Transcript")
            st.markdown(f"<div style=\"{wrapper_style}\">{masked_text_html}</div>", unsafe_allow_html=True)
            
    else:
        st.warning("Both Raw and Masked texts are required to generate a diff.")

with tab_data:
    st.subheader("📊 Academic Data")
    
    # We load the JSON that corresponds to this transcript.
    # Looks like JSON files have the name format: Univ_1.json.txt
    json_path = os.path.join(jsons_dir, f"{selected_transcript}.json.txt")
    
    if os.path.exists(json_path):
        with open(json_path, "r", encoding="utf-8") as file:
            try:
                data = json.load(file)
                
                # Extract Student Name and GPA Summary for context
                student_info = data.get("studentinfo", {})
                student_name = student_info.get("STUDENT NAME", {}).get("value", "Unknown")
                
                # Check for dynamic major/program keys
                program = student_info.get("degree", {}).get("value", "")
                if not program:
                    program = student_info.get("MAJOR", {}).get("value", "")
                if not program:
                    program = student_info.get("MAJOR1", {}).get("value", "")
                if not program:
                    program = "Not Specified"
                
                gpa_info = data.get("gpaSummary", {})
                gpa = gpa_info.get("GPA", {}).get("value", "N/A")
                
                # Show quick metrics
                sub_cols = st.columns(3)
                sub_cols[0].metric("Student Name", "<REDACTED>")
                sub_cols[1].metric("Program", program)
                sub_cols[2].metric("Overall GPA", gpa)
                
                st.markdown("---")
                
                st.markdown("""
                <style>
                .transcript-table {
                    width: 100%;
                    border-collapse: collapse;
                    margin-bottom: 25px;
                    font-family: 'Inter', sans-serif;
                    box-shadow: 0 1px 3px 0 rgba(0, 0, 0, 0.3);
                    border-radius: 6px;
                    overflow: hidden;
                }
                .transcript-table th {
                    background-color: #2D3748;
                    color: #E0E0E0;
                    font-weight: 600;
                    padding: 12px 15px;
                    text-align: left;
                    border-bottom: 1px solid #4A5568;
                    font-size: 0.95rem;
                }
                .transcript-table td {
                    padding: 10px 15px;
                    border-bottom: 1px solid #4A5568;
                    color: #E0E0E0;
                    font-size: 0.9rem;
                }
                .transcript-table tr:last-child td {
                    border-bottom: none;
                }
                .transcript-table tr:nth-child(odd) {
                    background-color: rgba(255, 255, 255, 0.02);
                }
                .transcript-table tr:nth-child(even) {
                    background-color: rgba(255, 255, 255, 0.05);
                }
                .transcript-table tr:hover {
                    background-color: rgba(255, 255, 255, 0.1);
                }
                </style>
                """, unsafe_allow_html=True)
                
                def get_val(dict_obj, possible_keys):
                    if not isinstance(dict_obj, dict):
                        return ""
                    lower_dict = {k.lower(): v for k, v in dict_obj.items()}
                    for key in possible_keys:
                        k_lower = key.lower()
                        if k_lower in lower_dict:
                            val = lower_dict[k_lower].get("value")
                            if val is not None and str(val).strip() != "":
                                return str(val).strip()
                    return ""
                
                def get_term_name(term_block, default_fallback):
                    if "termDetails" in term_block and len(term_block["termDetails"]) > 0:
                        td = term_block["termDetails"][0]
                        lower_td = {k.lower(): v for k, v in td.items()}
                        
                        def get_td_val(k):
                            v = lower_td.get(k.lower(), {}).get("value")
                            return str(v).strip() if v else ""
                            
                        month_year = get_td_val("monthYear")
                        term_val = get_td_val("term")
                        month_val = get_td_val("month")
                        year_val = get_td_val("year")
                        semester = get_td_val("semester")
                        
                        if month_year and not term_val and not month_val and not year_val and not semester:
                            return month_year
                        if term_val and (month_val or year_val):
                            return f"{term_val} {month_val or year_val}".strip()
                        if term_val or month_val or year_val:
                            return f"{term_val} {month_val} {year_val}".strip()
                        if month_year and semester:
                            return f"{month_year} {semester}".strip()
                        if month_year:
                             return month_year
                    return default_fallback

                def render_term_block(term_name, courses):
                    if not courses:
                        return
                    
                    st.markdown(f"<h3 style='color: #4A90E2; border-bottom: 2px solid #4A90E2; padding-bottom: 5px; margin-top: 25px;'>{str(term_name).upper()}</h3>", unsafe_allow_html=True)
                    
                    rows = []
                    for course in courses:
                        rows.append({
                            "Course ID": get_val(course, ['course_id', 'course id', 'course name']),
                            "Course Name": get_val(course, ['course_name', 'subject']),
                            "Credits": get_val(course, ['credits', 'credits_earned']),
                            "Grade": get_val(course, ['grades', 'grade']),
                            "Pts": get_val(course, ['pts', 'points', 'quality_points'])
                        })
                    
                    if rows:
                        df = pd.DataFrame(rows)
                        html_table = df.to_html(index=False, escape=False, classes='transcript-table')
                        st.markdown(html_table, unsafe_allow_html=True)

                academic_records = data.get("academicrecord", [])
                in_progress = data.get("inProgressCourses", [])
                
                courses_found = False

                # Render Historical Courses
                for term_block in academic_records:
                    term_name = get_term_name(term_block, "Unknown Term")
                         
                    if "courseDetails" in term_block and term_block["courseDetails"]:
                        courses_found = True
                        render_term_block(term_name, term_block["courseDetails"])

                # Render In-Progress Courses
                for term_block in in_progress:
                    term_name = get_term_name(term_block, "In Progress")
                         
                    if "courseDetails" in term_block and term_block["courseDetails"]:
                        courses_found = True
                        render_term_block(term_name, term_block["courseDetails"])
                        
                if not courses_found:
                    st.info("No courses found in academic record.")
                    
            except json.JSONDecodeError:
                 st.error("Error decoding JSON file. The file might be corrupted.")
            except Exception as e:
                 st.error(f"Error parsing academic data: {str(e)}")
    else:
        st.warning(f"Associated JSON file not found at: {json_path}")
