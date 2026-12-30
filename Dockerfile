# syntax=docker/dockerfile:1
# Cloudflare_Tunnel — Docker image (process backend: cloudflared runs as supervised child processes).
#
# Supported targets (each is built and published as its own single-architecture image):
#   linux/amd64   -> cloudflared-linux-amd64
#   linux/arm/v7  -> cloudflared-linux-armhf   (ARMv7, 32-bit, hard float)
#   linux/arm64   -> cloudflared-linux-arm64
#
# The build output is plain JavaScript, so it is produced once on the runner's own architecture
# instead of under emulation for every target platform.
FROM --platform=$BUILDPLATFORM node:24-bookworm-slim AS build
WORKDIR /src
RUN corepack enable
COPY . .
RUN pnpm install --frozen-lockfile && pnpm build

# Node 22 is the newest official Node line with a Debian Bookworm arm/v7 image.
# Node >= 22.13 provides the built-in node:sqlite module used by the server.
FROM node:22-bookworm-slim AS runtime
ARG TARGETARCH
ARG TARGETVARIANT
ARG APP_VERSION=dev
ARG CLOUDFLARED_VERSION=2026.12.2
# SHA-256 of the release binaries, as published by Cloudflare (kept in sync by the cloudflared-bump workflow).
ARG CLOUDFLARED_SHA256_AMD64=758796d8fdea3c095a6899865e50a7a80b99d12d63a6e0e881ac14dcb1da51c2
ARG CLOUDFLARED_SHA256_ARM64=4dcab96c353485a9b7f3919c2762f2875560553469460c821a696b6f16e2d947
ARG CLOUDFLARED_SHA256_ARMHF=b27d4805874a1731e11ef0830a586e3bc522fd17530c3feecc897897fcb6d7ab

LABEL org.opencontainers.image.title="Cloudflare_Tunnel" \
      org.opencontainers.image.description="Web UI for Cloudflare Tunnels with the cloudflared connector bundled" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.licenses="MIT"

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl procps tini \
 && case "${TARGETARCH}/${TARGETVARIANT}" in \
      amd64/|amd64/*) cf_asset="amd64"; cf_sum="$CLOUDFLARED_SHA256_AMD64" ;; \
      arm64/|arm64/v8) cf_asset="arm64"; cf_sum="$CLOUDFLARED_SHA256_ARM64" ;; \
      arm/v7) cf_asset="armhf"; cf_sum="$CLOUDFLARED_SHA256_ARMHF" ;; \
      *) echo "unsupported architecture: ${TARGETARCH}/${TARGETVARIANT} (supported: linux/amd64, linux/arm/v7, linux/arm64)" >&2; exit 1 ;; \
    esac \
 && curl -fsSL --retry 5 --retry-delay 2 -o /usr/local/bin/cloudflared \
      "https://github.com/cloudflare/cloudflared/releases/download/${CLOUDFLARED_VERSION}/cloudflared-linux-${cf_asset}" \
 && echo "$cf_sum  /usr/local/bin/cloudflared" | sha256sum -c - \
 && chmod 0755 /usr/local/bin/cloudflared \
 && /usr/local/bin/cloudflared --version \
 && apt-get purge -y curl && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* \
 && useradd --system --uid 10001 --home-dir /data --shell /usr/sbin/nologin tunnelmgr \
 && mkdir -p /data && chown tunnelmgr:tunnelmgr /data

COPY --from=build /src/apps/server/dist/server.mjs /app/server.mjs
COPY --from=build /src/apps/web/dist /app/web
COPY LICENSE /app/LICENSE
COPY NOTICE.md /app/NOTICE.md

ENV NODE_ENV=production \
    SERVICE_BACKEND=process \
    CLOUDFLARED_BIN=/usr/local/bin/cloudflared \
    DATA_DIR=/data \
    ETC_DIR=/data/etc \
    WEB_DIST=/app/web \
    PORT=8050

USER tunnelmgr
VOLUME /data
EXPOSE 8050
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD node -e "fetch('http://127.0.0.1:' + (process.env.PORT || 8050) + '/api/health').then((r) => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"
# tini forwards signals so cloudflared children are stopped cleanly on `docker stop`.
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["node", "--disable-warning=ExperimentalWarning", "/app/server.mjs"]
