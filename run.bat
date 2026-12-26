@echo off
rem J.A.R.V.I.S. --- offline voice assistant
cd /d "%~dp0"
".venv\Scripts\python.exe" -c "" >nul 2>&1
if errorlevel 1 (
  echo JARVIS is not set up on this PC yet. Run setup.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" main.py %*
pause
