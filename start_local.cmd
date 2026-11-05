@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 exit /b 1

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\fix_local_postgres_permissions.ps1"
if errorlevel 1 (
    echo.
    echo Startup stopped. Read the error above.
    pause
    exit /b 1
)

"%~dp0.venv\Scripts\python.exe" "%~dp0manage.py" runserver 127.0.0.1:8000
if errorlevel 1 (
    echo.
    echo Server stopped with an error. Read the message above.
    pause
    exit /b 1
)
