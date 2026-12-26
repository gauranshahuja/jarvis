@echo off
rem Enroll your voice so JARVIS recognises only you. Run this once.
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m tools.enroll_voice
pause
