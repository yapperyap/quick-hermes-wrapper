# Shared helpers for install.sh, uninstall.sh and repair.sh. Source it; do not run it.
# Every location can be overridden through the environment (the tests use a sandbox this way).

SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_DIR="$(cd "$SCRIPTS_DIR/.." && pwd)"     # project checkout, or opt/app inside the AppImage

XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
XDG_DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
XDG_STATE_HOME="${XDG_STATE_HOME:-$HOME/.local/state}"
BIN_DIR="${HERMES_OVERLAY_BIN_DIR:-$HOME/.local/bin}"
UNIT_DIR="${HERMES_OVERLAY_UNIT_DIR:-$XDG_CONFIG_HOME/systemd/user}"
INSTALL_DIR="$XDG_DATA_HOME/hermes-overlay"
MANIFEST="$INSTALL_DIR/install.env"
INSTALLED_APPIMAGE="$INSTALL_DIR/HermesOverlay-x86_64.AppImage"
EXTRACTED_DIR="$INSTALL_DIR/extracted"
DESKTOP_FILE="$XDG_DATA_HOME/applications/hermes-overlay.desktop"
ICON_FILE="$XDG_DATA_HOME/icons/hicolor/scalable/apps/hermes-overlay.svg"
UNIT_NAME=screen-overlay.service
UNIT_FILE="$UNIT_DIR/$UNIT_NAME"
OLD_UNITS=(screen-overlay-hotkeys.service)
STATE_DIR="$XDG_STATE_HOME/hermes-overlay"
CONFIG_DIR="$XDG_CONFIG_HOME/hermes-overlay"
MARKER='# Managed by Hermes Overlay'
SYSTEMCTL="${HERMES_OVERLAY_SYSTEMCTL:-systemctl}"
GDBUS="${HERMES_OVERLAY_GDBUS:-gdbus}"
KDE_COMPONENT=com.github.ScreenOverlayGTK
KDE_ACTIONS=(prompt prompt-clean show hide preferences quit dismiss)

if [[ -t 1 ]]; then OK=$'\e[32m✓\e[0m'; BAD=$'\e[31m✗\e[0m'; FIX=$'\e[33m↻\e[0m'; else OK='[ok]'; BAD='[!!]'; FIX='[fix]'; fi
say()  { printf '%s\n' "$*"; }
ok()   { printf '  %s %s\n' "$OK" "$*"; }
bad()  { printf '  %s %s\n' "$BAD" "$*"; }
fixed(){ printf '  %s %s\n' "$FIX" "$*"; }
die()  { printf 'Error: %s\n' "$*" >&2; exit 1; }

user_systemctl() { "$SYSTEMCTL" --user "$@"; }

# --- manifest -----------------------------------------------------------------------------
load_manifest() {
    MODE="" PAYLOAD="" PROJECT_DIR="" VERSION=""
    [[ -f "$MANIFEST" ]] || return 1
    # Only plain KEY='value' lines written by save_manifest are accepted.
    local key value
    while IFS='=' read -r key value; do
        value="${value#\'}"; value="${value%\'}"
        case "$key" in MODE|PAYLOAD|PROJECT_DIR|VERSION) printf -v "$key" '%s' "$value" ;; esac
    done < "$MANIFEST"
    [[ -n "$MODE" ]]
}

save_manifest() {
    mkdir -p "$INSTALL_DIR"
    {
        echo "$MARKER"
        printf "MODE='%s'\nPAYLOAD='%s'\nPROJECT_DIR='%s'\nVERSION='%s'\n" "$MODE" "$PAYLOAD" "$PROJECT_DIR" "$VERSION"
    } > "$MANIFEST.tmp"
    mv -f "$MANIFEST.tmp" "$MANIFEST"
}

# --- what the service and launcher run ------------------------------------------------------
# MODE=appimage   PAYLOAD = the installed .AppImage (FUSE mount at run time)
# MODE=extracted  PAYLOAD = AppRun of the AppImage unpacked into $EXTRACTED_DIR (no FUSE needed)
# MODE=source     PAYLOAD = launcher.sh of a project checkout using the system's GTK packages
service_command() {
    case "$MODE" in
        appimage|extracted) printf '%q --service' "$PAYLOAD" ;;
        source) printf '%q' "$PAYLOAD" ;;
    esac
}

cli_command() {
    case "$MODE" in
        appimage|extracted) printf '%q' "$PAYLOAD" ;;
        source) printf '%q' "$PROJECT_DIR/overlay-cli" ;;
    esac
}

render_unit() {
    cat <<EOF
$MARKER ($MODE mode). Regenerate with repair.sh rather than editing.
[Unit]
Description=Hermes Overlay (click-through Hermes question bar)
After=graphical-session.target
PartOf=graphical-session.target

[Service]
Type=simple
ExecStart=$(service_command)
Restart=on-failure
RestartSec=2
BusName=com.github.ScreenOverlay

[Install]
WantedBy=graphical-session.target
EOF
}

render_wrapper() {
    cat <<EOF
#!/bin/sh
$MARKER ($MODE mode)
exec $(cli_command) "\$@"
EOF
}

render_desktop() {
    cat <<EOF
[Desktop Entry]
Type=Application
Name=Hermes Overlay
Comment=Open the click-through Hermes question bar
Exec=$BIN_DIR/overlay-cli --open
Icon=hermes-overlay
Terminal=false
Categories=Utility;
X-Hermes-Overlay-Mode=$MODE
EOF
}

# write_if_changed FILE MODE < content ; returns 0 if the file changed
write_if_changed() {
    local file=$1 perm=$2 tmp
    tmp="$(mktemp "${file}.XXXXXX" 2>/dev/null || { mkdir -p "$(dirname "$file")"; mktemp "${file}.XXXXXX"; })"
    cat > "$tmp"
    chmod "$perm" "$tmp"
    if [[ -f "$file" && ! -L "$file" ]] && cmp -s "$tmp" "$file"; then rm -f "$tmp"; return 1; fi
    mv -f "$tmp" "$file"
    return 0
}

# Returns 0 if anything changed. Prints one line per file.
write_integration_files() {
    local changed=1 name
    mkdir -p "$UNIT_DIR" "$BIN_DIR" "$(dirname "$DESKTOP_FILE")" "$(dirname "$ICON_FILE")"
    if render_unit | write_if_changed "$UNIT_FILE" 644; then fixed "wrote $UNIT_FILE"; changed=0; else ok "service unit up to date"; fi
    for name in overlay-cli hermes-overlay; do
        if [[ -e "$BIN_DIR/$name" || -L "$BIN_DIR/$name" ]] && ! owned_launcher "$BIN_DIR/$name"; then
            bad "$BIN_DIR/$name belongs to something else; left unchanged"; continue
        fi
        if render_wrapper | write_if_changed "$BIN_DIR/$name" 755; then fixed "wrote $BIN_DIR/$name"; changed=0; else ok "$BIN_DIR/$name up to date"; fi
    done
    if render_desktop | write_if_changed "$DESKTOP_FILE" 644; then fixed "wrote $DESKTOP_FILE"; changed=0; else ok "app launcher entry up to date"; fi
    if write_if_changed "$ICON_FILE" 644 < "$SOURCE_DIR/hermes-overlay.svg"; then fixed "wrote $ICON_FILE"; changed=0; fi
    command -v update-desktop-database >/dev/null && update-desktop-database -q "$(dirname "$DESKTOP_FILE")" 2>/dev/null || true
    return $changed
}

# A launcher is ours if it carries the marker or is the old symlink into a project checkout.
owned_launcher() {
    local file=$1 target
    if [[ -L "$file" ]]; then
        target="$(readlink -f "$file" 2>/dev/null || true)"
        [[ "$target" == */overlay-cli && -f "$(dirname "$target")/overlay.py" ]]
        return
    fi
    [[ -f "$file" ]] && grep -q "^$MARKER" "$file"
}

# --- runtime checks ------------------------------------------------------------------------
overlay_state() { run_cli --state 2>/dev/null; }
run_cli() { [[ -n "$MODE" ]] || return 1; eval "$(cli_command)" '"$@"'; }

# True if restarting would not interrupt a question being typed or answered.
overlay_idle() {
    local state
    state="$(overlay_state)" || return 0          # not running: nothing to interrupt
    [[ "$state" == *'"query_running": false'* && "$state" == *'"prompt_open": false'* ]]
}

unregister_kde_shortcuts() {
    command -v "$GDBUS" >/dev/null || return 0
    local action
    for action in "${KDE_ACTIONS[@]}"; do
        "$GDBUS" call --session --dest org.kde.kglobalaccel --object-path /kglobalaccel \
            --method org.kde.KGlobalAccel.unregister "$KDE_COMPONENT" "$action" >/dev/null 2>&1 || true
    done
}

appimage_runs() { "$1" --version >/dev/null 2>&1; }

# Unpack an AppImage next to the install so it runs without FUSE.
extract_appimage() {
    local image=$1 work
    work="$(mktemp -d "$INSTALL_DIR/.extract.XXXXXX")"
    (cd "$work" && "$image" --appimage-extract >/dev/null) || { rm -rf "$work"; return 1; }
    rm -rf "$EXTRACTED_DIR"
    mv "$work/squashfs-root" "$EXTRACTED_DIR"
    rm -rf "$work"
}
