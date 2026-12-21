# syntax=docker/dockerfile:1
# Imagen de pruebas de interfaz de mal-ui (spike F-1). Arquitectura: linux/arm64 (Mac con OrbStack).
# Base fijada por digest (debian:trixie-slim, arm64).
FROM debian@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

ARG RUST_VERSION=1.92.0
ARG TAURI_DRIVER_VERSION=2.0.5
ENV DEBIAN_FRONTEND=noninteractive \
    RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo \
    PATH=/opt/cargo/bin:$PATH

# 1) Dependencias del motor C++ y de Tauri/WebKitGTK.
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl wget gnupg lsb-release git build-essential pkg-config file \
      cmake ninja-build libomp-dev \
      libgdal-dev libnetcdf-dev libeigen3-dev nlohmann-json3-dev libcli11-dev \
      libgtest-dev pybind11-dev python3-dev python3 python3-pip python3-venv \
      libwebkit2gtk-4.1-dev webkit2gtk-driver libgtk-3-dev libayatana-appindicator3-dev \
      librsvg2-dev libssl-dev libxdo-dev \
      xvfb xauth dbus-x11 libgl1-mesa-dri fonts-dejavu-core \
      nodejs npm \
    && rm -rf /var/lib/apt/lists/*

# 2) Apache Arrow / Parquet (no estan en Debian): repositorio oficial de Apache.
RUN wget -q https://packages.apache.org/artifactory/arrow/debian/apache-arrow-apt-source-latest-trixie.deb \
    && apt-get install -y ./apache-arrow-apt-source-latest-trixie.deb && rm *.deb \
    && apt-get update && apt-get install -y --no-install-recommends libarrow-dev libparquet-dev \
    && rm -rf /var/lib/apt/lists/*

# 3) Rust fijado y tauri-driver fijado.
RUN curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain ${RUST_VERSION} \
    && cargo install tauri-driver --version =${TAURI_DRIVER_VERSION} --locked \
    && rm -rf /opt/cargo/registry /opt/cargo/git

# 4) Cliente de pruebas.
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir pytest==8.3.4 selenium==4.27.1
ENV PATH=/opt/venv/bin:$PATH

# 5) Assembly (F1): Python workspace for the configuration bridge (`malariasim abm --print-engine-config`).
#    System libraries for the Python wheels that build from source on aarch64; uv pinned. The interpreter (3.12,
#    the workspace needs <3.13 and Debian ships 3.13), the venv and the uv cache live in volumes (run.sh), not here.
RUN apt-get update && apt-get install -y --no-install-recommends \
      libgdal-dev libhdf4-alt-dev libhdf5-dev libhdf5-serial-dev libproj-dev libgeos-dev libffi-dev \
    && rm -rf /var/lib/apt/lists/* \
    && /opt/venv/bin/pip install --no-cache-dir uv==0.12.5

# 6) Node 24 (runs the frontend's `.ts` natively: tools/build.ts, tools/view_rpc.ts); Debian's Node 20 cannot.
ARG NODE_VERSION=24.11.0
RUN apt-get update && apt-get install -y --no-install-recommends xz-utils && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-arm64.tar.xz | tar -xJ -C /opt \
    && ln -sf /opt/node-v${NODE_VERSION}-linux-arm64/bin/node /usr/local/bin/node \
    && ln -sf /opt/node-v${NODE_VERSION}-linux-arm64/bin/npm /usr/local/bin/npm \
    && ln -sf /opt/node-v${NODE_VERSION}-linux-arm64/bin/npx /usr/local/bin/npx

# 7) Cierre real de la ventana (L2 [UI]/[host]): xdotool envia WM_DELETE_WINDOW a la ventana de la app. Xvfb no
#    tiene gestor de ventanas, asi que wmctrl (_NET_CLOSE_WINDOW, atendido por el gestor) no sirve aqui.
RUN apt-get update && apt-get install -y --no-install-recommends xdotool procps \
    && rm -rf /var/lib/apt/lists/*

# 8) PyYAML for the tests of the Scenarios tab, which compare the page with catalog.yaml (mal-ui/tests/live/dsl_scenarios.py).
RUN /opt/venv/bin/pip install --no-cache-dir pyyaml==6.0.2

WORKDIR /work
