#!/bin/bash
# Build dist/HermesOverlay-x86_64.AppImage. Needs Docker; everything else is fetched or cached here.
#   packaging/build-appimage.sh            build (reuses the cached container image and tools)
#   packaging/build-appimage.sh --rebuild-image
set -euo pipefail
PROJECT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
PACKAGING="$PROJECT/packaging"
BUILD="$PACKAGING/build"
DOWNLOADS="$PACKAGING/downloads"
DIST="$PROJECT/dist"
IMAGE=hermes-overlay-build:24.04
VERSION="$(cat "$PROJECT/VERSION")"
OUTPUT="$DIST/HermesOverlay-x86_64.AppImage"

command -v docker >/dev/null || { echo "Docker is required to build the AppImage." >&2; exit 1; }
[[ -d "$PROJECT/node_modules/mathjax-full" ]] || npm --prefix "$PROJECT" ci --ignore-scripts --no-audit --no-fund

if [[ "${1:-}" == --rebuild-image ]] || ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    docker build -t "$IMAGE" "$PACKAGING"
fi

mkdir -p "$BUILD" "$DOWNLOADS" "$DIST"
docker run --rm -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" \
    -v "$PROJECT:/src:ro" -v "$BUILD:/out" "$IMAGE" bash /src/packaging/collect-appdir.sh "$VERSION"

# appimagetool and its type-2 runtime are cached so rebuilds work offline.
TOOL="$DOWNLOADS/appimagetool-x86_64.AppImage"
RUNTIME="$DOWNLOADS/runtime-x86_64"
if [[ ! -x "$TOOL" ]]; then
    curl -fL -o "$TOOL.part" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
    chmod +x "$TOOL.part"; mv "$TOOL.part" "$TOOL"
fi
if [[ ! -s "$RUNTIME" ]]; then
    curl -fL -o "$RUNTIME.part" https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64
    mv "$RUNTIME.part" "$RUNTIME"
fi

rm -f "$OUTPUT.part"
ARCH=x86_64 VERSION="$VERSION" APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream --runtime-file "$RUNTIME" \
    "$BUILD/AppDir" "$OUTPUT.part" >"$BUILD/appimagetool.log" 2>&1 || { tail -20 "$BUILD/appimagetool.log" >&2; exit 1; }
mv -f "$OUTPUT.part" "$OUTPUT"
chmod 755 "$OUTPUT"
# start.sh next to the AppImage makes dist/ a portable folder that needs no install.
install -m 755 "$PROJECT/scripts/linux/start.sh" "$DIST/start.sh"
echo "Built $OUTPUT ($(du -h "$OUTPUT" | cut -f1), version $VERSION)"
