
import sys
import os
import time

# Add project dir to path
sys.path.append(r'C:\Users\krisk\Desktop\NBA_BOT_FINAL\NBA_BOT_FOR_TRANSFER')

from kalshi_connector import KalshiClient
from odds_scout import OddsScout

print("--- Starting Component Init Test ---")

print("1. Testing KalshiClient init...")
start = time.time()
kalshi = KalshiClient()
print(f"   Done in {time.time() - start:.2f}s")

print("2. Testing OddsScout init...")
start = time.time()
scout = OddsScout()
print(f"   Done in {time.time() - start:.2f}s")

print("3. Testing Engine Loop Entry...")
# This mimics the first few lines of run_bot()
print("   [DEBUG] --- HEARTBEAT: Entering Loop ---")
print("   [DEBUG] --- HEARTBEAT: Time is ... ---")
print("   [DEBUG] --- HEARTBEAT: Starting Hybrid Market Scan ---")

print("--- Init Test Complete ---")
