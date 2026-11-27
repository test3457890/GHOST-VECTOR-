@echo off
setlocal
cd /d "%~dp0"

echo Stopping GHOST VECTOR...
if exist "data\server.pid" (
    set /p GVPID=<data\server.pid
    taskkill /PID %GVPID% /F >nul 2>&1
    del /q "data\server.pid" >nul 2>&1
    echo Local Python server stopped.
) else (
    echo No local server PID file found.
)

docker compose ps -q ghost-vector >nul 2>&1
if not errorlevel 1 (
    docker compose down >nul 2>&1
    echo Docker container stopped (if running).
)

echo Done.
