"""Validate .drawio files (structure, ids, edges, embedded images) and optionally check that renders/manifest.json hashes still match the sources."""
import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def check(path):
    out = []
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as e:
        return [f"{path}: not well-formed XML ({e})"]
    if root.tag != "mxfile":
        out.append(f"{path}: root is not mxfile")
    for d in root.iter("diagram"):
        tag = f"{path.name} [{d.get('name')}]"
        cells = list(d.iter("mxCell"))
        ids = [c.get("id") for c in cells]
        out += [f"{tag}: duplicate id {i}" for i in sorted(set(ids)) if ids.count(i) > 1]
        if "0" not in ids or "1" not in ids:
            out.append(f"{tag}: missing root cells 0 and 1")
        idset = set(ids)
        for c in cells:
            cid = c.get("id")
            if c.get("edge") == "1":
                for k in ("source", "target"):
                    if c.get(k) not in idset:
                        out.append(f"{tag}: edge {cid} has missing {k}")
                g = c.find("mxGeometry")
                if g is None or g.get("relative") != "1":
                    out.append(f"{tag}: edge {cid} lacks relative geometry")
            elif c.get("vertex") == "1":
                if c.find("mxGeometry") is None:
                    out.append(f"{tag}: vertex {cid} lacks geometry")
                if c.get("parent") not in idset:
                    out.append(f"{tag}: vertex {cid} has missing parent")
            if "data:image" in (c.get("style") or "") or "shape=image" in (c.get("style") or ""):
                out.append(f"{tag}: cell {cid} embeds an image; diagrams must stay native")
    return out


def check_renders(root_dir):
    mpath = root_dir / "renders/manifest.json"
    if not mpath.exists():
        return [f"{mpath} not found; render first"]
    out = []
    for rel, digest in json.loads(mpath.read_text()).items():
        target = root_dir / rel
        if not target.exists():
            out.append(f"missing render {rel}")
            continue
        parts = rel.split("/")
        src_dir = root_dir / "report/figures_src" if parts[0] == "report" else root_dir / parts[1]
        stem = target.stem
        src = None
        for f in src_dir.glob("*.drawio"):
            if stem == f.stem or stem.startswith(f.stem + "_"):
                src = f
        if src is None:
            out.append(f"no source for render {rel}")
        elif hashlib.sha256(src.read_bytes()).hexdigest() != digest:
            out.append(f"stale render {rel}: {src.name} changed after rendering")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("paths", nargs="*", help="files or folders; default: screenflow/")
    ap.add_argument("--renders", action="store_true", help="also verify renders/manifest.json source hashes")
    a = ap.parse_args()
    base = Path(__file__).resolve().parents[2] / "screenflow"
    files = []
    for p in map(Path, a.paths or [base]):
        files += [f for f in sorted(p.rglob("*.drawio")) if not any(x.startswith("_") for x in f.relative_to(p).parts)] if p.is_dir() else [p]
    problems = [m for f in files for m in check(f)]
    if a.renders:
        problems += check_renders(base)
    print("\n".join(problems) if problems else f"OK: {len(files)} files valid" + (", renders current" if a.renders else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())