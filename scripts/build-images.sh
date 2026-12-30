#!/usr/bin/env bash
# Builds three separate single-architecture images, checks that the bundled
# cloudflared binary runs for each target, and exports one archive per arch.
#
# Usage:
#   bash scripts/build-images.sh
#   VERSION=0.0.0 PUSH=1 bash scripts/build-images.sh
#   SETUP_QEMU=1 bash scripts/build-images.sh   # on an x86-64 Linux host without binfmt
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="${IMAGE:-cloudflare_tunnel}"
VERSION="${VERSION:-0.0.0}"
OUT_DIR="${OUT_DIR:-$ROOT/release}"
ARCHES="${ARCHES:-amd64 armv7 arm64}"
PUSH="${PUSH:-0}"
TAG_LATEST="${TAG_LATEST:-1}"

command -v docker >/dev/null || { echo "docker is required" >&2; exit 1; }
docker buildx version >/dev/null || { echo "docker buildx is required" >&2; exit 1; }
docker info >/dev/null || { echo "the Docker daemon is not reachable" >&2; exit 1; }

if [[ "${SETUP_QEMU:-0}" == "1" ]]; then
  echo "==> registering QEMU emulators for arm and arm64"
  docker run --privileged --rm tonistiigi/binfmt --install arm64,arm
fi

mkdir -p "$OUT_DIR"

for arch in $ARCHES; do
  case "$arch" in
    amd64) platform="linux/amd64" ;;
    armv7) platform="linux/arm/v7" ;;
    arm64) platform="linux/arm64" ;;
    *) echo "unsupported architecture: $arch (expected amd64, armv7 or arm64)" >&2; exit 1 ;;
  esac

  primary="$IMAGE:$VERSION-$arch"
  latest="$IMAGE:latest-$arch"
  archive="$OUT_DIR/$IMAGE-$VERSION-$arch.tar.gz"

  echo "==> building $arch ($platform) as $primary"
  # A single platform per invocation keeps every image independent; --load
  # makes it available to docker run / docker save on this machine.
  docker buildx build \
    --platform "$platform" \
    --load \
    --tag "$primary" \
    --build-arg "APP_VERSION=$VERSION" \
    "$ROOT"

  echo "==> verifying bundled cloudflared for $platform"
  docker run --rm --platform "$platform" \
    --entrypoint /usr/local/bin/cloudflared \
    "$primary" --version

  if [[ "$TAG_LATEST" == "1" ]]; then
    docker tag "$primary" "$latest"
  fi

  echo "==> exporting $archive"
  if [[ "$TAG_LATEST" == "1" ]]; then
    docker save "$primary" "$latest" | gzip -9 > "$archive"
  else
    docker save "$primary" | gzip -9 > "$archive"
  fi
  if command -v sha256sum >/dev/null; then
    sha256sum "$archive" > "$archive.sha256"
  else
    shasum -a 256 "$archive" > "$archive.sha256"
  fi

  if [[ "$PUSH" == "1" ]]; then
    echo "==> pushing $primary"
    docker push "$primary"
    if [[ "$TAG_LATEST" == "1" ]]; then
      echo "==> pushing $latest"
      docker push "$latest"
    fi
  fi
done

# A combined checksum file makes it easy to verify a directory of archives.
(
  cd "$OUT_DIR"
  if command -v sha256sum >/dev/null; then
    sha256sum "$IMAGE"-"$VERSION"-*.tar.gz > SHA256SUMS
  else
    shasum -a 256 "$IMAGE"-"$VERSION"-*.tar.gz > SHA256SUMS
  fi
  cat SHA256SUMS
)
