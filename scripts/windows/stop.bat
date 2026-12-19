@echo off
:: Stop Hermes Overlay on Windows (native).
::
::   scripts/windows/stop.bat          stop the running overlay
::
:: The overlay runs as a foreground window. Press Escape or close the window
:: to stop it. This script attempts to stop any running launch.py process.
setlocal enabledelayedexpansion

set SCRIPT_DIR=%~dp0
set PROJECT_DIR=%SCRIPT_DIR%..\..\

cd /d "%PROJECT_DIR%"

tasklist /FI "IMAGENAME eq python.exe" /FO CSV 2>nul | findstr /i "launch.py" >nul
if errorlevel 1 (
    echo Hermes Overlay does not appear to be running.
    echo (If it is running as a window, press Escape or close it to stop.)
    exit /b 0
)

taskkill /F /IM python.exe /FI "WINDOWTITLE eq *Hermes*" >nul 2>&1
echo Hermes Overlay stopped.
exit /b 0
