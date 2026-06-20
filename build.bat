@echo off
rem Build JARVIS into a standalone app -> dist\JARVIS\JARVIS.exe
cd /d "%~dp0"
echo Building JARVIS.exe ... this takes a few minutes.
".venv\Scripts\pyinstaller.exe" --noconfirm jarvis.spec
echo.
if exist "dist\JARVIS\JARVIS.exe" (
  echo DONE.  Run:  dist\JARVIS\JARVIS.exe
) else (
  echo Build failed - see the messages above.
)
pause
