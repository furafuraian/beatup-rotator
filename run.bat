@echo off
cd /d "%~dp0"
python magnifier.py
if errorlevel 1 (
    echo.
    echo Something went wrong. Make sure Python is installed and you ran:
    echo     pip install mss pillow
    echo.
    pause
)
