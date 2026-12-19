#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
s=$(mktemp -d "${TMPDIR:?Set TMPDIR to a private scratch directory}/overlay.XXXXXX")
trap 'rm -rf -- "$s"' EXIT
xml=/usr/share/plasma-wayland-protocols/fake-input.xml
wayland-scanner client-header "$xml" "$s/fake-input-client-protocol.h"
wayland-scanner private-code "$xml" "$s/protocol.c"
cc -I"$s" tests/fake_input.c "$s/protocol.c" -lwayland-client -lm -o "$s/fake-input"
dbus-run-session -- bash -ec '
 s=$1; shift
 export XDG_CONFIG_HOME="$s/config" XDG_DATA_HOME="$s/data" XDG_CACHE_HOME="$s/cache" XDG_STATE_HOME="$s/xdg-state"
 /usr/bin/python3 tests/run_private_compositor.py "$s/state" "$s/runtime" &
 kw=$!; trap "kill $kw; wait $kw || true" EXIT
 for i in {1..80}; do [[ -S "$s/runtime/overlay-test" ]] && break; sleep .1; done
 [[ -S "$s/runtime/overlay-test" ]]
 export XDG_RUNTIME_DIR="$s/runtime" WAYLAND_DISPLAY=overlay-test GDK_BACKEND=wayland
 export LD_PRELOAD=/usr/lib/libgtk4-layer-shell.so OVERLAY_FAKE_INPUT="$s/fake-input"
 # A hung GTK test aborts with Python tracebacks instead of blocking forever.
 PYTHONFAULTHANDLER=1 timeout -s ABRT "${OVERLAY_TEST_TIMEOUT:-300}" /usr/bin/python3 -m unittest -v "$@"
' _ "$s" "${@:-tests.test_input_policy}"
