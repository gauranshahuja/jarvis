@echo off
rem Build JARVIS into a standalone app -> dist\JARVIS\JARVIS.exe
cd /d "%~dp0"
".venv\Scripts\python.exe" -c "" >nul 2>&1
if errorlevel 1 (
  echo JARVIS is not set up on this PC yet. Run setup.bat first.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\pyinstaller.exe" (
  echo Installing PyInstaller, which makes the exe ...
  ".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check pyinstaller
)
echo Building JARVIS.exe ... this takes a few minutes.
".venv\Scripts\python.exe" -m PyInstaller --noconfirm jarvis.spec
echo.
if exist "dist\JARVIS\JARVIS.exe" (
  echo DONE.  Run:  dist\JARVIS\JARVIS.exe
) else (
  echo Build failed - see the messages above.
)
pause
