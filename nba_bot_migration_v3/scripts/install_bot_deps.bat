@echo off
REM Install NBA bot dependencies into Python 3.11 (NOT the Hermes venv).
set PY311=C:\Users\krisk\AppData\Local\Programs\Python\Python311\python.exe
cd /d "%~dp0.."

echo Using: %PY311%
"%PY311%" -m pip install --upgrade pip
"%PY311%" -m pip install -r requirements.txt
echo.
echo Done. Verify with: scripts\run_verify_xgb.bat
