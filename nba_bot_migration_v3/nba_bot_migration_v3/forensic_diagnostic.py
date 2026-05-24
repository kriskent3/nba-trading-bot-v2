import requests
import json
import os
import pytz
from datetime import datetime, timedelta
from kalshi_connector import KalshiClient
from nba_hybrid_master import EASTERN_TZ, MIN_EV_ML, MIN_EV_SPREAD, MAX_SLIPPAGE_TOLERANCE, TARGET_SPREAD

def forensic_diagnostic():
    print("=== NBA ALPHA BOT: PRODUCTION FORENSIC DIAGNOSTIC ===")
    
    # 1. Timezone Check
    print("\n[1] Timezone & Clock Audit:")
    now_utc = datetime.utcnow()
    now_et = datetime.now(EASTERN_TZ)
    print(f" -> System UTC Time:   {now_utc.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f" -> Bot Eastern Time:  {now_et.strftime('%Y-%m-%d %H:%M:%S %p')}")
    print(f" -> Today (Bot Date):  {now_et.date()}")
    
    # 2. Parameter Dump
    print("\n[2] Live Parameter Dump:")
    print(f" -> MIN_EV_ML:         {MIN_EV_ML}")
    print(f" -> MIN_EV_SPREAD:     {MIN_EV_SPREAD}")
    print(f" -> TARGET_SPREAD:     {TARGET_SPREAD}")
    print(f" -> SLIPPAGE_CAP:      {MAX_SLIPPAGE_TOLERANCE}")
    
    # 3. Strategy Analysis
    print("\n[3] Strategy Engine Verification:")
    from nba_hybrid_master import OddsScout
    scout = OddsScout()
    if hasattr(scout, 'get_adjusted_probability'):
        print(" -> STATUS: Alpha Adjuster v2 detected (INTELLIGENT MODE)")
    else:
        print(" -> STATUS: Consensus Scout v1 detected (BLIND MODE)")
    
    # 4. Recent Trade Autopsy
    print("\n[4] Recent Trade Autopsy (Last 60 Minutes):")
    kalshi = KalshiClient()
    try:
        fills = kalshi.get_fills()
        one_hour_ago = datetime.utcnow() - timedelta(hours=1)
        
        recent_fills = []
        for f in fills:
            created_time = datetime.strptime(f['created_time'], "%Y-%m-%dT%H:%M:%S.%fZ")
            if created_time > one_hour_ago and "KXNBA" in f['ticker']:
                recent_fills.append(f)
        
        if not recent_fills:
            print(" -> No KXNBA trades found in the last 60 minutes.")
        else:
            for f in recent_fills:
                print(f" -> TRADE DETECTED: {f['ticker']}")
                print(f"    - Time (UTC): {f['created_time']}")
                print(f"    - Price:      ${f['yes_price_dollars']}")
                print(f"    - Side:       {f['side']}")
                
                # Check why it traded
                ticker = f['ticker']
                parts = ticker.split('-')
                if len(parts) >= 2:
                    date_str = parts[1][:7]
                    event_date = datetime.strptime(date_str, "%y%b%d").date()
                    print(f"    - Event Date: {event_date}")
                    print(f"    - Matchup Check: {'PASSED' if event_date == now_et.date() else 'FAILED (Timezone Misalignment)'}")

    except Exception as e:
        print(f" -> Error fetching fills: {e}")

if __name__ == "__main__":
    forensic_diagnostic()
