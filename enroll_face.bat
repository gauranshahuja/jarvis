@echo off
rem Enrol your face so JARVIS recognises you. Run this once.
cd /d "%~dp0"
".venv\Scripts\python.exe" enroll_face.py
pause
