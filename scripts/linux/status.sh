#!/usr/bin/env bash
# Show Hermes Overlay status (contained mode).
#
#   scripts/linux/status.sh          print whether the overlay is running
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
HERE="$PROJECT_DIR"

export HERMES_OVERLAY_DATA_DIR="$HERE/data"

control() { "$PROJECT_DIR/overlay-cli" "$@"; }
running() { control --state >/dev/null 2>&1; }

if running; then echo "Hermes Overlay is running (source, data: $HERE/data)."; control --state
else echo "Hermes Overlay is not running."; exit 3; fi
