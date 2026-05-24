@echo off
REM One paper scan cycle: set env and run master (Ctrl+C after first scan completes).
set PY311=C:\Users\krisk\AppData\Local\Programs\Python\Python311\python.exe
cd /d "%~dp0.."
set KALSHI_PRIVATE_KEY_PATH=C:\Users\krisk\Desktop\kalshi_private_key.txt
set KALSHI_ENVIRONMENT=live
set NSI_MOCK_MODE=0
set NSI_PAPER_MODE=1
set NSI_LIVE_TRADING=0
set NSI_LIVE_MAX_CONTRACTS=1
set NSI_MAX_ORDERS_PER_SCAN=1
echo Using: %PY311%
"%PY311%" nba_hybrid_master.py
