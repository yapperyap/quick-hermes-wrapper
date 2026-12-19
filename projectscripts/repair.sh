#!/bin/bash
# Diagnose and fix a Hermes Overlay installation. Safe to run any time; it only changes what is broken.
#
#   scripts/repair.sh              check and fix (never interrupts an open question bar)
#   scripts/repair.sh --check      only report, change nothing
#   hermes-overlay --repair        same, from the installed AppImage
set -euo pipefail
source "$(dirname "$(readlink -f "$0")")/common.sh"

check_only=0
while (($#)); do
    case "$1" in
        --check) check_only=1 ;;
        -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
        *) die "unknown option $1 (see --help)" ;;
    esac
    shift
done
problems=0 restart=0
problem() { bad "$*"; problems=$((problems + 1)); }

say "=== Hermes Overlay repair$( ((check_only)) && echo ' (check only)') ==="

# 1. What is installed?
if ! load_manifest; then
    if [[ -f "$UNIT_FILE" ]]; then
        exec_line="$(grep -m1 '^ExecStart=' "$UNIT_FILE" | cut -d= -f2- | awk '{print $1}')"
        MODE=source PAYLOAD="$exec_line" PROJECT_DIR="$(dirname "$exec_line")" VERSION=dev
        problem "no install record; found an older source-mode install at $PROJECT_DIR"
        ((check_only)) || { save_manifest; fixed "recorded it"; }
    elif [[ -n "${HERMES_OVERLAY_SOURCE_APPIMAGE:-}" ]]; then
        say "  Not installed. Installing from $HERMES_OVERLAY_SOURCE_APPIMAGE ..."
        ((check_only)) && exit 1
        exec bash "$SOURCE_DIR/scripts/linux/install.sh" --appimage "$HERMES_OVERLAY_SOURCE_APPIMAGE"
    else
        problem "Hermes Overlay is not installed. Run scripts/linux/install.sh."
        exit 1
    fi
fi
ok "install mode: $MODE ($PAYLOAD)"

# 2. Is the program itself intact and runnable?
case "$MODE" in
appimage)
    if [[ ! -f "$INSTALLED_APPIMAGE" ]]; then
        problem "the installed AppImage is missing"
        src="${HERMES_OVERLAY_SOURCE_APPIMAGE:-$SOURCE_DIR/dist/HermesOverlay-x86_64.AppImage}"
        if ((!check_only)) && [[ -f "$src" ]]; then
            cp -f "$src" "$INSTALLED_APPIMAGE"; chmod 755 "$INSTALLED_APPIMAGE"; fixed "restored it from $src"; restart=1
        else
            say "    Reinstall with: HermesOverlay-x86_64.AppImage --install"
        fi
    fi
    if [[ -f "$INSTALLED_APPIMAGE" && ! -x "$INSTALLED_APPIMAGE" ]]; then
        problem "the AppImage is not executable"
        ((check_only)) || { chmod 755 "$INSTALLED_APPIMAGE"; fixed "made it executable"; restart=1; }
    fi
    if [[ -x "$INSTALLED_APPIMAGE" ]] && ! appimage_runs "$INSTALLED_APPIMAGE"; then
        problem "the AppImage cannot start (usually FUSE is unavailable)"
        if ((!check_only)) && extract_appimage "$INSTALLED_APPIMAGE"; then
            MODE=extracted PAYLOAD="$EXTRACTED_DIR/AppRun"; save_manifest
            fixed "unpacked it to $EXTRACTED_DIR so it runs without FUSE"; restart=1
        fi
    fi
    ;;
extracted)
    if [[ ! -x "$PAYLOAD" ]] || ! "$PAYLOAD" --version >/dev/null 2>&1; then
        problem "the unpacked AppImage is damaged"
        if ((!check_only)) && [[ -f "$INSTALLED_APPIMAGE" ]] && extract_appimage "$INSTALLED_APPIMAGE"; then
            fixed "unpacked it again"; restart=1
        fi
    fi
    ;;
source)
    for file in overlay.py scripts/linux/launcher.sh overlay-cli render_math.cjs; do
        [[ -f "$PROJECT_DIR/$file" ]] || problem "project file missing: $PROJECT_DIR/$file"
    done
    if [[ ! -d "$PROJECT_DIR/node_modules/mathjax-full" ]]; then
        problem "the math renderer (node_modules) is missing"
        ((check_only)) || { npm --prefix "$PROJECT_DIR" ci --ignore-scripts --no-audit --no-fund >/dev/null && fixed "reinstalled it"; }
    fi
    ;;
esac
[[ -x "$PAYLOAD" ]] && ok "program present (version $("$PAYLOAD" --version 2>/dev/null || echo "$VERSION"))" || true

# 3. Runtime self-test (imports, layer shell, math, hermes CLI).
if [[ "$MODE" != source && -x "$PAYLOAD" ]]; then
    if report="$("$PAYLOAD" --selftest 2>/dev/null)"; then ok "self-test passed"
    else problem "self-test failed:"; printf '%s\n' "$report" | sed 's/^/      /'; fi
elif [[ "$MODE" == source ]]; then
    if report="$(cd "$PROJECT_DIR" && LD_PRELOAD=/usr/lib/libgtk4-layer-shell.so /usr/bin/python3 selftest.py 2>/dev/null)"; then ok "self-test passed"
    else problem "self-test failed:"; printf '%s\n' "$report" | sed 's/^/      /'; fi
fi
if [[ "${report:-}" == *'not found on PATH'* ]]; then
    problem "the hermes CLI is not on PATH; the overlay cannot answer questions until Hermes is installed"
fi

# 4. Service unit, launchers, app entry and icon match this install.
if ((check_only)); then
    render_unit | cmp -s - "$UNIT_FILE" && ok "service unit up to date" || problem "service unit is missing or outdated"
    for name in overlay-cli hermes-overlay; do
        render_wrapper | cmp -s - "$BIN_DIR/$name" && ok "$BIN_DIR/$name up to date" || problem "$BIN_DIR/$name is missing or outdated"
    done
    render_desktop | cmp -s - "$DESKTOP_FILE" && ok "app launcher entry up to date" || problem "app launcher entry is missing or outdated"
else
    if write_integration_files; then restart=1; problems=$((problems + 1)); user_systemctl daemon-reload; fi
fi
for old in "${OLD_UNITS[@]}"; do
    if [[ -f "$UNIT_DIR/$old" ]]; then
        problem "obsolete $old is installed"
        ((check_only)) || { user_systemctl disable --now "$old" >/dev/null 2>&1 || true; rm -f "$UNIT_DIR/$old"; user_systemctl daemon-reload; fixed "removed it"; }
    fi
done

# 5. The session environment the service needs.
session_env="$(user_systemctl show-environment 2>/dev/null || true)"
if ! grep -q '^WAYLAND_DISPLAY=' <<<"$session_env"; then
    problem "the systemd user session does not know the Wayland display"
    if ((!check_only)) && [[ -n "${WAYLAND_DISPLAY:-}" ]]; then
        user_systemctl import-environment WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP XDG_SESSION_TYPE 2>/dev/null || true
        fixed "imported WAYLAND_DISPLAY=$WAYLAND_DISPLAY from this session"; restart=1
    fi
else
    ok "Wayland session visible to the service ($(grep '^WAYLAND_DISPLAY=' <<<"$session_env"))"
fi

# 6. Service enabled and running.
if ! user_systemctl is-enabled --quiet "$UNIT_NAME" 2>/dev/null; then
    problem "the service does not start at login"
    ((check_only)) || { user_systemctl enable "$UNIT_NAME" >/dev/null 2>&1 && fixed "enabled it"; }
fi
if user_systemctl is-failed --quiet "$UNIT_NAME" 2>/dev/null; then
    problem "the service crashed; last log lines:"
    journalctl --user -u "$UNIT_NAME" -n 8 --no-pager 2>/dev/null | sed 's/^/      /' || true
    ((check_only)) || { user_systemctl reset-failed "$UNIT_NAME"; restart=1; }
fi
running=0
user_systemctl is-active --quiet "$UNIT_NAME" 2>/dev/null && overlay_state >/dev/null && running=1
if ((!running)); then
    problem "the overlay is not running"; restart=1
fi
if ((restart && !check_only)); then
    if ((running)) && ! overlay_idle; then
        say "  The overlay is in use; close the question bar (Esc) and run repair again to restart it."
    else
        user_systemctl restart "$UNIT_NAME"
        for _ in $(seq 50); do overlay_state >/dev/null && break; sleep 0.2; done
        if overlay_state >/dev/null; then fixed "restarted the overlay"; running=1
        else problem "the overlay still does not start; see: journalctl --user -u $UNIT_NAME"; fi
    fi
elif ((running)); then
    ok "overlay running"
fi

# 7. KDE global shortcuts belong to the overlay.
if command -v "$GDBUS" >/dev/null && "$GDBUS" introspect --session --dest org.kde.kglobalaccel --object-path /kglobalaccel >/dev/null 2>&1; then
    for spec in "prompt Meta+Shift+B" "prompt-clean Ctrl+Meta+Shift+B" "show Meta+J" "hide Meta+K"; do
        action="${spec%% *}" keys="${spec#* }"
        if [[ -f "$CONFIG_DIR/shortcuts.json" ]] && grep -q "\"$action\":" "$CONFIG_DIR/shortcuts.json"; then
            ok "$action uses a custom shortcut (Keybindings window)"; continue
        fi
        reply="$("$GDBUS" call --session --dest org.kde.kglobalaccel --object-path /kglobalaccel \
                 --method org.kde.KGlobalAccel.shortcutKeys "['$KDE_COMPONENT', '$action', 'Hermes Overlay', '']" 2>/dev/null || true)"
        if [[ "$reply" =~ \[[1-9] ]]; then ok "$keys is assigned"
        else problem "$keys is not assigned to the overlay (another app may own it; see System Settings > Shortcuts)"; fi
    done
else
    say "  (KDE global shortcuts not available in this session; skipped)"
fi

# 8. Saved chats, history and settings are readable. A damaged file is set aside, not deleted.
for file in "$STATE_DIR/sessions.json" "$STATE_DIR/query-history.json" "$CONFIG_DIR/appearance.json" "$CONFIG_DIR/shortcuts.json"; do
    [[ -f "$file" ]] || continue
    if python3 -c 'import json,sys; json.load(open(sys.argv[1], encoding="utf-8"))' "$file" 2>/dev/null; then
        ok "$(basename "$file") is valid"
    else
        problem "$(basename "$file") is damaged"
        if ((!check_only)); then
            backup="$file.damaged-$(date +%Y%m%d-%H%M%S)"
            mv "$file" "$backup"; chmod 600 "$backup"; fixed "moved it to $backup; the overlay starts that file fresh"
        fi
    fi
    perm="$(stat -c %a "$file" 2>/dev/null || true)"
    if [[ -f "$file" && "$perm" != 600 ]]; then
        problem "$(basename "$file") is readable by others (mode $perm)"
        ((check_only)) || { chmod 600 "$file"; fixed "made it private"; }
    fi
done

say ""
if ((problems == 0)); then say "Everything looks healthy."
elif ((check_only)); then say "$problems problem(s) found. Run without --check to fix them."; exit 1
else say "Done. $problems issue(s) handled; run again to confirm everything is healthy."; fi
