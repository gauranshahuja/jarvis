@echo off
rem Enrol your face so JARVIS recognises you. Run this once.
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m tools.enroll_face
pause
