@echo off
cd /d "%~dp0"

echo ============================================================
echo   TranscriptAI - Local Model Download Assistant
echo ============================================================
echo.

if exist ".venv\Scripts\activate.bat" goto ACTIVATE_VENV
echo [!] Virtual environment (.venv) not found.
echo [+] Creating virtual environment...
python -m venv .venv
if errorlevel 1 goto VENV_FAILED

:ACTIVATE_VENV
echo [+] Activating virtual environment...
call .venv\Scripts\activate.bat

echo [+] Launching model downloader...
python scripts\download_models.py %*
goto END

:VENV_FAILED
echo [X] Failed to create virtual environment. Ensure Python 3.11+ is installed.
pause
exit /b 1

:END
echo.
pause
