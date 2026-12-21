"""Build entry point: writes the flow diagrams and compact_inventory.md, then runs structural and consistency checks."""
import re
import sys
from pathlib import Path

from drawio_kit import validate_file, write_drawio
from flows import all_pages
from inventory import NAMES, SCREENS, render, sc, uncovered

ROOT = Path(__file__).parent


def name_problems(text, where):
    """Any label or page title that starts with a screen code must carry the inventory name for it."""
    m = re.match(r"(SC-\d\d)([a-e]?) ", text)
    if not m:
        return []
    if m.group(1) not in NAMES:
        return [f"{where}: unknown screen {m.group(1)}"]
    return [] if text.startswith(sc(m.group(1), m.group(2))) else [f"{where}: '{text.splitlines()[0]}' does not use the inventory name '{sc(m.group(1), m.group(2))}'"]


def main():
    problems = []
    (ROOT / "diagrams").mkdir(exist_ok=True)
    ids = {s[0] for s in SCREENS}
    used = set()
    for p in all_pages():
        problems += p.check()
        # Keep the detailed overview and its renders alongside the compact flows.
        stem = "SF_00_Compact_Overview" if p.name == "SF_00_Overview" else p.name
        out = ROOT / "diagrams" / f"{stem}.drawio"
        write_drawio(out, [p])
        problems += validate_file(out)
        for n in p.nodes.values():
            used |= set(re.findall(r"SC-\d\d", n.label))
            problems += name_problems(n.label, f"{p.name}/{n.id}")
    problems += [f"screen {i} is used in a view but missing from the inventory" for i in sorted(used - ids)]
    problems += [f"screen {i} is in the inventory but has no flow node" for i in sorted(ids - used)]
    problems += [f"use case {u} has no screen and no stated reason" for u in uncovered()]
    (ROOT / "compact_inventory.md").write_text(render(), encoding="utf-8")
    print("\n".join(problems) if problems else "OK: no structural or consistency problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())