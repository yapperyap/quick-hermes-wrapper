# Build environment for the Hermes Overlay AppImage.
# Ubuntu 24.04 keeps the glibc floor at 2.39, so the AppImage runs on most current distros.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-gi python3-gi-cairo python3-cairo python3-dbus-next \
        gir1.2-gtk-4.0 gir1.2-rsvg-2.0 gir1.2-pango-1.0 gir1.2-graphene-1.0 gir1.2-glib-2.0 \
        librsvg2-common libgdk-pixbuf2.0-bin adwaita-icon-theme hicolor-icon-theme \
        libglib2.0-bin nodejs file binutils ca-certificates curl \
        meson ninja-build gcc pkg-config libgtk-4-dev libwayland-dev wayland-protocols \
        gobject-introspection libgirepository1.0-dev \
    && rm -rf /var/lib/apt/lists/*

# Ubuntu 24.04 has no gtk4-layer-shell package; build the same release Arch ships.
ARG LAYER_SHELL_VERSION=1.3.0
RUN curl -fsSL "https://github.com/wmww/gtk4-layer-shell/archive/refs/tags/v${LAYER_SHELL_VERSION}.tar.gz" \
        | tar -xz -C /tmp \
    && cd "/tmp/gtk4-layer-shell-${LAYER_SHELL_VERSION}" \
    && meson setup build --prefix=/usr --libdir=lib/x86_64-linux-gnu --buildtype=release \
        -Dexamples=false -Ddocs=false -Dtests=false -Dvapi=false -Dintrospection=true \
    && ninja -C build install \
    && rm -rf "/tmp/gtk4-layer-shell-${LAYER_SHELL_VERSION}"

# Ubuntu's node keeps builtins in /usr/share/nodejs and cannot be relocated; bundle the official
# self-contained build instead (checksum verified against nodejs.org's SHASUMS256).
ARG NODE_VERSION=22.11.0
RUN cd /tmp \
    && curl -fsSLO "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.xz" \
    && curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/SHASUMS256.txt" | grep " node-v${NODE_VERSION}-linux-x64.tar.xz\$" | sha256sum -c - \
    && tar -xJf "node-v${NODE_VERSION}-linux-x64.tar.xz" \
    && install -Dm755 "node-v${NODE_VERSION}-linux-x64/bin/node" /opt/node/bin/node \
    && rm -rf /tmp/node-v*
