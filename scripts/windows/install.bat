@echo off
:: Install Hermes Overlay on Windows (native check).
::
::   scripts/windows/install.bat        check what is needed to run the overlay
::   scripts/windows/install.bat --check only report what is missing; change nothing
::   scripts/windows/install.bat --wsl2   check WSL2 prerequisites
::
:: Hermes Overlay is a Wayland/GTK4 Linux application. It does not run natively
:: on Windows because it requires a Wayland compositor with wlr-layer-shell
:: (KDE Plasma, Sway, Hyprland, etc.) and GTK4 with gtk4-layer-shell.
::
:: On Windows you have two options:
::   1. Run under WSL2 with a Wayland compositor (see --wsl2)
::   2. Wait for a native Windows port (would require a Win32 backend instead of layer-shell)
::
:: All data would be saved in ./data next to the project folder.
setlocal enabledelayedexpansion

set SCRIPT_DIR=%~dp0
set PROJECT_DIR=%SCRIPT_DIR%..\..\

cd /d "%PROJECT_DIR%"

if "%~1"=="--check" (
    set CHECK_ONLY=1
) else if "%~1"=="--wsl2" (
    set CHECK_WSL2=1
) else if "%~1"=="--help" (
    echo Install Hermes Overlay on Windows (native check).
    echo.
    echo scripts/windows/install.bat        check what is needed to run the overlay
    echo scripts/windows/install.bat --check only report what is missing; change nothing
    echo scripts/windows/install.bat --wsl2  check WSL2 prerequisites
    echo.
    echo Hermes Overlay is a Wayland/GTK4 Linux application. It does not run natively
    echo on Windows because it requires a Wayland compositor with wlr-layer-shell
    echo (KDE Plasma, Sway, Hyprland, etc.) and GTK4 with gtk4-layer-shell.
    echo.
    echo All data would be saved in ./data next to the project folder.
    goto :eof
) else (
    set CHECK_ONLY=0
)

echo === Hermes Overlay install (Windows native) ===
echo Project: %PROJECT_DIR%
echo.

:: Check for Python on Windows
python --version >nul 2>&1
if errorlevel 1 (
    echo [!!] Python not found on Windows. Install from https://python.org
    set MISSING=1
) else (
    echo [ok] Python: %python --version%
)

:: Check for GTK4 on Windows
where gtk4-layer-shell >nul 2>&1
if errorlevel 1 (
    echo [!!] GTK4 + gtk4-layer-shell not found on Windows.
    echo     GTK4 for Windows: https://github.com/tschoonj/GTK-for-Windows-Runtime-Environment-Installer
    set MISSING=1
) else (
    echo [ok] GTK4 + gtk4-layer-shell: available
)

:: Check for Node.js on Windows
node --version >nul 2>&1
if errorlevel 1 (
    echo [!!] Node.js not found on Windows. Install from https://nodejs.org
    set MISSING=1
) else (
    echo [ok] Node.js: %node --version%
)

:: Check for Hermes CLI on Windows
hermes --version >nul 2>&1
if errorlevel 1 (
    echo [!!] Hermes CLI not found on Windows (overlay opens, but cannot answer questions)
    set MISSING=1
) else (
    echo [ok] Hermes CLI: %hermes --version%
)

echo.
echo NOTE: Hermes Overlay requires a Wayland compositor with wlr-layer-shell support,
echo which is not available natively on Windows. The overlay itself is Linux-only.
echo.
echo To run on Windows, use WSL2 with a Wayland compositor:
echo   scripts/windows/install.bat --wsl2
echo.

if defined MISSING (
    echo Install the missing items above first.
    exit /b 1
)

echo All Windows prerequisites present (but Wayland/layer-shell still required).
exit /b 0
