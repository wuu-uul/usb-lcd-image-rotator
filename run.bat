@echo off
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
    echo The virtual environment is missing.
    echo In PowerShell, run these commands from this folder:
    echo   py -3.11 -m venv .venv
    echo   .\.venv\Scripts\python.exe -m pip install -r requirements.txt --no-cache-dir
    echo See README.md for details.
    pause
    exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0image_rotator.py"
