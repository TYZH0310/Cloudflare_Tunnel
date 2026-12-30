#!/usr/bin/env python3
"""Build a 飞牛 fnOS (.fpk) package bundling one single-architecture image.

Usage:
    python scripts/build-fpk.py --arch x86 --image-archive release/cloudflare_tunnel-0.0.0-amd64.tar.gz
    python scripts/build-fpk.py --arch arm --image-archive release/cloudflare_tunnel-0.0.0-armv7.tar.gz

The package is built with the official fnpack CLI (--nosign for sideloading),
then normalized so Linux lifecycle scripts keep LF line endings and 0755 mode
even when the package was built on Windows.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

FNPACK_VERSION = "1.3.4"
FNPACK_URLS = {
    ("windows", "amd64"): ("fnpack-1.3.4-windows-amd64", "26c2b71a39c6dd27f466caac9798976d9e20e415e379087f7dbda6f28dd60dea"),
    ("linux", "amd64"): ("fnpack-1.3.4-linux-amd64", None),
    ("linux", "arm"): ("fnpack-1.3.4-linux-arm", None),
    ("darwin", "amd64"): ("fnpack-1.3.4-darwin-amd64", None),
    ("darwin", "arm64"): ("fnpack-1.3.4-darwin-arm64", None),
}

ARCH_PLATFORM = {
    "x86": "x86",      # linux/amd64
    "armv7": "arm",    # linux/arm/v7
    "arm64": "arm",    # linux/arm64
    "arm": "arm",      # alias for ARM devices
}

TEXT_NAMES = {
    "manifest", "docker-compose.yaml", "config", "resource", "privilege",
    "reference", "image.sha256", "health.json",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def is_text(name: str, data: bytes) -> bool:
    base = name.rsplit("/", 1)[-1]
    if base in TEXT_NAMES or name.startswith("cmd/") or name.startswith("wizard/") or name.startswith("app/ui/config"):
        return True
    return b"\x00" not in data[:8192]


def normalize_data(name: str, data: bytes) -> bytes:
    if not is_text(name, data):
        return data
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return data.replace(b"\r\n", b"\n")


def mode_for(name: str, is_dir: bool) -> int:
    if is_dir:
        return 0o755
    return 0o755 if name.startswith("cmd/") else 0o644


def get_fnpack(explicit: str | None) -> str:
    if explicit:
        return explicit
    found = shutil.which("fnpack")
    if found:
        return found
    key = (platform.system().lower(), platform.machine().lower())
    if key == ("windows", "x86_64"):
        key = ("windows", "amd64")
    if key == ("linux", "aarch64"):
        key = ("linux", "arm64")
    if key not in FNPACK_URLS:
        raise RuntimeError(f"no official fnpack download for {key}; pass --fnpack")
    filename, expected = FNPACK_URLS[key]
    cache = Path(tempfile.gettempdir()) / "cfm-fnpack"
    cache.mkdir(parents=True, exist_ok=True)
    exe = cache / (filename + ".exe" if key[0] == "windows" else filename)
    if not exe.exists():
        suffix = filename.split("1.3.4-", 1)[1]
        url = f"https://static2.fnnas.com/fnpack/{FNPACK_VERSION}-{suffix}"
        print(f"downloading fnpack {FNPACK_VERSION} from {url}", flush=True)
        urllib.request.urlretrieve(url, exe)
    if expected:
        got = sha256_file(exe)
        if got != expected:
            raise RuntimeError(f"fnpack SHA-256 mismatch: {got} != {expected}")
    exe.chmod(0o755)
    return str(exe)


def normalize_inner_app_tgz(raw: bytes, epoch: int) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as src:
        with tarfile.open(fileobj=out, mode="w:gz", format=tarfile.PAX_FORMAT) as dst:
            for member in src.getmembers():
                data = src.extractfile(member).read() if member.isfile() else b""
                data = normalize_data(member.name, data)
                ti = tarfile.TarInfo(member.name)
                ti.mtime = epoch
                ti.mode = mode_for(member.name, member.isdir())
                ti.uid = 0
                ti.gid = 0
                ti.uname = "root"
                ti.gname = "root"
                if member.isdir():
                    ti.type = tarfile.DIRTYPE
                    ti.size = 0
                    dst.addfile(ti)
                elif member.isfile():
                    ti.type = tarfile.REGTYPE
                    ti.size = len(data)
                    dst.addfile(ti, io.BytesIO(data))
    return out.getvalue()


def normalize_fpk(src: Path, dst: Path, epoch: int) -> None:
    with tarfile.open(src, "r:*") as t:
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w", format=tarfile.PAX_FORMAT) as w:
            for m in t.getmembers():
                data = t.extractfile(m).read() if m.isfile() else b""
                if m.name == "app.tgz":
                    data = normalize_inner_app_tgz(data, epoch)
                else:
                    data = normalize_data(m.name, data)
                ti = tarfile.TarInfo(m.name)
                ti.mtime = epoch
                ti.mode = mode_for(m.name, m.isdir())
                ti.uid = 0
                ti.gid = 0
                ti.uname = "root"
                ti.gname = "root"
                if m.isdir():
                    ti.type = tarfile.DIRTYPE
                    ti.size = 0
                    w.addfile(ti)
                elif m.isfile():
                    ti.type = tarfile.REGTYPE
                    ti.size = len(data)
                    w.addfile(ti, io.BytesIO(data))
    dst.write_bytes(out.getvalue())


def restore_utf8_and_checksum(fp: Path, staging: Path) -> None:
    """fnpack on Windows mangles UTF-8 text; restore clean UTF-8 and fix app.tgz checksum."""
    with tarfile.open(fp, "r:*") as t:
        app_tgz = t.extractfile("app.tgz").read()
        manifest = normalize_data("manifest", t.extractfile("manifest").read()).decode("utf-8")
        manifest = re.sub(r"(?m)^checksum\s*=.*$", "checksum                   = " + hashlib.md5(app_tgz).hexdigest(), manifest)
        replacements = {"manifest": manifest.encode("utf-8")}
        for rel in ("wizard/install", "wizard/upgrade", "wizard/uninstall", "config/privilege", "config/resource", "app/ui/config", "app/docker/docker-compose.yaml"):
            src = staging / rel
            if src.is_file():
                replacements[rel] = normalize_data(rel, src.read_bytes())
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w", format=tarfile.PAX_FORMAT) as w:
            for m in t.getmembers():
                data = replacements.get(m.name)
                if data is None and m.isfile():
                    data = normalize_data(m.name, t.extractfile(m).read())
                ti = tarfile.TarInfo(m.name)
                ti.mtime = m.mtime
                ti.mode = mode_for(m.name, m.isdir())
                ti.uid = 0
                ti.gid = 0
                ti.uname = "root"
                ti.gname = "root"
                if m.isdir():
                    ti.type = tarfile.DIRTYPE
                    ti.size = 0
                    w.addfile(ti)
                elif m.isfile():
                    assert data is not None
                    ti.type = tarfile.REGTYPE
                    ti.size = len(data)
                    w.addfile(ti, io.BytesIO(data))
    fp.write_bytes(out.getvalue())


def verify_fpk(path: Path, version: str, arch: str, image_sha: str) -> dict:
    with tarfile.open(path, "r:*") as t:
        names = set(t.getnames())
        required = {
            "manifest", "ICON.PNG", "ICON_256.PNG", "app.tgz",
            "config/privilege", "config/resource", "wizard/install", "cmd/main",
            "cmd/image", "cmd/storage", "cmd/install_callback",
            "cmd/upgrade_callback", "cmd/uninstall_callback",
        }
        missing = required - names
        if missing:
            raise RuntimeError(f"FPK missing files: {sorted(missing)}")
        manifest = normalize_data("manifest", t.extractfile("manifest").read()).decode()
        assert "\ufffd" not in manifest, "manifest has invalid UTF-8 characters"
        assert re.search(rf"(?m)^version\s*=\s*{re.escape(version)}\s*$", manifest), "version mismatch"
        assert re.search(rf"(?m)^platform\s*=\s*{ARCH_PLATFORM[arch]}\s*$", manifest), "platform mismatch"
        assert re.search(r"(?m)^service_port\s*=\s*8050\s*$", manifest), "service_port mismatch"
        app_tgz = t.extractfile("app.tgz").read()
        checksum = re.search(r"(?m)^checksum\s*=\s*([0-9a-f]{32})\s*$", manifest)
        assert checksum and checksum.group(1) == hashlib.md5(app_tgz).hexdigest(), "app.tgz checksum mismatch"
        wizard = normalize_data("wizard/install", t.extractfile("wizard/install").read()).decode()
        assert "\ufffd" not in wizard, "wizard/install has invalid UTF-8 characters"
        main_mode = t.getmember("cmd/main").mode
        assert main_mode & 0o111, f"cmd/main not executable: {oct(main_mode)}"
        with tarfile.open(fileobj=io.BytesIO(app_tgz), mode="r:*") as inner:
            inner_names = set(inner.getnames())
            assert {"ui/config", "ui/images/icon_64.png", "ui/images/icon_256.png", "docker/docker-compose.yaml"} <= inner_names, "app.tgz missing UI or compose"
            assert "image/image.tar.gz" in inner_names, "bundled image missing"
            assert "image/image.sha256" in inner_names, "bundled image checksum missing"
            assert "image/reference" in inner_names, "bundled image reference missing"
            got_sha = inner.extractfile("image/image.sha256").read().decode().strip()
            assert got_sha == image_sha, "bundled image checksum mismatch"
            ref = inner.extractfile("image/reference").read().decode().strip()
            assert ref == f"cloudflare_tunnel:{version}-{arch}", f"unexpected image ref: {ref}"
            compose = inner.extractfile("docker/docker-compose.yaml").read().decode()
            assert f"image: cloudflare_tunnel:{version}-{arch}" in compose, "compose image mismatch"
            assert "pull_policy: never" in compose, "compose must not pull online"
            assert "8050" in compose, "compose port mismatch"
    return {
        "version": version,
        "arch": arch,
        "fnos_platform": ARCH_PLATFORM[arch],
        "image_reference": f"cloudflare_tunnel:{version}-{arch}",
        "image_sha256": image_sha,
        "fpk_bytes": path.stat().st_size,
        "fpk_sha256": sha256_file(path),
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", default="0.0.0")
    p.add_argument("--arch", choices=sorted(ARCH_PLATFORM), required=True)
    p.add_argument("--image-archive", required=True, help="docker save tar.gz of the matching architecture")
    p.add_argument("--fnpack", default=None, help="path to fnpack binary (default: download official 1.3.4)")
    p.add_argument("--out", default=None)
    p.add_argument("--summary", default=None)
    args = p.parse_args()

    root = Path(__file__).resolve().parent.parent
    src = root / "deploy" / "fnos" / "fpk"
    image_archive = Path(args.image_archive).resolve()
    if not image_archive.is_file():
        raise FileNotFoundError(image_archive)
    image_sha = sha256_file(image_archive)
    fnpack = get_fnpack(args.fnpack)
    epoch = int(time.time())

    with tempfile.TemporaryDirectory(prefix="cfm-fpk-") as td:
        staging = Path(td) / "cloudflare_tunnel"
        shutil.copytree(src, staging)
        for junk in staging.rglob(".DS_Store"):
            junk.unlink()
        for f in staging.rglob("*"):
            if f.is_file():
                f.write_bytes(normalize_data(f.relative_to(staging).as_posix(), f.read_bytes()))

        manifest = staging / "manifest"
        text = manifest.read_text(encoding="utf-8")
        text = text.replace("version               = 0.0.0", f"version               = {args.version}")
        text = text.replace("platform              = x86", f"platform              = {ARCH_PLATFORM[args.arch]}")
        manifest.write_text(text, encoding="utf-8", newline="\n")

        compose = staging / "app" / "docker" / "docker-compose.yaml"
        compose.write_text(
            compose.read_text(encoding="utf-8").replace(
                "image: cloudflare_tunnel:0.0.0-x86",
                f"image: cloudflare_tunnel:{args.version}-{args.arch}",
            ),
            encoding="utf-8",
            newline="\n",
        )

        image_dir = staging / "app" / "image"
        image_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(image_archive, image_dir / "image.tar.gz")
        (image_dir / "image.sha256").write_text(image_sha + "\n", encoding="ascii", newline="\n")
        (image_dir / "reference").write_text(f"cloudflare_tunnel:{args.version}-{args.arch}\n", encoding="ascii", newline="\n")

        print(f"running fnpack build --nosign for {args.arch} ({ARCH_PLATFORM[args.arch]})", flush=True)
        res = subprocess.run([fnpack, "build", "--nosign"], cwd=staging, capture_output=True, text=True)
        print(res.stdout.strip())
        if res.returncode != 0:
            print(res.stderr.strip(), file=sys.stderr)
            raise RuntimeError(f"fnpack build failed with code {res.returncode}")
        built = staging / "cloudflare_tunnel.fpk"
        if not built.is_file():
            raise RuntimeError("fnpack did not produce cloudflare_tunnel.fpk")

        out = Path(args.out) if args.out else root / "release" / f"cloudflare_tunnel-{args.version}-{args.arch}-fnos.fpk"
        out.parent.mkdir(parents=True, exist_ok=True)
        normalize_fpk(built, out, epoch)
        restore_utf8_and_checksum(out, staging)

    summary = verify_fpk(out, args.version, args.arch, image_sha)
    (out.parent / (out.name + ".sha256")).write_text(f"{summary['fpk_sha256']}  {out.name}\n", encoding="ascii", newline="\n")
    print(json.dumps(summary, indent=2))
    if args.summary:
        Path(args.summary).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
