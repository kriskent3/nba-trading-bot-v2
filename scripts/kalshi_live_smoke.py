import os
import json
from datetime import datetime
from kalshi_connector import KalshiClient
from nsi.config import NSI_PAPER_MODE, NSI_MOCK_MODE

def run_smoke_test():
    print(f"--- KALSHI LIVE SMOKE TEST ---")
    print(f"NSI_PAPER_MODE={NSI_PAPER_MODE}")
    print(f"NSI_MOCK_MODE={NSI_MOCK_MODE}")
    
    client = KalshiClient()
    print(f"Client mock_mode={client.mock_mode} environment={client.environment}")
    
    try:
        balance = client.get_balance()
        equity = client.get_total_equity()
        print(f"Cash balance: ${balance:,.2f}" if isinstance(balance, (int, float)) else f"Cash balance: ${balance if balance is not None else 'ERROR'}")
        print(f"Total equity: ${equity:,.2f}" if isinstance(equity, (int, float)) else f"Total equity: ${equity if equity is not None else 'ERROR'}")
        if balance is not None and balance <= 0 and equity and equity > 0:
            print("[WARN] Cash is $0 but equity > 0 — positions may be fully deployed.")

        positions = client.get_positions()
        pos_count = len(positions.get("market_positions", [])) if isinstance(positions, dict) else 0
        print(f"Open positions: {pos_count}")

        markets = client.get_open_nba_markets()
        print(f"Found {len(markets)} open NBA markets (series KXNBA).")
        
        if markets:
            print("Sample market:")
            m = markets[0]
            print(f"  Ticker: {m.get('ticker')}")
            print(f"  Yes Bid: {m.get('yes_bid')}")
            print(f"  Yes Ask: {m.get('yes_ask')}")
            print(f"  Title: {m.get('event_title')}")
            
            # Sample order attempt (READ ONLY - should not actually place if mock or paper)
            # Actually, the requirement says "NO place_order in smoke"
            # but also "sample yes_bid/yes_ask" which we did.
            
    except Exception as e:
        print(f"SMOKE TEST FAILED: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    run_smoke_test()
