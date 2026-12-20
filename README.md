# Quick Hermes Wrapper

A small translucent question bar that sits at the bottom of your screen. Ask Hermes a question, get an answer in a click-through overlay. Works on Linux (GTK4/layer-shell), Windows, and macOS (tkinter backend — no Wayland required).

## Features

- **Cross-platform:** GTK4/layer-shell on Linux Wayland; tkinter on Windows/macOS/Linux
- **Portable:** all data (chats, settings, history) lives in `./data` next to the project — copy the folder and go
- **Three opacity controls:** answer text, prompt input area, and settings buttons — each independently adjustable 0–100%
- **Drag to reposition:** grab the bar and move it anywhere on screen
- **Question history:** Up/Down recall previous questions in the input bar
- **Keybindings:** fully configurable global shortcuts (Plasma on Linux, native on Windows/macOS)
- **Math rendering:** local MathJax for equations, no API calls
- **No account required:** uses your existing Hermes CLI sign-in

## Quick Start

### Linux / macOS

```bash
# GTK4/layer-shell backend (full-featured, Wayland required)
scripts/linux/install.sh              # check dependencies
scripts/linux/start.sh                # start the overlay
scripts/linux/start.sh --stop         # quit it
scripts/linux/start.sh --status       # check if running
scripts/linux/start.sh --prompt       # open the question bar

# Or the lightweight tkinter backend (no Wayland needed)
python launch.py
```

### Windows

```cmd
scripts/windows/install.bat           # check prerequisites
scripts/windows/start.bat             # start the overlay (tkinter backend)
scripts/windows/stop.bat              # stop the overlay
scripts/windows/status.bat            # check if running
```

No WSL required on Windows — the tkinter backend runs natively.

### First-time setup on a new system

Copy the whole folder to the target machine, then run:

```bash
scripts/linux/install.sh --check      # Linux/macOS
scripts/windows/install.bat           # Windows
scripts/linux/start.sh                # Linux/macOS
scripts/windows/start.bat             # Windows
```

All chats, settings, and history are saved in `./data/` inside the project folder. Nothing is written to system locations unless you explicitly run the installer.

## Backends

| Platform | Default Backend | Requirements |
|---|---|---|
| Linux (Wayland) | GTK4 / layer-shell | GTK4, gtk4-layer-shell, python-gobject, nodejs |
| Linux (no Wayland) | tkinter | Python 3, tkinter (stdlib), nodejs |
| Windows | tkinter | Python 3, tkinter (stdlib), nodejs |
| macOS | tkinter | Python 3, tkinter (stdlib), nodejs |

The launcher (`launch.py`) auto-selects: GTK4 on Linux if available, otherwise tkinter.

## Keybindings

The overlay registers global shortcuts while running:

| Action | Default | How to change |
|---|---|---|
| Ask Hermes (open bar with history) | Meta+Shift+B | Keybindings window (K button in settings) |
| Ask Hermes without history | Ctrl+Meta+Shift+B | Keybindings window |
| Show last answer | Meta+J | Keybindings window |
| Hide overlay | Meta+K | Keybindings window |
| Open preferences | (none) | Keybindings window |
| Quit overlay | (none) | Keybindings window |
| Dismiss visible overlay | Escape | Built-in |

Open the Keybindings window by clicking **K** in the settings gear, or run `overlay-cli --keybindings` (Linux) / `python overlay-cli --keybindings` (Windows/macOS). Custom keys are saved in `shortcuts.json` inside your `./data/` folder.

## Portability

Everything is contained in the project folder:

- `./data/config/` — settings (`appearance.json`), shortcuts (`shortcuts.json`)
- `./data/state/` — chat sessions (`sessions.json`), query history (`query-history.json`)

Copy the entire folder to another machine and run `scripts/linux/install.sh` or `scripts/windows/install.bat`. No system-wide installation, no service files, nothing written outside `./data/` unless you explicitly run the system installer.

## Transparency Settings

Three opacity controls are independent:

- **Answer text opacity** — the chat answer area (default 32%, nearly invisible)
- **Prompt input area opacity** — the question input field background (default 70%)
- **Settings button opacity** — the settings gear and control buttons (default 100%)

Each can be set from 0% (fully transparent) to 100% (fully opaque) in Preferences. Changes apply immediately.

## System Installation (Linux only)

For a full system install on Linux (creates a systemd user service, app menu entry, etc.):

```bash
projectscripts/install.sh --appimage   # install the built AppImage
projectscripts/install.sh --source     # install from source checkout
projectscripts/repair.sh               # diagnose and fix
projectscripts/uninstall.sh            # remove everything
```

The AppImage bundles its own GTK 4, gtk4-layer-shell, Python, librsvg, and Node, so the host only needs glibc 2.39+, graphics drivers, fontconfig, and a Wayland compositor with layer-shell (KDE Plasma, Sway, Hyprland, etc.).

## Building the AppImage

```bash
packaging/build-appimage.sh           # needs Docker
```

## Development

```bash
python -m unittest discover -v        # run tests (Wayland tests need isolated display)
```

## License

MIT
