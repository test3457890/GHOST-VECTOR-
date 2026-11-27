@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   GHOST VECTOR // SPACE-THEMED CTF LAUNCHER
echo ==================================================

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating Python virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo ERROR: Python 3 is required. Install Python 3.11+ and retry.
        pause
        exit /b 1
    )
    echo [2/3] Installing dependencies...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
    ".venv\Scripts\python.exe" -m pip install -r app\requirements.txt
) else (
    echo [1/3] Virtual environment ready.
)

if exist "data\server.pid" (
    echo GHOST VECTOR may already be running. Stopping previous instance...
    call "%~dp0Stop-GHOST-VECTOR.bat" >nul 2>&1
)

echo [3/3] Starting GHOST VECTOR Mission Control on http://127.0.0.1:8080 ...
start "GHOST VECTOR Server" ".venv\Scripts\python.exe" tools\run_local.py
timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:8080/board"
echo.
echo GHOST VECTOR is running!
echo - Mission Board: http://127.0.0.1:8080/board
echo - Recovery Terminal: http://127.0.0.1:8080/
echo - Check the "GHOST VECTOR Server" window for initial Admin credentials if first run.
echo.
pause
