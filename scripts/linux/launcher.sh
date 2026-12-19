#!/usr/bin/env bash
# launcher.sh - Start screen-overlay with proper environment.
# Resolves the project directory from its own location so the folder can be
# copied anywhere and run without installation.
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PROJECT_DIR="$(cd "$HERE/../.." && pwd)"
cd "$PROJECT_DIR"

# Export Wayland env (sensible defaults; start.sh already detects the display)
export WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-1}"
export DISPLAY="${DISPLAY:-:1}"
export XDG_CURRENT_DESKTOP="${XDG_CURRENT_DESKTOP:-KDE}"
export XDG_SESSION_TYPE="${XDG_SESSION_TYPE:-wayland}"

# Preload gtk4-layer-shell so it binds before libwayland-client.
# Allow overriding via HERMES_OVERLAY_LAYER_SHELL; fall back to the system path.
export LD_PRELOAD="${HERMES_OVERLAY_LAYER_SHELL:-/usr/lib/libgtk4-layer-shell.so}"

# Prefer a python with GTK bindings; fall back to system python3.
PYTHON=""
for candidate in "$VIRTUAL_ENV/bin/python" "$VIRTUAL_ENV/bin/python3" /usr/bin/python3 /usr/local/bin/python3; do
    if [[ -x "$candidate" ]] && "$candidate" -c 'import gi; gi.require_version("Gtk4LayerShell","1.0")' 2>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done
if [[ -z "$PYTHON" ]]; then
    echo "ERROR: gtk4-layer-shell python bindings not found." >&2
    echo "Install: sudo pacman -S gtk4-layer-shell python-gobject (Arch)" >&2
    echo "         or: sudo apt-get install -y gir1.2-gtk4layershell-1.0 python3-gi (Debian/Ubuntu)" >&2
    echo "         or: sudo dnf install -y gtk4-layer-shell python3-gobject (Fedora)" >&2
    exit 1
fi

exec "$PYTHON" "$PROJECT_DIR/overlay.py" "$@"
