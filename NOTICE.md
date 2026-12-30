# Notices and upstream attribution

This project is a multi-architecture Docker fork of
[cocardoso/cloudflared-manager](https://github.com/cocardoso/cloudflared-manager),
copyright (c) 2026 Cesar Cardoso, licensed under the MIT License. The original
license text is retained in [LICENSE](LICENSE).

The upstream project remains the source of the application's core features:
Cloudflare API integration, multi-account support, tunnel and ingress management,
DNS automation, authentication, encrypted secret storage, live logs, the
keep-alive watchdog, metrics, backups and the web interface.

This fork is published as **Cloudflare_Tunnel** (`https://github.com/TYZH0310/Cloudflare_Tunnel`).

Changes made in this fork:

- added a `linux/arm/v7` (ARMv7 32-bit, hard-float) container target;
- switched the runtime image to Node 22, the newest official Node line that
  publishes a Debian Bookworm `arm/v7` image, while keeping the build stage on
  Node 24;
- bundled the `cloudflared` 2026.12.2 release binaries for `amd64`, `armhf`
  (ARMv7) and `arm64`, with SHA-256 verification;
- added Simplified Chinese (`zh-CN`) translations and language detection;
- added separate single-architecture image builds, local image archives and a
  release workflow that publishes arch-suffixed tags (`latest-amd64`,
  `latest-armv7`, `latest-arm64`);
- rewrote the Docker documentation in Chinese and added architecture-specific
  Compose examples;
- changed the default HTTP port to `8050` (configurable via `PORT` / `CFM_PORT`);
- fixed empty JSON request bodies on bodyless POST endpoints such as
  `POST /api/tunnels/:id/adopt` and surfaced server-side validation details.

Third-party components bundled in the container image:

- `cloudflared` — Apache License 2.0, Cloudflare, Inc.
- Node.js — MIT-style licenses, OpenJS Foundation.
- Debian packages (`tini`, `ca-certificates`, `procps` and their dependencies) —
  their respective open-source licenses.

Cloudflare, Cloudflare Tunnel and the Cloudflare logo are trademarks of
Cloudflare, Inc. This project is independent and is not affiliated with,
endorsed or supported by Cloudflare, Inc.
