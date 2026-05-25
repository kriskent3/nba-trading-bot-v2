
import os
import sys
import asyncio
import pandas as pd
from datetime import datetime, timezone
import pytz

# Add project dir to path
sys.path.append(r'C:\Users\krisk\Desktop\NBA_BOT_FINAL\NBA_BOT_FOR_TRANSFER')

from nba_hybrid_master import (
    log_to_segregated_ledger, 
    TradeLogEntry,
    execute_hybrid_strategy,
    CENTRAL_TZ
)
from kalshi_connector import KalshiClient
from odds_scout import OddsScout

async def run_test_cycle():
    print("🚀 STARTING LIVE ENGINE TEST DRIVE...")
    print("--------------------------------------------------")
    
    try:
        kalshi = KalshiClient()
        scout = OddsScout()
        
        test_balance = 1000.00
        print(f"[TEST] Initial Test Balance: ${test_balance:.2f}")
        
        # price = Kalshi YES cents (1–99), not American odds
        # 1. Test a REJECTED trade (Slippage)
        print("\n🔍 SCANNING: KXNBA-REJECT-ML (Prob: 0.45)")
        reject_game = {"ticker": "KXNBA-REJECT-ML", "ai_prob": 0.45, "price": 55, "type": "ML"}
        decision, error = execute_hybrid_strategy(reject_game, test_balance, market_type="ML")
        if error: print(f"❌ REJECTED: {error}")
        
        # 2. Test an ACCEPTED trade (The Golden Trade)
        print("\n🔍 SCANNING: KXNBA-GOLDEN-ML (Prob: 0.99)")
        gold_game = {"ticker": "KXNBA-GOLDEN-ML", "ai_prob": 0.99, "price": 52, "type": "ML"}
        decision, error = execute_hybrid_strategy(gold_game, test_balance, market_type="ML")
        
        if error:
            print(f"❌ REJECTED: {error}")
        else:
            print(f"✅ ACCEPTED: {decision['Type']} at ${gold_game['price']/100:.2f}")
            print(f"💰 SIMULATING TRADE EXECUTION & WIN...")
            
            status = "WIN"
            reasoning = "High EV / Golden Trade"
            price = gold_game['price'] / 100
            entry_odds = price
            stake = decision['Stake']
            ev = decision['EV']
            count = decision.get('Count', int(stake / price) if price else 0)
            profit = count * (1.0 - price)
            new_balance = test_balance + profit
            
            entry = TradeLogEntry(
                ticker=gold_game['ticker'],
                bet_type=gold_game['type'],
                status=status,
                reasoning=reasoning,
                entry_odds=entry_odds,
                price=price,
                stake=stake,
                ev=ev,
                current_balance=test_balance
            )
            log_to_segregated_ledger(entry)
            print(f"[TEST] New Running Balance: ${new_balance:.2f}")

    except Exception as e:
        print(f"💥 TEST FAILED: {e}")
        import traceback
        traceback.print_exc()

    print("\n--------------------------------------------------")
    print("🚀 TEST DRIVE COMPLETE.")

if __name__ == '__main__':
    asyncio.run(run_test_cycle())
