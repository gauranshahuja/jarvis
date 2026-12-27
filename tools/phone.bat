@echo off
rem Connect your Android phone to JARVIS. Run this once.
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m tools.phone
pause
