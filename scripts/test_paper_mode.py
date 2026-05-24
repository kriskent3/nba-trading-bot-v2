import sys
import os
import json
from pathlib import Path
from datetime import datetime

# Ensure we can import from the parent directory
sys.path.append(str(Path(__file__).resolve().parent.parent))

from nba_hybrid_master import log_paper_order

def test_logger_directly():
    print("=== Testing log_paper_order directly ===")
    dummy_decision = {
        "Ticker": "TEST-TICKER",
        "Type": "ML",
        "Count": 10,
        "Price": 0.55,
        "EV": 0.1234
    }
    log_paper_order(dummy_decision)
    
    log_dir = Path(__file__).resolve().parent.parent / "nsi" / "payload_log"
    files = list(log_dir.glob("paper_orders_*.jsonl"))
    if not files:
        print("[ERROR] No log files created!")
        return
    
    latest_file = max(files, key=os.path.getmtime)
    print(f"[OK] Created log file: {latest_file}")
    
    with open(latest_file, "r") as f:
        lines = f.readlines()
        last_line = json.loads(lines[-1])
        if last_line["Ticker"] == "TEST-TICKER":
            print("[SUCCESS] Log entry matches dummy data!")
        else:
            print(f"[ERROR] Log entry mismatch. Got: {last_line['Ticker']}")

if __name__ == "__main__":
    test_logger_directly()
