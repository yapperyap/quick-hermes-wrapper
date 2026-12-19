#!/usr/bin/env bash
# Hermes Overlay: portable launcher. Runs the app without installing anything.
#
#   scripts/linux/start.sh                 start the overlay in the background (or open the question bar
#                                          if it is already running)
#   scripts/linux/start.sh --stop          quit it
#   scripts/linux/start.sh --status        print whether it runs, and its state
#   scripts/linux/start.sh --foreground    run in this terminal (Ctrl+C quits)
#   scripts/linux/start.sh --prompt | --prompt-clean | --preferences | --keybindings | --show | --hide | --state
#                                          control the running overlay
#
# Options (before the command):
#   --appimage FILE   use this AppImage (default: next to the project, or in dist/)
#   --source          run the Python sources with system GTK instead of the AppImage
#   --data DIR        keep chats, history and settings in DIR (default: ./data next to the project)
#   --home-data       use the normal per-user folders instead, shared with an installed copy
#
# Nothing is written outside the data folder: no service, menu entry or launcher is created.
# The keyboard shortcuts are registered with Plasma while the overlay runs and released on quit.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
HERE="$PROJECT_DIR"
APPIMAGE_FILE=""
MODE=""
DATA="$HERE/data"
COMMAND="start"
CONTROL=()
PYTHON=""

while (($#)); do
    case "$1" in
        --appimage) APPIMAGE_FILE="$(readlink -f "${2:?--appimage needs a file}")"; MODE=appimage; shift 2 ;;
        --source) MODE=source; shift ;;
        --data) DATA="$(mkdir -p "${2:?--data needs a folder}" && cd "$2" && pwd)"; shift 2 ;;
        --home-data) DATA=""; shift ;;
        --stop|--quit) COMMAND=stop; shift ;;
        --status) COMMAND=status; shift ;;
        --foreground) COMMAND=foreground; shift ;;
        --prompt|--open|--prompt-clean|--preferences|--keybindings|--show|--hide|--toggle|--state) COMMAND=control; CONTROL+=("$1"); shift ;;
        --text) COMMAND=control; CONTROL+=("$@"); break ;;
        -h|--help) sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "start.sh: unknown option $1 (see --help)" >&2; exit 2 ;;
    esac
done

if [[ -z "$MODE" ]]; then
    for candidate in "$HERE/HermesOverlay-x86_64.AppImage" "$HERE/dist/HermesOverlay-x86_64.AppImage"; do
        if [[ -f "$candidate" ]]; then APPIMAGE_FILE="$candidate"; MODE=appimage; break; fi
    done
    [[ -n "$MODE" ]] || MODE=source
fi
if [[ "$MODE" == source && ! -f "$HERE/overlay.py" ]]; then
    echo "start.sh: no HermesOverlay-x86_64.AppImage next to the project and no sources to run." >&2
    exit 1
fi

# --- locate a python with GTK4 layer-shell bindings -------------------------
if [[ "$MODE" == source ]]; then
    for candidate in "$VIRTUAL_ENV/bin/python" "$VIRTUAL_ENV/bin/python3" /usr/bin/python3 /usr/local/bin/python3 python3; do
        if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import gi; gi.require_version("Gtk4LayerShell","1.0")' 2>/dev/null; then
            PYTHON="$candidate"
            break
        fi
    done
    if [[ -z "$PYTHON" ]]; then
        echo "start.sh: no python with GTK4 layer-shell bindings found." >&2
        exit 1
    fi
fi

if [[ -n "$DATA" ]]; then
    mkdir -p -m 700 "$DATA"
    export HERMES_OVERLAY_DATA_DIR="$DATA"
else
    unset HERMES_OVERLAY_DATA_DIR
fi
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
if [[ -z "${WAYLAND_DISPLAY:-}" ]]; then
    socket="$(find "$XDG_RUNTIME_DIR" -maxdepth 1 -type s -name 'wayland-*' 2>/dev/null | sort | head -1)"
    [[ -n "$socket" ]] && export WAYLAND_DISPLAY="${socket##*/}"
fi

appimage() {
    if [[ -z "${HERMES_OVERLAY_EXTRACT:-}" ]] && ! "$APPIMAGE_FILE" --version >/dev/null 2>&1; then
        export APPIMAGE_EXTRACT_AND_RUN=1 HERMES_OVERLAY_EXTRACT=1     # no FUSE: unpack to a temp dir
    fi
    "$APPIMAGE_FILE" "$@"
}
run_app() {        # in the foreground
    if [[ "$MODE" == appimage ]]; then
        chmod +x "$APPIMAGE_FILE" 2>/dev/null || true
        appimage --service
    else
        LD_PRELOAD="${HERMES_OVERLAY_LAYER_SHELL:-/usr/lib/libgtk4-layer-shell.so}" exec "$PYTHON" "$HERE/overlay.py"
    fi
}
control() {
    if [[ "$MODE" == appimage ]]; then appimage "$@"; else "$PYTHON" "$HERE/overlay-cli" "$@"; fi
}
running() { control --state >/dev/null 2>&1; }

case "$COMMAND" in
    control)
        exec_args=("${CONTROL[@]}")
        if ! running; then echo "Hermes Overlay is not running. Start it with $0" >&2; exit 1; fi
        control "${exec_args[@]}" ;;
    status)
        if running; then echo "Hermes Overlay is running ($MODE, data: ${DATA:-per-user folders})."; control --state
        else echo "Hermes Overlay is not running."; exit 3; fi ;;
    stop)
        if ! running; then echo "Hermes Overlay is not running."; exit 0; fi
        control --quit
        for _ in $(seq 50); do running || { echo "Hermes Overlay stopped."; exit 0; }; sleep 0.2; done
        echo "Hermes Overlay did not stop within 10 seconds." >&2; exit 1 ;;
    foreground)
        if running; then echo "Hermes Overlay is already running; use $0 --stop first." >&2; exit 1; fi
        run_app ;;
    start)
        if running; then
            echo "Hermes Overlay is already running; opening the question bar."
            control --open; exit 0
        fi
        log="${DATA:-${XDG_STATE_HOME:-$HOME/.local/state}/hermes-overlay}/overlay.log"
        mkdir -p "$(dirname "$log")"
        args=()
        if [[ "$MODE" == source ]]; then args+=(--source); else args+=(--appimage "$APPIMAGE_FILE"); fi
        if [[ -n "$DATA" ]]; then args+=(--data "$DATA"); else args+=(--home-data); fi
        setsid "$0" "${args[@]}" --foreground >"$log" 2>&1 < /dev/null &
        for _ in $(seq 100); do
            if running; then
                echo "Hermes Overlay is running ($MODE). Press Meta+Shift+B to ask Hermes."
                echo "Data: ${DATA:-per-user folders}   Log: $log   Stop: $0 --stop"
                exit 0
            fi
            sleep 0.2
        done
        echo "Hermes Overlay did not start; see $log" >&2
        tail -5 "$log" >&2 || true
        exit 1 ;;
esac
