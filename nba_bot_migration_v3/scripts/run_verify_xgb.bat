@echo off
set PY311=C:\Users\krisk\AppData\Local\Programs\Python\Python311\python.exe
cd /d "%~dp0.."
echo Using: %PY311%
"%PY311%" scripts\verify_statistical_observer.py
pause
