@echo off
cd /d "%~dp0"

echo ============================================================
echo   TranscriptAI - Multi-Agent Speech and Sales Intelligence
echo ============================================================
echo.

REM 1. Check Python
python --version >nul 2>&1
if errorlevel 1 goto NO_PYTHON

REM 2. Check Virtual Environment
if exist ".venv\Scripts\activate.bat" goto ACTIVATE_VENV
echo [!] Virtual environment (.venv) not found.
echo [+] Creating Python virtual environment (.venv)...
python -m venv .venv
if errorlevel 1 goto VENV_FAILED
echo [OK] Virtual environment created successfully.

:ACTIVATE_VENV
echo [+] Activating virtual environment...
call .venv\Scripts\activate.bat

REM 3. Install Dependencies if needed
if exist ".venv\installed.flag" goto CHECK_ENV
echo [+] Installing required Python packages from requirements.txt...
pip install -r requirements.txt
if errorlevel 1 goto PIP_FAILED
echo installed > .venv\installed.flag
echo [OK] Dependencies installed successfully.

:CHECK_ENV
REM 4. Copy .env.example if .env does not exist
if not exist ".env" if exist ".env.example" copy .env.example .env >nul

REM 5. Ensure runtime folders exist
if not exist "uploads\" mkdir uploads
if not exist "exports\" mkdir exports
if not exist "logs\" mkdir logs
if not exist "models\" mkdir models

REM 6. Launch Application
echo.
echo ============================================================
echo   Starting TranscriptAI Server...
echo   Web UI available at: http://localhost:8004
echo   Press Ctrl+C in this window to stop the server.
echo ============================================================
echo.

python main.py
goto END

:NO_PYTHON
echo [X] Python is not installed or not in system PATH!
echo     Please install Python 3.11+ and try again.
pause
exit /b 1

:VENV_FAILED
echo [X] Failed to create virtual environment.
pause
exit /b 1

:PIP_FAILED
echo [X] Failed to install dependencies. Check your internet connection.
pause
exit /b 1

:END
pause
