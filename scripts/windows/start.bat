@echo off
:: Start Hermes Overlay on Windows (native, no WSL required).
::
::   scripts/windows/start.bat                 start the overlay in the background
::   scripts/windows/start.bat --stop          quit it
::   scripts/windows/start.bat --status        print whether it runs
::   scripts/windows/start.bat --prompt        open the question bar
::
:: Uses the cross-platform tkinter backend - no Wayland or WSL needed.
:: All data is saved in ./data next to the project folder.
setlocal enabledelayedexpansion

set SCRIPT_DIR=%~dp0
set PROJECT_DIR=%SCRIPT_DIR%..\..\

cd /d "%PROJECT_DIR%"

python launch.py %*
exit /b %errorlevel%
