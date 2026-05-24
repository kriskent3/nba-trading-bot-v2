import csv
import os
import datetime

# --- CONFIGURATION ---
# The source of truth (Raw Data)
LEDGER_FILE = r"C:\Users\krisk\Desktop\NBA_BOT_FINAL\NBA_BOT_FOR_TRANSFER\nba_permanent_ledger.csv"

# The destination (Obsidian Vault)
# We will write to a specific "Trade Logs" file inside your MASTER_INTELLIGENCE_REGISTRY
OBSIDIAN_VAULT = r"C:\Users\krisk\Desktop\NBA_BOT_FINAL\NBA_BOT_FOR_TRANSFER\MASTER_INTELLIGENCE_REGISTRY"
TARGET_NOTE = os.path.join(OBSIDIAN_VAULT, "NBA_TRADE_HISTORY.md")

# State tracking (to prevent duplicates)
SYNC_POINTER_FILE = r"C:\Users\krisk\Desktop\NBA_BOT_FINAL\NBA_BOT_FOR_TRANSFER\.ledger_sync_pointer"

# Formatting Settings
DATE_FORMAT = "%Y-%m-%d"

def get_last_processed_line():
    """Returns the last line number successfully synced."""
    if not os.path.exists(SYNC_POINTER_FILE):
        return 0
    try:
        with open(SYNC_POINTER_FILE, 'r') as f:
            return int(f.read().strip())
    except:
        return 0

def save_sync_pointer(line_num):
    """Saves the current line number as the new pointer."""
    with open(SYNC_POINTER_FILE, 'w') as f:
        f.write(str(line_num))

def ensure_obsidian_file_exists():
    """Creates the target Markdown file with headers if it doesn't exist."""
    if not os.path.exists(TARGET_NOTE):
        with open(TARGET_NOTE, 'w', encoding='utf-8') as f:
            f.write("# 📈 NBA Alpha Hybrid: Trade History\n")
            f.write(f"Last Synced: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            f.write("--- \n\n")

def sync():
    print(f"[*] Starting Sync: {LEDGER_FILE} -> {TARGET_NOTE}")
    
    if not os.path.exists(LEDGER_FILE):
        print(f"[!] ERROR: Ledger file not found: {LEDGER_FILE}")
        return

    ensure_obsidian_file_exists()
    
    last_line = get_last_processed_line()
    current_line = 0
    new_entries = []

    with open(LEDGER_FILE, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        # DictReader uses the header row, so we skip it in our line count logic
        # but we must account for the fact that reader starts at row 2.
        
        for row in reader:
            current_line += 1
            if current_line <= last_line:
                continue
            
            # Format the entry for Obsidian
            # Using Callouts for visual flair
            entry = (
                f"> [!SUCCESS] **Trade Logged: {row['Timestamp']}**\n"
                f"> - **Ticker:** `{row['Ticker']}`\n"
                f"> - **Engine:** `{row['Engine']}`\n"
                f"> - **EV:** `{row['EV']}`\n"
                f"> - **Price:** `${row['Price']}`\n"
                f"> - **Stake:** `${row['Stake']}`\n\n"
            )
            new_entries.append(entry)

    if new_entries:
        with open(TARGET_NOTE, 'a', encoding='utf-8') as f:
            f.write(f"## 🕒 Log Update: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            for e in new_entries:
                f.write(e)
            f.write("---\n\n")
        
        save_sync_pointer(current_line)
        print(f"[+] Sync Complete. {len(new_entries)} new trades appended to Obsidian.")
    else:
        print("[~] No new trades to sync.")

if __name__ == "__main__":
    sync()
