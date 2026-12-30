#!/usr/bin/env python3
"""Assemble one single-architecture Docker image archive from a pulled base.

This is a dependency-free fallback for environments without a Docker daemon.
The normal build path is Dockerfile + scripts/build-images.sh. This script
applies the same runtime files and image configuration as the runtime stage of
the Dockerfile, on top of an already-pulled Node 22 base image tarball.

Only Python's standard library is required. The output is a Docker-loadable
.tar.gz archive with exactly one image and one architecture.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import struct
import sys
import tarfile
import time
from pathlib import Path

ARCHES = {
    # arch: (docker config architecture, ELF e_machine, ELF class, hard-float ARM)
    "amd64": ("amd64", 62, 2, False),
    "armv7": ("arm", 40, 1, True),
    "arm64": ("arm64", 183, 2, False),
}

ENV = {
    "NODE_ENV": "production",
    "SERVICE_BACKEND": "process",
    "CLOUDFLARED_BIN": "/usr/local/bin/cloudflared",
    "DATA_DIR": "/data",
    "ETC_DIR": "/data/etc",
    "WEB_DIST": "/app/web",
    "PORT": "8050",
}

HEALTHCHECK = (
    "fetch('http://127.0.0.1:' + (process.env.PORT || 8050) + '/api/health')"
    ".then((r) => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def elf_info(data: bytes) -> dict:
    if len(data) < 64 or data[:4] != b"\x7fELF":
        raise ValueError("not an ELF binary")
    cls = data[4]
    endian = "<" if data[5] == 1 else ">"
    machine = struct.unpack_from(endian + "H", data, 18)[0]
    flags = struct.unpack_from(endian + "I", data, 36 if cls == 1 else 48)[0]
    return {"class": cls, "machine": machine, "flags": flags, "hard_float": bool(flags & 0x400)}


def assert_elf(label: str, data: bytes, arch: str, require_hard_float: bool = True) -> None:
    _, machine, cls, hard_float = ARCHES[arch]
    info = elf_info(data)
    if info["class"] != cls or info["machine"] != machine:
        raise ValueError(f"{label}: ELF class/machine {info['class']}/{info['machine']} does not match {arch} ({cls}/{machine})")
    if hard_float and require_hard_float and not info["hard_float"]:
        raise ValueError(f"{label}: ARM binary is not hard-float (e_flags={info['flags']:#x})")


def tar_bytes(entries: list[tuple[str, bytes | None, int, int, int]], mtime: int) -> bytes:
    """entries: (name, bytes-or-None-for-directory, mode, uid, gid)."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.PAX_FORMAT) as tf:
        for name, data, mode, uid, gid in entries:
            ti = tarfile.TarInfo(name)
            ti.mtime = mtime
            ti.mode = mode
            ti.uid = uid
            ti.gid = gid
            ti.uname = "root" if uid == 0 else "tunnelmgr"
            ti.gname = "root" if gid == 0 else "tunnelmgr"
            if data is None:
                ti.type = tarfile.DIRTYPE
                ti.size = 0
                tf.addfile(ti)
            else:
                ti.type = tarfile.REGTYPE
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
    return out.getvalue()


def read_base_file(src: tarfile.TarFile, members: dict[str, tarfile.TarInfo], layers: list[str], path: str, limit: int | None = None) -> bytes | None:
    value: bytes | None = None
    for layer_name in layers:
        member = members[layer_name]
        data = src.extractfile(member)
        assert data is not None
        with tarfile.open(fileobj=data, mode="r:*") as layer:
            try:
                f = layer.getmember(path)
            except KeyError:
                continue
            if f.isfile():
                stream = layer.extractfile(f)
                assert stream is not None
                value = stream.read(limit) if limit is not None else stream.read()
    return value


def add_base_file(dst: tarfile.TarFile, src: tarfile.TarFile, member: tarfile.TarInfo) -> None:
    data = src.extractfile(member)
    assert data is not None
    ti = tarfile.TarInfo(member.name)
    ti.size = member.size
    ti.mode = member.mode
    ti.uid = member.uid
    ti.gid = member.gid
    ti.mtime = member.mtime
    dst.addfile(ti, data)


def add_bytes(dst: tarfile.TarFile, name: str, data: bytes, mtime: int) -> None:
    ti = tarfile.TarInfo(name)
    ti.size = len(data)
    ti.mode = 0o644
    ti.uid = 0
    ti.gid = 0
    ti.mtime = mtime
    dst.addfile(ti, io.BytesIO(data))


def build_layer(args, base: tarfile.TarFile, base_members: dict[str, tarfile.TarInfo], layers: list[str], mtime: int) -> bytes:
    passwd = read_base_file(base, base_members, layers, "etc/passwd")
    group = read_base_file(base, base_members, layers, "etc/group")
    if passwd is None or group is None:
        raise ValueError("base image has no /etc/passwd or /etc/group")
    passwd = passwd.rstrip(b"\n") + b"\ntunnelmgr:x:10001:10001::/data:/usr/sbin/nologin\n"
    group = group.rstrip(b"\n") + b"\ntunnelmgr:x:10001:\n"

    entries: list[tuple[str, bytes | None, int, int, int]] = []
    entries.append(("etc/passwd", passwd, 0o644, 0, 0))
    entries.append(("etc/group", group, 0o644, 0, 0))
    entries.append(("etc/ssl", None, 0o755, 0, 0))
    entries.append(("etc/ssl/certs", None, 0o755, 0, 0))
    entries.append(("etc/ssl/certs/ca-certificates.crt", Path(args.ca_bundle).read_bytes(), 0o644, 0, 0))
    entries.append(("usr/local/bin/cloudflared", Path(args.cloudflared).read_bytes(), 0o755, 0, 0))
    entries.append(("usr/bin/tini", Path(args.tini).read_bytes(), 0o755, 0, 0))
    entries.append(("app", None, 0o755, 0, 0))
    entries.append(("app/server.mjs", Path(args.server).read_bytes(), 0o644, 0, 0))
    entries.append(("app/web", None, 0o755, 0, 0))

    web = Path(args.web_dist)
    for root, dirs, files in os.walk(web):
        dirs.sort()
        files.sort()
        rel_root = Path(root).relative_to(web)
        if rel_root != Path("."):
            entries.append((f"app/web/{rel_root.as_posix()}", None, 0o755, 0, 0))
        for filename in files:
            p = Path(root) / filename
            rel = Path("app/web") / rel_root / filename
            if p.is_symlink():
                raise ValueError(f"unexpected symlink in web dist: {p}")
            entries.append((rel.as_posix(), p.read_bytes(), 0o644, 0, 0))

    entries.append(("app/LICENSE", Path(args.license).read_bytes(), 0o644, 0, 0))
    entries.append(("app/NOTICE.md", Path(args.notice).read_bytes(), 0o644, 0, 0))
    entries.append(("data", None, 0o755, 10001, 10001))
    return tar_bytes(entries, mtime)


def validate(args, out_path: Path) -> dict:
    with tarfile.open(out_path, "r:*") as tf:
        manifest = json.load(tf.extractfile("manifest.json"))
        entry = manifest[0]
        cfg = json.load(tf.extractfile(entry["Config"]))
        members = {m.name: m for m in tf.getmembers()}
        assert len(entry["Layers"]) == len(cfg["rootfs"]["diff_ids"])
        for name, diff_id in zip(entry["Layers"], cfg["rootfs"]["diff_ids"]):
            raw = tf.extractfile(members[name])
            assert raw is not None
            # Base layers are gzip-compressed; verify their uncompressed digest.
            data = raw.read()
            if name.endswith(".gz"):
                data = gzip.decompress(data)
            assert sha256(data) == diff_id.removeprefix("sha256:"), f"diff_id mismatch for {name}"

        def file_from_layer(layer_name: str, path: str, limit: int | None = None) -> bytes:
            raw = tf.extractfile(members[layer_name])
            assert raw is not None
            with tarfile.open(fileobj=raw, mode="r:*") as layer:
                stream = layer.extractfile(path)
                assert stream is not None
                return stream.read(limit) if limit is not None else stream.read()

        new_layer = entry["Layers"][-1]
        cloudflared_data = file_from_layer(new_layer, "usr/local/bin/cloudflared")
        # Go's linker does not set EF_ARM_ABI_FLOAT_HARD even for GOARM=7, so
        # the ARMv7 check uses the Go build metadata instead of the ELF flag.
        assert_elf("cloudflared", cloudflared_data, args.arch, require_hard_float=False)
        if args.arch == "armv7":
            if b"GOARCH=arm" not in cloudflared_data or b"GOARM=7" not in cloudflared_data:
                raise ValueError("cloudflared: ARMv7 build metadata (GOARCH=arm, GOARM=7) not found")
        assert_elf("tini", file_from_layer(new_layer, "usr/bin/tini"), args.arch)
        # Node is in the base image; make sure the base architecture matches too.
        node_header = None
        for layer_name in entry["Layers"][:-1]:
            try:
                node_header = file_from_layer(layer_name, "usr/local/bin/node", 64)
            except KeyError:
                continue
        if node_header is None:
            raise ValueError("base image has no /usr/local/bin/node")
        assert_elf("node", node_header, args.arch)
        passwd = file_from_layer(new_layer, "etc/passwd")
        if b"tunnelmgr:x:10001:10001::/data:" not in passwd:
            raise ValueError("tunnelmgr missing from /etc/passwd")
        assert cfg["os"] == "linux"
        assert cfg["architecture"] == ARCHES[args.arch][0]
        assert cfg["config"]["User"] == "tunnelmgr"
        assert cfg["config"]["Entrypoint"] == ["/usr/bin/tini", "--"]
        assert cfg["config"]["Cmd"] == ["node", "--disable-warning=ExperimentalWarning", "/app/server.mjs"]
        assert cfg["config"]["Volumes"] == {"/data": {}}
        assert cfg["config"]["ExposedPorts"] == {"8050/tcp": {}}
        assert cfg["config"]["Healthcheck"]["Test"][0] == "CMD"
        assert "8050" in " ".join(cfg["config"]["Env"])
        return {
            "tag": entry["RepoTags"][0],
            "tags": entry["RepoTags"],
            "architecture": cfg["architecture"],
            "variant": cfg.get("variant", ""),
            "os": cfg["os"],
            "config_sha256": sha256(tf.extractfile(entry["Config"]).read()),
            "new_layer_sha256": new_layer.removesuffix(".tar.gz"),
            "diff_id": cfg["rootfs"]["diff_ids"][-1],
            "cloudflared_elf": elf_info(cloudflared_data),
            "cloudflared_goarm": 7 if args.arch == "armv7" else None,
            "tini_elf": elf_info(file_from_layer(new_layer, "usr/bin/tini")),
            "node_elf": elf_info(node_header),
            "archive_bytes": out_path.stat().st_size,
        }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--arch", choices=ARCHES, required=True)
    p.add_argument("--base", required=True, help="docker-save tar(.gz) of node:22-bookworm-slim for this architecture")
    p.add_argument("--cloudflared", required=True)
    p.add_argument("--tini", required=True)
    p.add_argument("--ca-bundle", required=True)
    p.add_argument("--server", required=True)
    p.add_argument("--web-dist", required=True)
    p.add_argument("--license", required=True)
    p.add_argument("--notice", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--tag", required=True)
    p.add_argument("--latest-tag", default="")
    p.add_argument("--source-date-epoch", type=int, default=int(time.time()))
    p.add_argument("--out", required=True)
    p.add_argument("--summary", help="write the validation summary JSON here")
    args = p.parse_args()

    epoch = args.source_date_epoch
    timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tarfile.open(args.base, "r:*") as base:
        base_manifest = json.load(base.extractfile("manifest.json"))
        base_entry = base_manifest[0]
        base_cfg = json.load(base.extractfile(base_entry["Config"]))
        base_members = {m.name: m for m in base.getmembers()}
        layers = list(base_entry["Layers"])

        # Build and digest the new layer.
        layer_raw = build_layer(args, base, base_members, layers, epoch)
        diff_id = "sha256:" + sha256(layer_raw)
        layer_gz = gzip.compress(layer_raw, compresslevel=6, mtime=epoch)
        new_layer_name = sha256(layer_gz) + ".tar.gz"

        cfg = json.loads(json.dumps(base_cfg))
        expected_arch = ARCHES[args.arch][0]
        if cfg.get("architecture") != expected_arch:
            raise ValueError(f"base architecture {cfg.get('architecture')} does not match requested {args.arch}")
        cfg["os"] = "linux"
        if args.arch == "armv7":
            cfg["variant"] = "v7"
        elif args.arch == "arm64" and cfg.get("variant") not in (None, "", "v8"):
            cfg["variant"] = "v8"

        c = cfg.setdefault("config", {})
        env = [e for e in c.get("Env", []) if e.split("=", 1)[0] not in ENV]
        env.extend(f"{k}={v}" for k, v in ENV.items())
        c["Env"] = env
        c["Entrypoint"] = ["/usr/bin/tini", "--"]
        c["Cmd"] = ["node", "--disable-warning=ExperimentalWarning", "/app/server.mjs"]
        c["User"] = "tunnelmgr"
        c["ExposedPorts"] = {"8050/tcp": {}}
        c["Volumes"] = {"/data": {}}
        labels = dict(c.get("Labels") or {})
        labels.update(
            {
                "org.opencontainers.image.title": "Cloudflare_Tunnel",
                "org.opencontainers.image.description": "Web UI for Cloudflare Tunnels with the cloudflared connector bundled",
                "org.opencontainers.image.version": args.version,
                "org.opencontainers.image.licenses": "MIT",
            }
        )
        c["Labels"] = labels
        c["Healthcheck"] = {
            "Test": ["CMD", "node", "-e", HEALTHCHECK],
            "Interval": 30_000_000_000,
            "Timeout": 5_000_000_000,
            "StartPeriod": 10_000_000_000,
        }
        c["StopSignal"] = "SIGTERM"
        cfg["created"] = timestamp
        cfg.setdefault("history", []).append(
            {
                "created": timestamp,
                "created_by": "scripts/assemble-oci.py (offline equivalent of the Dockerfile runtime stage)",
                "comment": "app, bundled cloudflared, tini, CA bundle, tunnelmgr user",
            }
        )
        cfg["rootfs"].setdefault("diff_ids", []).append(diff_id)

        cfg_bytes = json.dumps(cfg, separators=(",", ":"), ensure_ascii=False).encode()
        config_name = sha256(cfg_bytes) + ".json"
        new_manifest = [
            {
                "Config": config_name,
                "RepoTags": [t for t in (args.tag, args.latest_tag) if t],
                "Layers": layers + [new_layer_name],
            }
        ]
        manifest_bytes = json.dumps(new_manifest, indent=2).encode()

        # Stream the final archive; base layers are copied byte-for-byte.
        with tarfile.open(out_path, "w:gz", compresslevel=6, format=tarfile.PAX_FORMAT) as dst:
            for base_layer_name in layers:
                add_base_file(dst, base, base_members[base_layer_name])
            add_bytes(dst, new_layer_name, layer_gz, epoch)
            add_bytes(dst, config_name, cfg_bytes, epoch)
            add_bytes(dst, "manifest.json", manifest_bytes, epoch)

    summary = validate(args, out_path)
    summary["version"] = args.version
    summary["source_date_epoch"] = epoch
    print(json.dumps(summary, indent=2))
    if args.summary:
        Path(args.summary).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
