@echo off
rem Set JARVIS up: packages, speech models, voice, hologram files. Safe to repeat.
cd /d "%~dp0"
set PYTHONUTF8=1
py -3.13 tools\install.py %*
if errorlevel 103 py -3 tools\install.py %*
pause
