@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Geen lokale BRON-installatie gevonden.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -B "stop_bron.py"
if errorlevel 1 pause
