@echo off
REM Run NBA hybrid master with Python 3.11 + xgboost (recommended for local runs).
set PY311=C:\Users\krisk\AppData\Local\Programs\Python\Python311\python.exe
cd /d "%~dp0.."

set KALSHI_PRIVATE_KEY_PATH=C:\Users\krisk\Desktop\kalshi_private_key.txt
set KALSHI_ENVIRONMENT=live
set NSI_MOCK_MODE=0
set NSI_PAPER_MODE=1
set NSI_LIVE_TRADING=0

echo Using: %PY311%
"%PY311%" nba_hybrid_master.py
