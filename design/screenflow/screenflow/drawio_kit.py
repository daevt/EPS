"""Minimal draw.io writer for the screen-flow views: styled nodes, explicit orthogonal routes, zones, legend and static layout checks."""
import math
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

FONT = "Helvetica"
NW, NH, GW, GH = 230, 80, 250, 110
PX, PY, X0, Y0 = 340, 150, 260, 170
CHAR_W, LINE_H = 7.3, 17

KINDS = {
    "screen": ("rounded=1;arcSize=12;", "#dae8fc", "#6c8ebf", "Screen"),
    "modal": ("rounded=1;arcSize=12;dashed=1;", "#dae8fc", "#6c8ebf", "Modal or overlay"),
    "terminal": ("rounded=1;arcSize=12;strokeWidth=3;", "#dae8fc", "#6c8ebf", "Terminal-state screen"),
    "gate": ("rhombus;", "#fff2cc", "#d6b656", "Decision or state gate"),
    "external": ("rounded=1;arcSize=12;", "#f5f5f5", "#666666", "External mock or link to another view"),
    "notice": ("rounded=1;arcSize=12;dashed=1;", "#f5f5f5", "#666666", "Notice or rejection (user stays on the screen)"),
    "start": ("ellipse;", "#222222", "#222222", None),
}
PIN = {"L": (0, .5), "R": (1, .5), "T": (.5, 0), "B": (.5, 1)}
TEXT = "#243447"


def label_html(text, bold_first):
    parts = [escape(p, {'"': "&quot;"}) for p in text.split("\n")]
    if bold_first and parts:
        parts[0] = "&lt;b&gt;" + parts[0] + "&lt;/b&gt;"
    return "&lt;br&gt;".join(parts)


class Node:
    def __init__(self, id, label, kind, col, row):
        self.id, self.label, self.kind, self.col, self.row = id, label, kind, col, row
        self.w, self.h = {"gate": (GW, GH), "start": (26, 26)}.get(kind, (NW, NH))
        self.cx, self.cy = X0 + col * PX, Y0 + row * PY

    def rect(self, pad=0):
        return (self.cx - self.w / 2 - pad, self.cy - self.h / 2 - pad, self.cx + self.w / 2 + pad, self.cy + self.h / 2 + pad)

    def anchor(self, side):
        dx, dy = {"L": (-.5, 0), "R": (.5, 0), "T": (0, -.5), "B": (0, .5)}[side]
        return (self.cx + dx * self.w, self.cy + dy * self.h)


class Edge:
    def __init__(self, a, sa, b, sb, label, via, dashed):
        self.a, self.sa, self.b, self.sb, self.label, self.via, self.dashed = a, sa, b, sb, label, via, dashed
        self.pts = []


def _aligned(p, q):
    return abs(p[0] - q[0]) < 0.5 or abs(p[1] - q[1]) < 0.5


def _simplify(pts):
    out = []
    for p in pts:
        if out and abs(out[-1][0] - p[0]) < .5 and abs(out[-1][1] - p[1]) < .5:
            continue
        out.append(p)
    i = 1
    while i < len(out) - 1:
        a, b, c = out[i - 1], out[i], out[i + 1]
        if (abs(a[0] - b[0]) < .5 and abs(b[0] - c[0]) < .5) or (abs(a[1] - b[1]) < .5 and abs(b[1] - c[1]) < .5):
            out.pop(i)
        else:
            i += 1
    return out


class Page:
    def __init__(self, name, title, subtitle=""):
        self.name, self.title, self.subtitle = name, title, subtitle
        self.nodes, self.edges, self.zones = {}, [], []

    def node(self, id, label, kind, col, row):
        self.nodes[id] = Node(id, label, kind, col, row)

    def edge(self, a, sa, b, sb, label="", via=(), dashed=False):
        e = Edge(a, sa, b, sb, label, via, dashed)
        self.edges.append(e)
        self._route(e)

    def zone(self, label, c0, r0, c1, r1):
        self.zones.append((label, X0 + c0 * PX, Y0 + r0 * PY, X0 + c1 * PX, Y0 + r1 * PY))

    def _route(self, e):
        a, b = self.nodes[e.a], self.nodes[e.b]
        p0, pe = a.anchor(e.sa), b.anchor(e.sb)
        dir_ = "h" if e.sa in "LR" else "v"
        ent = "h" if e.sb in "LR" else "v"
        targets = [(X0 + c * PX, Y0 + r * PY) for c, r in e.via]
        if not targets and not _aligned(p0, pe):
            if dir_ == ent == "h":
                targets = [((p0[0] + pe[0]) / 2, (p0[1] + pe[1]) / 2)]
            elif dir_ == ent == "v":
                targets = [((p0[0] + pe[0]) / 2, (p0[1] + pe[1]) / 2)]
        targets.append(pe)
        pts, cur = [p0], p0
        for i, t in enumerate(targets):
            final = i == len(targets) - 1
            if not _aligned(cur, t):
                if final:
                    el = (t[0], cur[1]) if ent == "v" else (cur[0], t[1])
                else:
                    el = (t[0], cur[1]) if dir_ == "h" else (cur[0], t[1])
                pts.append(el)
            pts.append(t)
            cur = t
            dir_ = "h" if abs(pts[-1][1] - pts[-2][1]) < .5 else "v"
        e.pts = _simplify(pts)

    def bounds(self):
        rs = [n.rect() for n in self.nodes.values()] + [(z[1], z[2], z[3], z[4]) for z in self.zones]
        return min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs)

    def check(self):
        warns = []
        for n in self.nodes.values():
            if n.kind == "start":
                continue
            area_w, area_h = (n.w * .6, n.h * .5) if n.kind == "gate" else (n.w - 34, n.h - 8)
            cpl = max(1, int(area_w / CHAR_W))
            lines = sum(max(1, math.ceil(len(t) * 1.08 / cpl)) for t in n.label.split("\n"))
            if lines * LINE_H > area_h:
                warns.append(f"{self.name}: text may overflow node {n.id} ({lines} lines)")
        for e in self.edges:
            for p, q in zip(e.pts, e.pts[1:]):
                x1, x2, y1, y2 = min(p[0], q[0]), max(p[0], q[0]), min(p[1], q[1]), max(p[1], q[1])
                for n in self.nodes.values():
                    if n.id in (e.a, e.b):
                        continue
                    r = n.rect(4)
                    if x2 > r[0] and x1 < r[2] and y2 > r[1] and y1 < r[3]:
                        warns.append(f"{self.name}: edge {e.a}->{e.b} crosses node {n.id}")
            if e.label:
                mid = self._midpoint(e.pts)
                lw, lh = len(e.label) * 7.0 + 10, 22
                for n in self.nodes.values():
                    r = n.rect()
                    if mid[0] + lw / 2 > r[0] and mid[0] - lw / 2 < r[2] and mid[1] + lh / 2 > r[1] and mid[1] - lh / 2 < r[3]:
                        warns.append(f"{self.name}: label '{e.label}' of {e.a}->{e.b} overlaps node {n.id}")
        return warns

    @staticmethod
    def _midpoint(pts):
        segs = [math.dist(p, q) for p, q in zip(pts, pts[1:])]
        half, acc = sum(segs) / 2, 0
        for (p, q), s in zip(zip(pts, pts[1:]), segs):
            if acc + s >= half:
                t = (half - acc) / s if s else 0
                return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
            acc += s
        return pts[-1]

    def to_xml(self):
        out, nid = [], 2
        add = out.append
        x0, y0, x1, y1 = self.bounds()
        add(f'<mxCell id="title" value="{escape(self.title)}" style="text;html=1;align=left;verticalAlign=top;fontFamily={FONT};fontSize=16;fontStyle=1;fontColor={TEXT};" vertex="1" parent="1"><mxGeometry x="{x0 - 20}" y="20" width="900" height="26" as="geometry"/></mxCell>')
        if self.subtitle:
            add(f'<mxCell id="subtitle" value="{escape(self.subtitle)}" style="text;html=1;align=left;verticalAlign=top;fontFamily={FONT};fontSize=12;fontColor={TEXT};" vertex="1" parent="1"><mxGeometry x="{x0 - 20}" y="48" width="1200" height="22" as="geometry"/></mxCell>')
        for i, (lab, zx0, zy0, zx1, zy1) in enumerate(self.zones):
            add(f'<mxCell id="zone{i}" value="{escape(lab)}" style="rounded=1;arcSize=3;html=1;fillColor=none;strokeColor=#b3b3b3;dashed=1;dashPattern=8 4;verticalAlign=top;align=left;spacingLeft=10;spacingTop=4;fontFamily={FONT};fontSize=12;fontStyle=1;fontColor=#666666;" vertex="1" parent="1"><mxGeometry x="{zx0}" y="{zy0}" width="{zx1 - zx0}" height="{zy1 - zy0}" as="geometry"/></mxCell>')
        for n in self.nodes.values():
            shape, fill, stroke, _ = KINDS[n.kind]
            fc = "#ffffff" if n.kind == "start" else TEXT
            val = "" if n.kind == "start" else label_html(n.label, n.kind in ("screen", "modal", "terminal", "external"))
            add(f'<mxCell id="{n.id}" value="{val}" style="{shape}whiteSpace=wrap;html=1;fontFamily={FONT};fontSize=14;fontColor={fc};fillColor={fill};strokeColor={stroke};" vertex="1" parent="1"><mxGeometry x="{n.cx - n.w / 2}" y="{n.cy - n.h / 2}" width="{n.w}" height="{n.h}" as="geometry"/></mxCell>')
        for i, e in enumerate(self.edges):
            ex, ey = PIN[e.sa]
            tx, ty = PIN[e.sb]
            arrow = "endArrow=open;endFill=0;dashed=1;" if e.dashed else "endArrow=block;endFill=1;"
            st = (f"edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;{arrow}strokeColor=#666666;fontFamily={FONT};fontSize=14;fontColor={TEXT};"
                  f"labelBackgroundColor=#ffffff;exitX={ex};exitY={ey};exitDx=0;exitDy=0;entryX={tx};entryY={ty};entryDx=0;entryDy=0;")
            wp = "".join(f'<mxPoint x="{p[0]}" y="{p[1]}"/>' for p in e.pts[1:-1])
            arr = f'<Array as="points">{wp}</Array>' if wp else ""
            add(f'<mxCell id="e{i}" value="{escape(e.label)}" style="{st}" edge="1" parent="1" source="{e.a}" target="{e.b}"><mxGeometry relative="1" as="geometry">{arr}</mxGeometry></mxCell>')
        add(self._legend(x0, y1 + 50))
        body = "".join(out)
        return (f'<diagram id="{self.name}" name="{escape(self.name)}"><mxGraphModel grid="1" gridSize="10" background="#ffffff" page="1" pageWidth="1654" pageHeight="1169">'
                f'<root><mxCell id="0"/><mxCell id="1" parent="0"/>{body}</root></mxGraphModel></diagram>')

    def _legend(self, x, y):
        used = []
        for n in self.nodes.values():
            if n.kind != "start" and n.kind not in used:
                used.append(n.kind)
        cells = [f'<mxCell id="legend_t" value="Legend" style="text;html=1;align=left;fontFamily={FONT};fontSize=12;fontStyle=1;fontColor={TEXT};" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="80" height="20" as="geometry"/></mxCell>']
        for i, k in enumerate(used):
            shape, fill, stroke, text = KINDS[k]
            lx, ly = x + (i % 3) * 400, y + 26 + (i // 3) * 28
            sh = shape.replace("arcSize=12;", "arcSize=30;")
            cells.append(f'<mxCell id="lg{i}" value="" style="{sh}html=1;fillColor={fill};strokeColor={stroke};" vertex="1" parent="1"><mxGeometry x="{lx}" y="{ly + 2}" width="30" height="18" as="geometry"/></mxCell>')
            cells.append(f'<mxCell id="lgt{i}" value="{escape(text)}" style="text;html=1;align=left;verticalAlign=middle;fontFamily={FONT};fontSize=11;fontColor={TEXT};" vertex="1" parent="1"><mxGeometry x="{lx + 38}" y="{ly}" width="350" height="22" as="geometry"/></mxCell>')
        ly = y + 26 + ((len(used) + 2) // 3) * 28
        cells.append(f'<mxCell id="lg_arrows" value="Solid arrow = user action or navigation. Dashed arrow = system hand-off, notification or link to another view." style="text;html=1;align=left;verticalAlign=middle;fontFamily={FONT};fontSize=11;fontColor={TEXT};" vertex="1" parent="1"><mxGeometry x="{x}" y="{ly}" width="1000" height="22" as="geometry"/></mxCell>')
        return "".join(cells)


def write_drawio(path, pages):
    xml = '<mxfile host="app.diagrams.net">' + "".join(p.to_xml() for p in pages) + "</mxfile>"
    with open(path, "w", encoding="utf-8") as f:
        f.write(xml)


def validate_file(path):
    """Structural check: well-formed XML, unique ids per page, edge endpoints exist, edges carry relative geometry."""
    problems = []
    root = ET.parse(path).getroot()
    for d in root.iter("diagram"):
        ids = [c.get("id") for c in d.iter("mxCell")]
        problems += [f"{path} [{d.get('name')}]: duplicate id {i}" for i in set(ids) if ids.count(i) > 1]
        idset = set(ids)
        for c in d.iter("mxCell"):
            if c.get("edge") == "1":
                for k in ("source", "target"):
                    if c.get(k) not in idset:
                        problems.append(f"{path} [{d.get('name')}]: edge {c.get('id')} bad {k}")
                g = c.find("mxGeometry")
                if g is None or g.get("relative") != "1":
                    problems.append(f"{path} [{d.get('name')}]: edge {c.get('id')} lacks relative geometry")
            elif c.get("parent") not in idset and c.get("id") not in ("0",):
                problems.append(f"{path} [{d.get('name')}]: cell {c.get('id')} bad parent")
    return problems
