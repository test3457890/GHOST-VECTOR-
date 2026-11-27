@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   WARNING: DESTRUCTIVE RESET
echo ==================================================
echo This will stop GHOST VECTOR and DELETE all local scores,
echo contestant accounts, submissions, and generated telemetry files.
echo.
set /p CONFIRM="Type YES to confirm reset: "
if /i not "%CONFIRM%"=="YES" (
    echo Reset cancelled.
    pause
    exit /b 0
)

call "%~dp0Stop-GHOST-VECTOR.bat"
if exist "data" (
    rmdir /s /q "data"
    echo Cleared local data\ directory.
)
docker compose down -v >nul 2>&1
echo Reset complete. Run Start-GHOST-VECTOR.bat to start fresh.
pause
