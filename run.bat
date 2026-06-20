@echo off
rem J.A.R.V.I.S. — offline voice assistant
cd /d "%~dp0"
".venv\Scripts\python.exe" jarvis.py %*
pause
