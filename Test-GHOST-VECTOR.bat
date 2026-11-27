@echo off
setlocal
cd /d "%~dp0"

echo Running GHOST VECTOR automated test suite and security scan...
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
)

".venv\Scripts\python.exe" -m pytest -v
if errorlevel 1 (
    echo TESTS FAILED!
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m bandit -r app tools
if errorlevel 1 (
    echo BANDIT SCAN FAILED!
    pause
    exit /b 1
)

echo All tests and security checks passed!
pause
