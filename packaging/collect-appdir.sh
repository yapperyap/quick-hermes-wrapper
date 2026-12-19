#!/bin/bash
# Runs inside the hermes-overlay-build container: assemble /out/AppDir from the image's packages.
#   docker run --rm -v "$PROJECT:/src:ro" -v "$BUILD:/out" hermes-overlay-build:24.04 bash /src/packaging/collect-appdir.sh VERSION
set -euo pipefail
VERSION="${1:?version}"
SRC=/src
APPDIR=/out/AppDir
TRIPLET=x86_64-linux-gnu
LIB="$APPDIR/usr/lib/$TRIPLET"
PYVER="$(python3 -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"

rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$LIB" "$APPDIR/usr/share/hermes-overlay" "$APPDIR/opt/app" \
         "$APPDIR/usr/lib/gio-modules-empty" "$APPDIR/usr/lib/python3"

# --- application -------------------------------------------------------------------------
cp "$SRC"/{overlay.py,overlay-cli,hermes_query.py,hermes_overlay_catalog.py,math_render.py,chat_sessions.py,register_kde_shortcuts.py,host_env.py,selftest.py,render_math.cjs,overlay_settings.py,overlay_windows.py,hermes_sessions.py} "$APPDIR/opt/app/"
cp -r "$SRC/scripts" "$APPDIR/opt/app/scripts"
cp "$SRC/hermes-overlay.svg" "$APPDIR/opt/app/"
# Only the math renderer's runtime packages; tests, docs and source maps stay behind.
mkdir -p "$APPDIR/opt/app/node_modules"
cp -r "$SRC/node_modules/." "$APPDIR/opt/app/node_modules/"
find "$APPDIR/opt/app/node_modules" \( -name '*.map' -o -name '*.md' -o -name '*.ts' -o -name test -o -name tests \) -prune -exec rm -rf {} +
echo "$VERSION" > "$APPDIR/usr/share/hermes-overlay/VERSION"

# --- Python ------------------------------------------------------------------------------
cp "$(readlink -f /usr/bin/python3)" "$APPDIR/usr/bin/python3"
cp -r "/usr/lib/python$PYVER" "$APPDIR/usr/lib/python$PYVER"
rm -rf "$APPDIR/usr/lib/python$PYVER"/{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3,pydoc_data,config-*}
find "$APPDIR/usr/lib/python$PYVER" -name __pycache__ -prune -exec rm -rf {} +
mkdir -p "$APPDIR/usr/lib/python3/dist-packages"
for pkg in gi cairo dbus_next; do
    cp -r "/usr/lib/python3/dist-packages/$pkg" "$APPDIR/usr/lib/python3/dist-packages/"
done
find "$APPDIR/usr/lib/python3/dist-packages" -name __pycache__ -prune -exec rm -rf {} +

# --- Node --------------------------------------------------------------------------------
cp /opt/node/bin/node "$APPDIR/usr/bin/node"

# --- GObject introspection data the overlay loads ----------------------------------------
mkdir -p "$LIB/girepository-1.0"
for typelib in GLib-2.0 GObject-2.0 Gio-2.0 GModule-2.0 Gtk-4.0 Gdk-4.0 Gsk-4.0 Graphene-1.0 \
               Pango-1.0 PangoCairo-1.0 HarfBuzz-0.0 freetype2-2.0 cairo-1.0 GdkPixbuf-2.0 \
               Rsvg-2.0 Gtk4LayerShell-1.0 GdkWayland-4.0 GdkX11-4.0 xlib-2.0 PangoFT2-1.0 \
               fontconfig-2.0 GioUnix-2.0 GLibUnix-2.0; do
    for dir in "/usr/lib/$TRIPLET/girepository-1.0" /usr/lib/girepository-1.0; do
        [[ -f "$dir/$typelib.typelib" ]] && cp "$dir/$typelib.typelib" "$LIB/girepository-1.0/" && break
    done
done
[[ -f "$LIB/girepository-1.0/Gtk4LayerShell-1.0.typelib" ]] || { echo "missing layer-shell typelib" >&2; exit 1; }

# --- SVG pixbuf loader (symbolic icons) ---------------------------------------------------
LOADERS="/usr/lib/$TRIPLET/gdk-pixbuf-2.0/2.10.0/loaders"
mkdir -p "$LIB/gdk-pixbuf-2.0/2.10.0/loaders"
cp "$LOADERS"/{libpixbufloader-svg.so,libpixbufloader-png.so} "$LIB/gdk-pixbuf-2.0/2.10.0/loaders/" 2>/dev/null \
    || cp "$LOADERS"/libpixbufloader-svg.so "$LIB/gdk-pixbuf-2.0/2.10.0/loaders/"
QUERY_LOADERS="$(command -v gdk-pixbuf-query-loaders || echo "/usr/lib/$TRIPLET/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders")"
GDK_PIXBUF_MODULEDIR="$LIB/gdk-pixbuf-2.0/2.10.0/loaders" "$QUERY_LOADERS" \
    | sed "s|$LIB/gdk-pixbuf-2.0/2.10.0/loaders|@LOADERS@|g" > "$APPDIR/usr/share/hermes-overlay/loaders.cache.in"
grep -q svg "$APPDIR/usr/share/hermes-overlay/loaders.cache.in"

# --- icons: the symbolic Adwaita set used for the buttons, plus hicolor for the app icon -----
mkdir -p "$APPDIR/usr/share/icons"
cp -r /usr/share/icons/hicolor "$APPDIR/usr/share/icons/"
mkdir -p "$APPDIR/usr/share/icons/Adwaita"
cp /usr/share/icons/Adwaita/index.theme "$APPDIR/usr/share/icons/Adwaita/"
cp -r /usr/share/icons/Adwaita/symbolic "$APPDIR/usr/share/icons/Adwaita/"
gtk4-update-icon-cache -q -f -t "$APPDIR/usr/share/icons/Adwaita" 2>/dev/null || true

# --- shared library closure ----------------------------------------------------------------
# The host must provide these: glibc, the GPU/GL stack and what it links against, and the
# Wayland client libraries the host's EGL drivers use. Bundling them breaks graphics drivers.
# fontconfig must match the host's /etc/fonts syntax, so it and the font stack below it come from the host.
EXCLUDE='^(ld-linux.*|libc|libm|libdl|libpthread|librt|libresolv|libutil|libanl|libnsl|libmvec|libBrokenLocale|libstdc\+\+|libgcc_s|libGL|libGLX|libGLdispatch|libEGL|libOpenGL|libGLESv2|libgbm|libdrm.*|libwayland-.*|libxcb(-(dri[23]|present|sync|xfixes|randr|glx|xkb))?|libX11.*|libXext|libxshmfence|libz|libexpat|libzstd|libelf|libudev|libsystemd|libdbus-1|libasound|libfreebl3|libsoftokn3|libfontconfig|libfreetype|libpng16|libbrotli.*|libbz2|libuuid)\.so'
declare -A seen=()
queue=("$APPDIR/usr/bin/python3" "$APPDIR/usr/bin/node")
while IFS= read -r file; do queue+=("$file"); done < <(find "$APPDIR/usr/lib/python3" "$APPDIR/usr/lib/python$PYVER/lib-dynload" "$LIB/gdk-pixbuf-2.0" -name '*.so*' -type f)
# Libraries that typelibs dlopen by name.
for soname in libgtk-4.so.1 libgtk4-layer-shell.so.0 librsvg-2.so.2 libpango-1.0.so.0 libpangocairo-1.0.so.0 \
              libpangoft2-1.0.so.0 libgraphene-1.0.so.0 libgdk_pixbuf-2.0.so.0 libgirepository-1.0.so.1 \
              libgio-2.0.so.0 libgobject-2.0.so.0 libglib-2.0.so.0 libgmodule-2.0.so.0 libharfbuzz.so.0 \
              libcairo.so.2 libcairo-gobject.so.2; do
    path="$(ldconfig -p | awk -v n="$soname" '$1 == n && /x86-64/ {print $NF; exit}')"
    [[ -n "$path" ]] || path="/usr/lib/$TRIPLET/$soname"
    [[ -e "$path" ]] || { echo "missing $soname" >&2; exit 1; }
    cp -L "$path" "$LIB/$soname"
    queue+=("$LIB/$soname")
done
while ((${#queue[@]})); do
    file="${queue[0]}"; queue=("${queue[@]:1}")
    while read -r name path; do
        [[ -n "$path" && -e "$path" ]] || continue
        [[ -n "${seen[$name]:-}" ]] && continue
        seen[$name]=1
        [[ "$name" =~ $EXCLUDE ]] && continue
        [[ -e "$LIB/$name" ]] || cp -L "$path" "$LIB/$name"
        queue+=("$LIB/$name")
    done < <(ldd "$file" 2>/dev/null | awk '/=> \// {print $1, $3}')
done

# --- desktop integration -------------------------------------------------------------------
cp "$SRC/packaging/AppRun" "$APPDIR/AppRun"
cp "$SRC/hermes-overlay.svg" "$APPDIR/hermes-overlay.svg"
ln -sf hermes-overlay.svg "$APPDIR/.DirIcon"
cat > "$APPDIR/hermes-overlay.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Hermes Overlay
Comment=Click-through Hermes question bar for the bottom-left corner
Exec=AppRun --prompt
Icon=hermes-overlay
Terminal=false
Categories=Utility;
X-AppImage-Version=$VERSION
EOF
chmod 755 "$APPDIR/AppRun" "$APPDIR/usr/bin/python3" "$APPDIR/usr/bin/node" "$APPDIR/opt/app/overlay-cli"
chmod -R a+rX,go-w "$APPDIR"
chown -R "${HOST_UID:-0}:${HOST_GID:-0}" /out
echo "AppDir ready: $(du -sh "$APPDIR" | cut -f1), $(ls "$LIB" | grep -c '\.so') libraries, Python $PYVER"
