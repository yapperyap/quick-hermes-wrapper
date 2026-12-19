@echo off
:: Show Hermes Overlay status on Windows (native).
::
::   scripts/windows/status.bat          print whether the overlay is running
setlocal enabledelayedexpansion

set SCRIPT_DIR=%~dp0
set PROJECT_DIR=%SCRIPT_DIR%..\..\

cd /d "%PROJECT_DIR%"

tasklist /FI "IMAGENAME eq python.exe" /FO CSV 2>nul | findstr /i "launch.py" >nul
if errorlevel 1 (
    echo Hermes Overlay is not running.
    exit /b 3
)
echo Hermes Overlay is running.
exit /b 0
