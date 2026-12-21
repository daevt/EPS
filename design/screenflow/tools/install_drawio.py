"""Detect OS and CPU, download the matching pinned official draw.io Desktop build, verify its SHA-256 and unpack it under tools/drawio/."""
import argparse
import hashlib
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

VERSION = "32.7.4"
BASE = f"https://github.com/jgraph/drawio-desktop/releases/download/v{VERSION}/"
DEFAULT_DEST = Path(__file__).parent / "drawio"

# target -> (asset, sha256 from the release's Files-SHA256-Hashes.txt, kind)
ASSETS = {
    "linux-x64": (f"drawio-amd64-{VERSION}.deb", "ffd8c110f1df8cde26a7fbd801212bd8381d257879f424a2191ec4cc491aa50b", "deb"),
    "linux-arm64": (f"drawio-arm64-{VERSION}.deb", "562fe7e0e108342a60019cb3fbd8500b8ba3a3e532cb34b6ac63e5a7a98e998f", "deb"),
    "windows-x64": (f"draw.io-{VERSION}-windows.zip", "0d29e3481bfcf933ed6d297e561b32b427bf6c91aaf3ab3fdfc2929e50f0a318", "zip"),
    "windows-arm64": (f"draw.io-arm64-{VERSION}-windows-arm64-no-installer.exe", "91e16896a359e7d4ee67d8390f997151b918e8cd6f0753ebba0747f2bb8eac8d", "exe"),
    "macos-x64": (f"draw.io-x64-{VERSION}.zip", "8e6f1490468fdc54e39bc65ab11f68ec1e7d2bf68c89ca31d1c98dd3f33366e7", "zip"),
    "macos-arm64": (f"draw.io-arm64-{VERSION}.zip", "15930208cd3b2fb7775318557cc689197fec3115a8fff671001dff73f4bacab4", "zip"),
}
EXE_NAMES = {"linux": ["drawio"], "windows": ["draw.io.exe", "draw.io-arm64-*.exe"], "macos": ["draw.io"]}


def detect():
    system = {"linux": "linux", "win32": "windows", "darwin": "macos"}.get(sys.platform)
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64" if machine in ("x86_64", "amd64") else None
    if not system or not arch:
        sys.exit(f"unsupported platform {sys.platform}/{machine}; install draw.io Desktop manually and set DRAWIO_CMD")
    return f"{system}-{arch}"


def find_exe(dest, target=None):
    """Locate the draw.io executable inside an unpacked install; None when absent."""
    system = (target or detect()).split("-")[0]
    root = Path(dest) / "app"
    if not root.exists():
        return None
    for pat in EXE_NAMES[system]:
        for p in sorted(root.rglob(pat)):
            if not p.is_file():
                continue
            if system == "macos" and "Contents/MacOS" not in p.as_posix():
                continue
            if system == "linux" and p.parent.name != "drawio":
                continue
            return p
    return None


def ar_members(blob):
    pos = 8
    while pos < len(blob):
        name = blob[pos:pos + 16].decode().strip().rstrip("/")
        size = int(blob[pos + 48:pos + 58])
        yield name, blob[pos + 60:pos + 60 + size]
        pos += 60 + size + (size % 2)


def unpack(kind, blob, asset, dest):
    app = dest / "app"
    app.mkdir(parents=True, exist_ok=True)
    if kind == "deb":
        for name, data in ar_members(blob):
            if name.startswith("data.tar"):
                tmp = dest / name
                tmp.write_bytes(data)
                with tarfile.open(tmp) as t:
                    t.extractall(app, filter="tar")
                tmp.unlink()
    elif kind == "exe":
        (app / asset).write_bytes(blob)
    else:
        tmp = dest / asset
        tmp.write_bytes(blob)
        if sys.platform == "darwin" and shutil.which("ditto"):
            subprocess.run(["ditto", "-x", "-k", str(tmp), str(app)], check=True)
        elif shutil.which("unzip"):
            subprocess.run(["unzip", "-q", "-o", str(tmp), "-d", str(app)], check=True)
        else:
            with zipfile.ZipFile(tmp) as z:
                z.extractall(app)
        tmp.unlink()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", choices=sorted(ASSETS), help="override the detected platform")
    ap.add_argument("--dest", type=Path, default=DEFAULT_DEST, help="install folder (default: tools/drawio)")
    ap.add_argument("--force", action="store_true", help="reinstall even if already present")
    a = ap.parse_args()
    target = a.target or detect()
    exe = find_exe(a.dest, target)
    if exe and not a.force:
        print(f"already installed: {exe}")
        return 0
    asset, digest, kind = ASSETS[target]
    print(f"{target}: downloading {BASE + asset}")
    with urllib.request.urlopen(BASE + asset) as r:
        blob = r.read()
    if hashlib.sha256(blob).hexdigest() != digest:
        print("checksum mismatch; refusing to unpack", file=sys.stderr)
        return 1
    if (a.dest / "app").exists():
        shutil.rmtree(a.dest / "app")
    unpack(kind, blob, asset, a.dest)
    exe = find_exe(a.dest, target)
    if not exe:
        print("unpacked, but the executable was not found", file=sys.stderr)
        return 1
    if target.startswith(("linux", "macos")):
        exe.chmod(0o755)
    print(f"installed: {exe}")
    return 0


if __name__ == "__main__":
    sys.exit(main())