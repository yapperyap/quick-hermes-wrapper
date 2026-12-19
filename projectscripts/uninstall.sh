#!/bin/bash
# Remove Hermes Overlay from this user account.
#
#   scripts/uninstall.sh           remove the service, launchers, app entry, KDE shortcuts and the
#                                  installed AppImage; keep chats, query history and settings
#   scripts/uninstall.sh --purge   also delete chats, query history and settings
#   scripts/uninstall.sh --force   do not wait for an open question bar to be closed
#
# The project checkout and Hermes' own session history are never deleted.
set -euo pipefail
source "$(dirname "$(readlink -f "$0")")/common.sh"

purge=0 force=0
while (($#)); do
    case "$1" in
        --purge) purge=1 ;;
        --force) force=1 ;;
        -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
        *) die "unknown option $1 (see --help)" ;;
    esac
    shift
done

say "=== Uninstalling Hermes Overlay ==="
if ! load_manifest && [[ -f "$UNIT_FILE" ]]; then
    # Installed before the manifest existed: a project checkout run through launcher.sh.
    exec_line="$(grep -m1 '^ExecStart=' "$UNIT_FILE" | cut -d= -f2-)"
    MODE=source PAYLOAD="$exec_line" PROJECT_DIR="$(dirname "$exec_line")"
fi

if user_systemctl is-active --quiet "$UNIT_NAME" 2>/dev/null; then
    if ((!force)) && ! overlay_idle; then
        say "The overlay is in use (a question is open or being answered). Close it with Esc first,"
        say "or rerun with --force."
        exit 2
    fi
    user_systemctl stop "$UNIT_NAME" && ok "stopped the overlay"
fi

for unit in "$UNIT_NAME" "${OLD_UNITS[@]}"; do
    if [[ -f "$UNIT_DIR/$unit" ]]; then
        user_systemctl disable "$unit" >/dev/null 2>&1 || true
        rm -f "$UNIT_DIR/$unit"
        ok "removed $unit"
    fi
done
user_systemctl daemon-reload 2>/dev/null || true
user_systemctl reset-failed "$UNIT_NAME" >/dev/null 2>&1 || true

for name in overlay-cli hermes-overlay; do
    file="$BIN_DIR/$name"
    if [[ -e "$file" || -L "$file" ]]; then
        if owned_launcher "$file"; then rm -f "$file"; ok "removed $file"
        else bad "$file is not ours; left in place"; fi
    fi
done
[[ -f "$DESKTOP_FILE" ]] && rm -f "$DESKTOP_FILE" && ok "removed the app launcher entry"
[[ -f "$ICON_FILE" ]] && rm -f "$ICON_FILE"
command -v update-desktop-database >/dev/null && update-desktop-database -q "$(dirname "$DESKTOP_FILE")" 2>/dev/null || true

unregister_kde_shortcuts && ok "released the KDE shortcuts"

if [[ -d "$INSTALL_DIR" ]]; then
    rm -rf "$INSTALL_DIR"
    ok "removed $INSTALL_DIR (installed AppImage and install record)"
fi
rm -rf "${XDG_RUNTIME_DIR:-/tmp}/hermes-overlay-$(id -u)"

if ((purge)); then
    rm -rf "$STATE_DIR" "$CONFIG_DIR"
    ok "deleted chats, query history and settings"
else
    [[ -d "$STATE_DIR" || -d "$CONFIG_DIR" ]] && say "  Kept your chats/history ($STATE_DIR) and settings ($CONFIG_DIR). Use --purge to delete them."
fi
[[ "$MODE" == source && -n "$PROJECT_DIR" ]] && say "  The project checkout at $PROJECT_DIR was left untouched."
say "Uninstalled."
