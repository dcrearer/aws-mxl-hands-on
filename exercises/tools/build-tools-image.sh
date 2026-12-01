#!/usr/bin/env bash
# Build a one-off MXL "tools" image for exercise 5.
#
# The CBC exercise images ship only mxl-info. This builds the SDK's own example
# runtime image (the `mxl` target of examples/Dockerfile), which installs the
# full tool set — mxl-info, mxl-video-probe, mxl-data-probe, and the mxl-gst-*
# tools.
#
# We build from a fresh clone of the SDK at MXL_REF (default: main), NOT from the
# dmf-mxl submodule in the hands-on repo. That submodule is pinned to v1.1.0, and
# mxl-video-probe was added to the SDK after v1.1.0, so a v1.1.0 build would be
# missing it. mxl-data-probe exists in v1.1.0; mxl-video-probe needs main.
#
# Run this on the amd64 EC2 host (it has Docker). First build pulls vcpkg deps
# and takes ~15-20 minutes; subsequent builds are cached.
#
# Usage:   ./build-tools-image.sh
# Env:     MXL_REF=main  MXL_TOOLS_TAG=mxl-tools:latest  MXL_SRC_DIR=/tmp/mxl-src
set -euo pipefail

# Default pins the same commit the host bootstrap uses, so a manual rebuild
# matches the deployed image. Override with MXL_REF=<branch|tag|sha>.
MXL_REF="${MXL_REF:-6e654e2e2741c6adaece1a26b0a4c46cebacd319}"
TAG="${MXL_TOOLS_TAG:-mxl-tools:latest}"
SRC_DIR="${MXL_SRC_DIR:-/tmp/mxl-src}"

rm -rf "$SRC_DIR"
# Full clone + checkout (not --branch) so MXL_REF can be a commit SHA, not just
# a branch or tag.
git clone https://github.com/dmf-mxl/mxl.git "$SRC_DIR"
git -C "$SRC_DIR" checkout "$MXL_REF"

# Build the SDK example runtime stage; context is the SDK repo root.
docker build --target mxl -t "${TAG%:*}:base" -f "$SRC_DIR/examples/Dockerfile" "$SRC_DIR"

# The Rust mxlsink dlopens libmxl from a build-time path baked into the plugin,
# and the runtime image's non-root user cannot traverse /root. Symlink libmxl
# there and open the path so mxlsink loads unprivileged (amd64 image).
docker build -t "$TAG" -f- "$SRC_DIR" <<EOF
FROM ${TAG%:*}:base
USER root
RUN mkdir -p /root/mxl/build/Linux-Clang-Release/lib \
 && ln -sf /usr/lib/x86_64-linux-gnu/libmxl.so /root/mxl/build/Linux-Clang-Release/lib/libmxl.so \
 && chmod o+x /root && chmod -R o+rX /root/mxl
USER mxl
EOF

echo
echo "Built $TAG from dmf-mxl/mxl@$MXL_REF (with mxlsink libmxl fix). Tools present:"
docker run --rm "$TAG" sh -c 'ls /usr/bin/mxl-*'
