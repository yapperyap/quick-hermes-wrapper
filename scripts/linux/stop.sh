#!/usr/bin/env bash
# Stop Hermes Overlay (contained mode).
#
#   scripts/linux/stop.sh          quit the overlay
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
HERE="$PROJECT_DIR"

export HERMES_OVERLAY_DATA_DIR="$HERE/data"

control() { "$PROJECT_DIR/overlay-cli" "$@"; }
running() { control --state >/dev/null 2>&1; }

if ! running; then echo "Hermes Overlay is not running."; exit 0; fi
control --quit
for _ in $(seq 50); do running || { echo "Hermes Overlay stopped."; exit 0; }; sleep 0.2; done
echo "Hermes Overlay did not stop within 10 seconds." >&2; exit 1
