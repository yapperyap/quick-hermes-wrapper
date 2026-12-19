#!/usr/bin/env bash
# Install Hermes Overlay (contained mode - no system-wide changes).
#
#   scripts/linux/install.sh        check dependencies and make scripts executable
#   scripts/linux/install.sh --check only report what is missing; change nothing
#
# This project is self-contained: all data lives in ./data next to the project.
# Nothing is written to system locations. On Linux you need GTK 4,
# gtk4-layer-shell, python bindings, nodejs, and a Wayland compositor
# (KDE Plasma, Sway, Hyprland, etc.).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

check_only=0
while (($#)); do
    case "$1" in
        --check) check_only=1 ;;
        -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
        *) echo "install.sh: unknown option $1 (see --help)" >&2; exit 2 ;;
    esac
    shift
done

ok()   { printf '  [ok] %s\n' "$*"; }
bad()  { printf '  [!!] %s\n' "$*"; }
fixed(){ printf '  [fix] %s\n' "$*"; }
say()  { printf '%s\n' "$*"; }

say "=== Hermes Overlay install (contained) ==="
say "Project: $PROJECT_DIR"
say ""

have() { command -v "$1" >/dev/null 2>&1; }

missing=()

# Python 3
if have python3; then
    ok "python3: $(python3 --version 2>&1)"
else
    missing+=("python3")
    bad "python3: not found"
fi

# GTK4 + PyGObject introspection + gtk4-layer-shell (optional - tkinter fallback available)
if python3 -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Gtk4LayerShell","1.0"); from gi.repository import Gtk, Gtk4LayerShell' 2>/dev/null; then
    ok "PyGObject GTK4 + gtk4-layer-shell: available (full-featured backend)"
else
    bad "PyGObject GTK4 + gtk4-layer-shell: not importable (tkinter backend will be used instead)"
fi

# Node.js (MathJax renderer)
if have node; then
    ok "node: $(node --version 2>&1)"
else
    missing+=("nodejs")
    bad "nodejs: not found (math rendering will not work)"
fi

# python cairo
if python3 -c 'import cairo' 2>/dev/null; then
    ok "python cairo: available"
else
    missing+=("python-cairo")
    bad "python cairo: not importable"
fi

# python dbus-next
if python3 -c 'import dbus_next' 2>/dev/null; then
    ok "python dbus-next: available"
else
    missing+=("python-dbus-next")
    bad "python dbus-next: not importable"
fi

# python evdev (optional, for Meta+J/Meta+K hotkeys)
if python3 -c 'import evdev' 2>/dev/null; then
    ok "python evdev: available"
else
    missing+=("python-evdev (optional)")
    bad "python evdev: not importable (Meta+J / Meta+K hotkeys unavailable)"
fi

# Wayland
if [[ -n "${WAYLAND_DISPLAY:-}" ]]; then
    ok "Wayland display: $WAYLAND_DISPLAY"
else
    socket="$(find "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}" -maxdepth 1 -type s -name 'wayland-*' 2>/dev/null | sort | head -1 || true)"
    if [[ -n "$socket" ]]; then
        ok "Wayland socket found: $socket (not exported in this shell)"
    else
        missing+=("Wayland compositor")
        bad "Wayland display: not detected (overlay needs a Wayland session)"
    fi
fi

# Hermes CLI (optional)
if have hermes; then
    ok "Hermes CLI: $(command -v hermes)"
else
    missing+=("hermes CLI (optional)")
    bad "Hermes CLI: not found on PATH (overlay opens, but cannot answer questions)"
fi

# Make scripts executable
if ((!check_only)); then
    say ""
    say "Making scripts executable..."
    chmod +x "$PROJECT_DIR/scripts/linux/launcher.sh" "$PROJECT_DIR/overlay-cli" "$PROJECT_DIR/selftest.py" 2>/dev/null || true
    chmod +x "$SCRIPT_DIR"/*.sh 2>/dev/null || true
    ok "scripts are executable"
fi

# Package manager hints
if (( ${#missing[@]} > 0 )); then
    say ""
    say "Missing: ${missing[*]}"
    if command -v pacman >/dev/null 2>&1; then
        say "  Arch: sudo pacman -S --needed gtk4 gtk4-layer-shell python-gobject python-cairo python-dbus-next nodejs npm"
    elif command -v apt-get >/dev/null 2>&1; then
        say "  Debian/Ubuntu: sudo apt-get install -y gir1.2-gtk-4.0 gir1.2-gtk4layershell-1.0 gir1.2-rsvg-2.0 python3-gi python3-gi-cairo python3-cairo python3-dbus-next nodejs npm"
    elif command -v dnf >/dev/null 2>&1; then
        say "  Fedora: sudo dnf install -y gtk4 gtk4-layer-shell python3-gobject python3-cairo python3-dbus-next nodejs npm"
    fi
    say ""
    say "Install the missing packages, then run: scripts/linux/install.sh --check"
    echo "Then start with: scripts/linux/start.sh"
    exit 1
fi

say ""
echo "All dependencies present. Start with: scripts/linux/start.sh"
exit 0
