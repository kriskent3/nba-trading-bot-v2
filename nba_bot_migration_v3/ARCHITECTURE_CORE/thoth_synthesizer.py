import os
import re
import datetime
import sys
from typing import Dict, Any

# --- CONFIGURATION ---
BASE_DIR = r"C:\Users\krisk\Desktop\NBA_BOT_FINAL\NBA_BOT_FOR_TRANSFER\ARCHITECTURE_CORE"
TEMPLATE_PATH = os.path.join(BASE_DIR, "UIP_TEMPLATE.md")
UIR_DIR = os.path.join(BASE_DIR, "UIR")

def load_template():
    """Loads the standard UIP template."""
    if not os.path.exists(TEMPLATE_PATH):
        raise FileNotFoundError(f"Template not found at {TEMPLATE_PATH}")
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        return f.read()

def parse_work_log(log_content: str) -> Dict[str, Any]:
    """
    Parses a raw work log into a dictionary.
    Expected format:
    # Title: [Title]
    # Type: [type]
    # [Content]
    """
    data = {"title": "Untitled_Log", "type": "Intelligence_Logs", "content": ""}
    
    title_match = re.search(r"# Title:\s*(.*)", log_content)
    if title_match:
        data["title"] = title_match.group(1).strip().replace(" ", "_")
        
    type_match = re.search(r"# Type:\s*(\w+)", log_content)
    if type_match:
        data["type"] = type_match.group(1).strip().capitalize()

    # Content is everything after the headers
    # We look for the line after the Type header
    lines = log_content.splitlines()
    content_lines = []
    found_header = False
    for line in lines:
        if line.strip().startswith("# Type:"):
            found_header = True
            continue
        if found_header:
            content_lines.append(line)
    
    data["content"] = "\n".join(content_lines).strip()
        
    return data

def synthesize(log_path: str):
    """The core synthesis logic: Log -> Template -> UIR."""
    if not os.path.exists(log_path):
        print(f"Error: Log file not found: {log_path}")
        return

    with open(log_path, "r", encoding="utf-8") as f:
        log_content = f.read()

    log_data = parse_work_log(log_content)
    template = load_template()

    # Build the new entry by replacing placeholders in the template
    new_entry = template.replace("[Title]", log_data["title"])
    new_entry = new_entry.replace("[Content]", log_data["content"])

    # Determine save path
    target_dir = os.path.join(UIR_DIR, log_data["type"])
    if not os.path.exists(target_dir):
        os.makedirs(target_dir)
    # Determine save path
    import re
    sanitized_title = re.sub(r'[<>:"/\\|?*]', '', log_data["title"])
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    save_path = os.path.join(target_dir, f"{sanitized_title}_{timestamp}.md")

    with open(save_path, "w", encoding="utf-8") as f:
        f.write(new_entry)
    
    print(f"Synthesized entry saved to: {save_path}")

if __name__ == "__main__":
    if len(sys.argv) > 1:
        synthesize(sys.argv[1])
    else:
        print("Usage: python thoth_synthesizer.py <path_to_work_log>")
