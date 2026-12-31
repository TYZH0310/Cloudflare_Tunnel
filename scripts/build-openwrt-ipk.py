#!/usr/bin/env python3
"""Build an OpenWrt/ImmortalWrt .ipk package for ARMv8 (aarch64).

The package bundles the arm64 single-architecture Docker image archive plus an
OpenWrt init script, UCI config and helper CLI. Installing it with `opkg install`
and starting the service imports the bundled image and creates the container.

Usage:
    python scripts/build-openwrt-ipk.py \
      --image-archive release/cloudflare_tunnel-0.0.0-arm64.tar.gz
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import tarfile
import time
from pathlib import Path

VERSION = "0.0.0"
ARCH = "aarch64_generic"
PKG = "cloudflare-tunnel"
IMAGE_TAG = "cloudflare_tunnel:0.0.0-arm64"
CONTAINER = "cloudflare_tunnel"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def add_bytes(tf: tarfile.TarFile, name: str, data: bytes, mode: int, epoch: int) -> None:
    ti = tarfile.TarInfo("./" + name.lstrip("./"))
    ti.size = len(data)
    ti.mode = mode
    ti.mtime = epoch
    ti.uid = 0
    ti.gid = 0
    ti.uname = "root"
    ti.gname = "root"
    tf.addfile(ti, io.BytesIO(data))


def tar_gz(entries: list[tuple[str, bytes, int]], epoch: int) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz", format=tarfile.PAX_FORMAT) as tf:
        add_bytes(tf, ".", b"", 0o755, epoch)
        for name, data, mode in entries:
            add_bytes(tf, name, data, mode, epoch)
    return out.getvalue()


INIT_SCRIPT = """#!/bin/sh /etc/rc.common
# Cloudflare_Tunnel OpenWrt service: loads the bundled arm64 Docker image and
# manages the cloudflare_tunnel container.
START=95
STOP=10

. /lib/functions.sh

PKG_DIR=/usr/share/cloudflare-tunnel
CONTAINER=cloudflare_tunnel

read_cfg() {
    config_load cloudflare-tunnel
    config_get CFG_PORT main port 8050
    config_get CFG_DATA_DIR main data_dir /opt/cloudflare_tunnel-data
    config_get CFG_IMAGE_TAG main image_tag __IMAGE_TAG__
    config_get CFG_NETWORK main network bridge
}

load_image() {
    [ -f "$PKG_DIR/image.tar.gz" ] || { echo "bundled image missing"; return 1; }
    if docker image inspect "$CFG_IMAGE_TAG" >/dev/null 2>&1; then
        return 0
    fi
    expected="$(cat "$PKG_DIR/image.sha256")"
    actual="$(sha256sum "$PKG_DIR/image.tar.gz" | awk '{print $1}')"
    [ "$expected" = "$actual" ] || { echo "bundled image SHA-256 mismatch"; return 1; }
    echo "Importing bundled Docker image $CFG_IMAGE_TAG ..."
    docker load -i "$PKG_DIR/image.tar.gz" || return 1
    docker image inspect "$CFG_IMAGE_TAG" >/dev/null 2>&1
}

start() {
    command -v docker >/dev/null 2>&1 || {
        echo "Docker is required: install dockerd / luci-app-dockerman first"
        return 1
    }
    read_cfg
    load_image || return 1
    mkdir -p "$CFG_DATA_DIR" || return 1
    chown -R 10001:10001 "$CFG_DATA_DIR" || return 1
    if docker inspect "$CONTAINER" >/dev/null 2>&1; then
        docker start "$CONTAINER"
        return $?
    fi
    if [ "$CFG_NETWORK" = "host" ]; then
        docker create --name "$CONTAINER" --restart unless-stopped \\
            --network host -e TZ=Asia/Shanghai \\
            -v "$CFG_DATA_DIR:/data" "$CFG_IMAGE_TAG" || return 1
    else
        docker create --name "$CONTAINER" --restart unless-stopped \\
            -p "$CFG_PORT:8050" -e TZ=Asia/Shanghai \\
            -v "$CFG_DATA_DIR:/data" "$CFG_IMAGE_TAG" || return 1
    fi
    docker start "$CONTAINER"
}

stop() {
    docker stop "$CONTAINER" >/dev/null 2>&1
}

status() {
    docker inspect --format '{{.State.Status}}' "$CONTAINER" 2>/dev/null || echo "not-created"
}

EXTRA_COMMANDS="status load"
EXTRA_HELP="        status  Show container status
        load    Import the bundled Docker image"
""".replace("__IMAGE_TAG__", IMAGE_TAG)

CLI_SCRIPT = """#!/bin/sh
# Cloudflare_Tunnel helper CLI
PKG_DIR=/usr/share/cloudflare-tunnel
CONTAINER=cloudflare_tunnel

case "$1" in
start|restart|stop|status|load)
    /etc/init.d/cloudflare-tunnel "$1"
    ;;
logs)
    shift
    docker logs -f "$CONTAINER" "$@"
    ;;
url)
    . /lib/functions.sh
    config_load cloudflare-tunnel
    config_get port main port 8050
    config_get network main network bridge
    lan="$(uci get network.lan.ipaddr 2>/dev/null || echo 127.0.0.1)"
    echo "http://${lan}:${port}"
    ;;
version)
    cat "$PKG_DIR/version"
    ;;
*)
    echo "Usage: cloudflare-tunnel {start|stop|restart|status|load|logs|url|version}"
    exit 1
    ;;
esac
"""

UCI_CONFIG = f"""config main 'main'
    option port '8050'
    option data_dir '/opt/cloudflare_tunnel-data'
    option image_tag '{IMAGE_TAG}'
    option network 'bridge'
"""

UCI_DEFAULTS = """#!/bin/sh
[ -f /etc/config/cloudflare-tunnel ] || exit 0
/etc/init.d/cloudflare-tunnel enable 2>/dev/null
exit 0
"""

POSTINST = """#!/bin/sh
[ "${IPKG_NO_SCRIPT}" = "1" ] && exit 0
[ -s "${IPKG_INSTROOT}/lib/functions.sh" ] || exit 0
. "${IPKG_INSTROOT}/lib/functions.sh"
default_postinst "$0" "$@"
[ -n "${IPKG_INSTROOT}" ] && exit 0
chmod 0755 /etc/init.d/cloudflare-tunnel /usr/bin/cloudflare-tunnel /etc/uci-defaults/99-cloudflare-tunnel 2>/dev/null
/etc/init.d/cloudflare-tunnel enable 2>/dev/null
echo "Cloudflare_Tunnel installed. Set data_dir on USB storage before starting:"
echo "  uci set cloudflare-tunnel.main.data_dir='/mnt/sda1/cloudflare_tunnel-data'"
echo "  uci commit cloudflare-tunnel"
echo "  /etc/init.d/cloudflare-tunnel start"
"""

PRERM = """#!/bin/sh
[ "${IPKG_NO_SCRIPT}" = "1" ] && exit 0
[ -s "${IPKG_INSTROOT}/lib/functions.sh" ] || exit 0
. "${IPKG_INSTROOT}/lib/functions.sh"
default_prerm "$0" "$@"
[ -n "${IPKG_INSTROOT}" ] && exit 0
/etc/init.d/cloudflare-tunnel stop 2>/dev/null
docker rm -f cloudflare_tunnel >/dev/null 2>&1
"""

README = """# Cloudflare_Tunnel for OpenWrt / ImmortalWrt (ARMv8)

Requires OpenWrt Docker (`dockerd` / `luci-app-dockerman`) and at least 200 MB free on the USB/SSD storage.

Configuration is in `/etc/config/cloudflare-tunnel`:

    uci set cloudflare-tunnel.main.data_dir='/mnt/sda1/cloudflare_tunnel-data'
    uci set cloudflare-tunnel.main.port='8050'
    uci commit cloudflare-tunnel
    /etc/init.d/cloudflare-tunnel start

Set `option network 'host'` if tunnels need to reach `127.0.0.1` services running on the OpenWrt host.
Open the web UI at `http://<OpenWrt IP>:8050` to create the admin account and connect a Cloudflare API token.

Helper commands: `cloudflare-tunnel status`, `cloudflare-tunnel logs`, `cloudflare-tunnel url`.
"""


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--image-archive", required=True)
    p.add_argument("--version", default=VERSION)
    p.add_argument("--arch", default=ARCH)
    p.add_argument("--out", default=None)
    args = p.parse_args()

    root = Path(__file__).resolve().parent.parent
    archive = Path(args.image_archive).resolve()
    if not archive.is_file():
        raise FileNotFoundError(archive)
    epoch = int(time.time())
    image_bytes = archive.read_bytes()
    image_sha = hashlib.sha256(image_bytes).hexdigest()
    image_tag = f"cloudflare_tunnel:{args.version}-arm64"

    data_entries = [
        ("etc/config/cloudflare-tunnel", UCI_CONFIG.replace(IMAGE_TAG, image_tag).encode(), 0o644),
        ("etc/init.d/cloudflare-tunnel", INIT_SCRIPT.replace(IMAGE_TAG, image_tag).encode(), 0o755),
        ("etc/uci-defaults/99-cloudflare-tunnel", UCI_DEFAULTS.encode(), 0o755),
        ("usr/bin/cloudflare-tunnel", CLI_SCRIPT.encode(), 0o755),
        ("usr/share/cloudflare-tunnel/image.tar.gz", image_bytes, 0o644),
        ("usr/share/cloudflare-tunnel/image.sha256", (image_sha + "\n").encode(), 0o644),
        ("usr/share/cloudflare-tunnel/reference", (image_tag + "\n").encode(), 0o644),
        ("usr/share/cloudflare-tunnel/version", (args.version + "\n").encode(), 0o644),
        ("usr/share/cloudflare-tunnel/README.md", README.encode(), 0o644),
    ]
    data_gz = tar_gz(data_entries, epoch)
    installed_size = sum(len(d) for _, d, _ in data_entries)

    control = (
        f"Package: {PKG}\n"
        f"Version: {args.version}\n"
        f"Depends: libc\n"
        f"Section: net\n"
        f"Priority: optional\n"
        f"Architecture: {args.arch}\n"
        f"Maintainer: TYZH0310 <https://github.com/TYZH0310/Cloudflare_Tunnel>\n"
        f"Installed-Size: {installed_size}\n"
        f"Description: Cloudflare_Tunnel web UI for OpenWrt ARMv8 (aarch64)\n"
        f" Bundles the arm64 Docker image with cloudflared 2026.12.2 and an\n"
        f" OpenWrt init script. Requires OpenWrt Docker (dockerd). Web on 8050.\n"
    )
    control_gz = tar_gz(
        [
            ("control", control.encode(), 0o644),
            ("conffiles", b"/etc/config/cloudflare-tunnel\n", 0o644),
            ("postinst", POSTINST.encode(), 0o755),
            ("prerm", PRERM.encode(), 0o755),
        ],
        epoch,
    )

    ipk_entries = [
        ("debian-binary", b"2.0\n", 0o644),
        ("control.tar.gz", control_gz, 0o644),
        ("data.tar.gz", data_gz, 0o644),
    ]
    out = Path(args.out) if args.out else root / "release" / f"{PKG}_{args.version}_{args.arch}.ipk"
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w:gz", format=tarfile.PAX_FORMAT) as tf:
        add_bytes(tf, ".", b"", 0o755, epoch)
        for name, data, mode in ipk_entries:
            add_bytes(tf, name, data, mode, epoch)

    # Verify by unpacking the archive and checking key invariants.
    with tarfile.open(out, "r:*") as tf:
        names = set(tf.getnames())
        assert {"./debian-binary", "./control.tar.gz", "./data.tar.gz"} <= names
        assert tf.extractfile("./debian-binary").read() == b"2.0\n"
        with tarfile.open(fileobj=tf.extractfile("./control.tar.gz"), mode="r:*") as ct:
            c = ct.extractfile("./control").read().decode()
            assert f"Architecture: {args.arch}" in c
            assert f"Version: {args.version}" in c
            assert ct.getmember("./postinst").mode & 0o111
        with tarfile.open(fileobj=tf.extractfile("./data.tar.gz"), mode="r:*") as dt:
            assert dt.getmember("./etc/init.d/cloudflare-tunnel").mode & 0o111
            assert dt.getmember("./usr/bin/cloudflare-tunnel").mode & 0o111
            assert dt.extractfile("./usr/share/cloudflare-tunnel/image.sha256").read().decode().strip() == image_sha
            assert dt.extractfile("./usr/share/cloudflare-tunnel/image.tar.gz").read() == image_bytes

    ipk_sha = sha256_file(out)
    (out.parent / (out.name + ".sha256")).write_text(f"{ipk_sha}  {out.name}\n", encoding="ascii", newline="\n")
    print(json.dumps({
        "package": PKG,
        "version": args.version,
        "architecture": args.arch,
        "image_tag": image_tag,
        "image_sha256": image_sha,
        "ipk_bytes": out.stat().st_size,
        "ipk_sha256": ipk_sha,
        "path": str(out),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
