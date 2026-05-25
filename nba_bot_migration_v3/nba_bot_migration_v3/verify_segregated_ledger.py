import os
import csv
import sys
from datetime import datetime, timezone
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# --- CONFIG ---
_DIR = os.path.dirname(os.path.abspath(__file__))
SEGREGATED_LEDGER_FILE = os.path.join(_DIR, "NBA_KALSHI_BETS.csv")

def run_simulation():
    """
    SIMULATION TEST:
    Simulates a single trade entry to verify that NBA_KALSHI_BETS.csv 
    is correctly populated with the high-fidelity columns.
    """
    print("--- Starting High-Fidelity Ledger Simulation ---")
    
    # Mock data for a single trade
    mock_trade = {
        "ticker": "KXNBAGAME-26APR28BOSNYK",
        "bet_type": "ML",
        "status": "PENDING",
        "reasoning": "EV 0.1520 | Prob 55.0%",
        "entry_odds": 0.55,
        "price": 0.45,
        "stake": 50.0,
        "ev": 0.1520
    }

    print(f"Simulating trade: {mock_trade['ticker']} ({mock_trade['bet_type']})")

    # Manual implementation of log_to_segregated_ledger for the simulation
    # (Normally this would be imported from nba_hybrid_master)
    from nba_hybrid_master import log_to_segregated_ledger, TradeLogEntry, CENTRAL_TZ

    try:
        entry = TradeLogEntry(
            ticker=mock_trade['ticker'],
            bet_type=mock_trade['bet_type'],
            status=mock_trade['status'],
            reasoning=mock_trade['reasoning'],
            entry_odds=mock_trade['entry_odds'],
            price=mock_trade['price'],
            stake=mock_trade['stake'],
            ev=mock_trade['ev']
        )
        log_to_segregated_ledger(entry)
        print("✅ Simulation: Log call successful.")
    except Exception as e:
        print(f"❌ Simulation: Log call failed with error: {e}")
        sys.exit(1)

    # Verify file contents
    print(f"Verifying file: {SEGREGATED_LEDGER_FILE}")
    if not os.path.exists(SEGREGATED_LEDGER_FILE):
        print("❌ Error: Ledger file was not created!")
        sys.exit(1)

    with open(SEGREGATED_LEDGER_FILE, mode='r', newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        
        if not rows:
            print("❌ Error: Ledger file is empty!")
            sys.exit(1)

        last_row = rows[-1]
        print("\nLast Row in Ledger:")
        for key, value in last_row.items():
            print(f"  {key}: {value}")

        # Assertions
        expected_keys = ["Timestamp", "Ticker", "Bet_Type", "Status", "Reasoning", "Entry_Odds", "Price", "Stake", "EV"]
        for key in expected_keys:
            if key not in last_row:
                print(f"❌ Error: Missing expected column: {key}")
                sys.exit(1)

        if last_row["Ticker"] != mock_trade['ticker']:
            print(f"❌ Error: Ticker mismatch. Expected {mock_trade['ticker']}, got {last_row['Ticker']}")
            sys.exit(1)
            
        if last_row["Status"] != mock_trade['status']:
            print(f"❌ Error: Status mismatch. Expected {mock_trade['status']}, got {last_row['Status']}")
            sys.exit(1)

    print("\n✨ SIMULATION SUCCESSFUL: High-fidelity ledger is working correctly.")

if __name__ == "__main__":
    run_simulation()
