"""Render the screenflow .drawio files to PNG, SVG and PDF with the official draw.io CLI and record source hashes in renders/manifest.json."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "tools"))
from install_drawio import DEFAULT_DEST, find_exe  # noqa: E402

WIN_CLI = Path(r"C:\Program Files\draw.io\draw.io.exe")


def find_cli():
    local = find_exe(DEFAULT_DEST)
    for c in (os.environ.get("DRAWIO_CMD"), str(local) if local else None, shutil.which("drawio"), str(WIN_CLI) if WIN_CLI.exists() else None):
        if c:
            return c
    sys.exit("draw.io CLI not found: run `uv run python tools/install_drawio.py` or set DRAWIO_CMD")


def run(cli, args):
    cmd = [cli, "--no-sandbox", "-x", *args] if sys.platform.startswith("linux") else [cli, "-x", *args]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-400:])


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def safe(name):
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name).strip("_")


def jobs(only):
    for sub, per_page in (("diagrams", False), ("wireframes", True)):
        for f in sorted((ROOT / sub).glob("*.drawio")):
            if only and only not in f.stem:
                continue
            names = [d.get("name") for d in ET.parse(f).getroot().iter("diagram")]
            yield f, sub, names, per_page


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--only", help="substring of a file name, for example SF_03")
    ap.add_argument("--formats", default="png,svg,pdf", help="for flow diagrams; wireframe pages are PNG plus one PDF per file")
    a = ap.parse_args()
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
        os.execvp("xvfb-run", ["xvfb-run", "-a", sys.executable, *sys.argv])
    cli = find_cli()
    out_root, manifest = ROOT / "renders", {}
    mpath = out_root / "manifest.json"
    old = json.loads(mpath.read_text()) if mpath.exists() else {}
    for f, sub, names, per_page in jobs(a.only):
        out = out_root / sub
        out.mkdir(parents=True, exist_ok=True)
        digest = sha(f)
        for stale in out.glob(f"{f.stem}[._]*"):
            stale.unlink()
        for k in [k for k in old if k.startswith(f"renders/{sub}/{f.stem}") and k[len(f"renders/{sub}/{f.stem}")] in "._"]:
            del old[k]
        if per_page:
            for i, n in enumerate(names):
                target = out / f"{f.stem}_{safe(n)}.png"
                run(cli, ["-f", "png", "-p", str(i + 1), "--width", "1400", "-o", str(target), str(f)])
                manifest[target.relative_to(ROOT).as_posix()] = digest
            target = out / f"{f.stem}.pdf"
            run(cli, ["-f", "pdf", "-a", "-o", str(target), str(f)])
            manifest[target.relative_to(ROOT).as_posix()] = digest
        else:
            for fmt in a.formats.split(","):
                target = out / f"{f.stem}.{fmt}"
                run(cli, ["-f", fmt, *(["--width", "2000"] if fmt == "png" else []), "-o", str(target), str(f)])
                manifest[target.relative_to(ROOT).as_posix()] = digest
        print(f"rendered {f.name}")
    old.update(manifest)
    mpath.write_text(json.dumps(old, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
