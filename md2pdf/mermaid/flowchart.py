"""Flowchart / graph diagrams."""
from __future__ import annotations

import math
import re

from . import (
    Diagram, EDGE_FONT, LABEL_BG, LINE_COLOR, LINE_HEIGHT, NODE_FILL,
    NODE_FONT, NODE_STROKE, TEXT_COLOR, measure, wrap_label,
)

GAP_X = 42.0
GAP_Y = 64.0
PAD_X = 8.0
PAD_Y = 6.0

_OP_RE = re.compile(r"-.->|-\.-|o--o|x--x|-->|---|==>|===|--o|--x|o--|x--|--")
_NODE_RE = re.compile(r"[\w.\-]+")
_LABEL_RE = re.compile(r"\|([^|]*)\|")

_KIND = {
    "-->": "arrow", "---": "line", "==>": "thick", "===": "thickline",
    "-.->": "dotted", "-.-": "dottedline", "--o": "circle_target",
    "--x": "cross_target", "o--": "circle_source", "x--": "cross_source",
    "o--o": "circle_both", "x--x": "cross_both",
}


def parse(lines: list[str]) -> dict:
    model = {
        "direction": "TB",
        "nodes": {},
        "edges": [],
        "subgraphs": [],
        "class_of": {},
        "class_defs": {},
    }
    cur_sub = None
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        m = re.match(r"^(?:flowchart|graph)\s+(TB|TD|BT|LR|RL)\b", line, re.I)
        if m:
            model["direction"] = m.group(1).upper()
            continue
        if re.match(r"^(?:flowchart|graph)\s*$", line, re.I):
            continue
        if line.lower().startswith("subgraph"):
            m = re.match(r"subgraph\s+([\w.\-]+)\s*\[?(.*?)\]?\s*$", line, re.I)
            if m:
                cur_sub = {"id": m.group(1), "title": m.group(2).strip(),
                           "nodes": set()}
                model["subgraphs"].append(cur_sub)
            continue
        if line.lower() in ("end", "end;"):
            cur_sub = None
            continue
        if line.startswith("classDef"):
            m = re.match(r"classDef\s+([\w.\-]+)\s+(.*)$", line)
            if m:
                model["class_defs"][m.group(1)] = _parse_style(m.group(2))
            continue
        if line.startswith("class "):
            m = re.match(r"class\s+([\w.,\-\s]+?)\s+([\w.\-]+)\s*$", line)
            if m:
                cname = m.group(2)
                for nid in m.group(1).split(","):
                    nid = nid.strip()
                    if nid:
                        model["class_of"][nid] = cname
            continue
        edges = _parse_edges(line)
        if edges:
            for src, kind, label, dst in edges:
                model["edges"].append({"src": src, "dst": dst, "kind": kind,
                                       "label": label})
                if cur_sub is not None:
                    cur_sub["nodes"].add(src)
                    cur_sub["nodes"].add(dst)
            continue
        n = _parse_node(line)
        if n:
            nid, text, shape = n
            model["nodes"][nid] = {"id": nid, "text": text, "shape": shape}
            if cur_sub is not None:
                cur_sub["nodes"].add(nid)
    return model


def _parse_style(s: str) -> dict:
    st = {}
    for part in s.split(","):
        if ":" in part:
            k, v = part.split(":", 1)
            c = _parse_color_value(v.strip())
            if c is not None:
                st[k.strip()] = c
    return st


def _parse_color_value(v: str):
    from ..css import parse_color
    return parse_color(v)


def _parse_edges(line: str) -> list:
    s = line
    s = re.sub(r"--\s+([^|\s][^>-]*?)\s+-->", lambda m: "-->|%s|" % m.group(1).strip(), s)
    s = re.sub(r"--\s+([^|\s][^>-]*?)\s+---", lambda m: "---|%s|" % m.group(1).strip(), s)
    edges = []
    i, n = 0, len(s)
    def skipws():
        nonlocal i
        while i < n and s[i].isspace():
            i += 1
    skipws()
    m = _NODE_RE.match(s, i)
    if not m:
        return []
    src = m.group(0)
    i = m.end()
    while i < n:
        skipws()
        opm = _OP_RE.match(s, i)
        if not opm:
            break
        op = opm.group(0)
        i = opm.end()
        label = ""
        if i < n and s[i] == "|":
            lm = _LABEL_RE.match(s, i)
            if lm:
                label = lm.group(1)
                i = lm.end()
        skipws()
        dm = _NODE_RE.match(s, i)
        if not dm:
            break
        dst = dm.group(0)
        i = dm.end()
        edges.append((src, _KIND.get(op, "arrow"), label, dst))
        src = dst
    return edges


def _parse_node(line: str):
    m = re.match(r"^([\w.\-]+)\s*(.*)$", line)
    if not m:
        return None
    nid, rest = m.group(1), m.group(2).strip()
    if not rest:
        return (nid, nid, "round")
    if rest.startswith("[["):
        j = rest.find("]]")
        if j != -1:
            return (nid, rest[2:j], "subroutine")
    if rest.startswith("[("):
        j = rest.find(")]")
        if j != -1:
            return (nid, rest[2:j], "cylinder")
    if rest.startswith("(("):
        j = rest.find("))")
        if j != -1:
            return (nid, rest[2:j], "circle")
    if rest.startswith("(["):
        j = rest.find("])")
        if j != -1:
            return (nid, rest[2:j], "stadium")
    if rest.startswith("{{"):
        j = rest.find("}}")
        if j != -1:
            return (nid, rest[2:j], "hexagon")
    if rest.startswith("{"):
        j = rest.find("}")
        if j != -1:
            return (nid, rest[1:j], "diamond")
    if rest.startswith("("):
        j = rest.find(")")
        if j != -1:
            return (nid, rest[1:j], "round")
    if rest.startswith("["):
        j = rest.find("]")
        if j != -1:
            return (nid, rest[1:j], "rect")
    return (nid, rest, "rect")


def layout(model: dict, max_width: float, fonts) -> Diagram:
    direction = model["direction"]
    nodes = dict(model["nodes"])
    edges = list(model["edges"])
    class_defs = model["class_defs"]
    class_of = model["class_of"]

    # auto-create nodes referenced by edges
    for e in edges:
        for end in ("src", "dst"):
            if e[end] not in nodes:
                nodes[e[end]] = {"id": e[end], "text": e[end], "shape": "round"}

    # node styles + sizes
    for nid, n in nodes.items():
        style = class_defs.get(class_of.get(nid), {})
        n["fill"] = style.get("fill", NODE_FILL)
        n["stroke"] = style.get("stroke", NODE_STROKE)
        n["color"] = style.get("color", TEXT_COLOR)
        n["w"], n["h"] = _node_size(fonts, n["text"], n["shape"])

    ranks = _assign_ranks(nodes, edges)
    layers = _order_ranks(nodes, edges, ranks)

    # Nodes are always horizontal boxes (width along x, height along y).
    # Only their *placement* depends on direction: the primary axis is the
    # rank axis, the secondary axis stacks nodes within a rank.
    vertical = direction in ("TB", "TD", "BT")

    def prim_ext(n):
        return n["h"] if vertical else n["w"]

    def sec_ext(n):
        return n["w"] if vertical else n["h"]

    gap_y = GAP_Y
    p_center = {}
    p_cur = 0.0
    for r in sorted(layers):
        ids = layers[r]
        lh = max((prim_ext(nodes[nid]) for nid in ids), default=0.0)
        p_center[r] = p_cur + lh / 2
        p_cur += lh + gap_y
    P = p_cur - gap_y

    layer_totals = {}
    for r in sorted(layers):
        ids = layers[r]
        layer_totals[r] = sum(sec_ext(nodes[nid]) for nid in ids) + GAP_X * (len(ids) - 1)
    S = max(layer_totals.values()) if layer_totals else 0.0

    s_center = {}
    for r in sorted(layers):
        ids = layers[r]
        total = layer_totals[r]
        start = (S - total) / 2
        cur = start
        for nid in ids:
            s_center[nid] = cur + sec_ext(nodes[nid]) / 2
            cur += sec_ext(nodes[nid]) + GAP_X

    def center(p, s):
        if vertical:
            if direction == "BT":
                p = P - p
            return s, p
        if direction == "RL":
            p = P - p
        return p, s

    W, H = (S, P) if vertical else (P, S)

    rects = {}
    for nid, n in nodes.items():
        cx, cy = center(p_center[ranks[nid]], s_center[nid])
        rects[nid] = (cx - n["w"] / 2, cy - n["h"] / 2, n["w"], n["h"])

    ops = []

    # subgraphs (behind everything)
    for sg in model["subgraphs"]:
        if not sg["nodes"]:
            continue
        pts = [rects[nid] for nid in sg["nodes"] if nid in rects]
        if not pts:
            continue
        minx = min(r[0] for r in pts) - 8
        miny = min(r[1] for r in pts) - 8
        maxx = max(r[0] + r[2] for r in pts) + 8
        maxy = max(r[1] + r[3] for r in pts) + 8
        ops.append(("round", minx, miny, maxx - minx, maxy - miny, 6,
                    (250, 250, 252), (120, 120, 120), 0.8))
        if sg["title"]:
            ops.append(("text", minx + 4, miny + 3, sg["title"], EDGE_FONT,
                        "sans", "bold", "normal", (60, 60, 60), "left"))

    # edges (under nodes)
    for e in edges:
        if e["src"] not in rects or e["dst"] not in rects:
            continue
        r1, r2 = rects[e["src"]], rects[e["dst"]]
        x1, y1 = _boundary(r1, r2[0] + r2[2] / 2, r2[1] + r2[3] / 2)
        x2, y2 = _boundary(r2, r1[0] + r1[2] / 2, r1[1] + r1[3] / 2)
        _emit_edge(ops, x1, y1, x2, y2, e["kind"])
        if e["label"]:
            _emit_label(ops, fonts, (x1 + x2) / 2, (y1 + y2) / 2, e["label"])

    # nodes
    for nid, n in nodes.items():
        x, y, w, h = rects[nid]
        _emit_node(ops, fonts, n, x, y, w, h)

    return Diagram(W, H, ops)


def _node_size(fonts, text, shape):
    lines = wrap_label(fonts, text, NODE_FONT, 150.0)
    w = max((measure(fonts, ln, NODE_FONT) for ln in lines), default=0.0) + 2 * PAD_X
    h = len(lines) * NODE_FONT * LINE_HEIGHT + 2 * PAD_Y
    if shape == "circle":
        d = max(w, h)
        return d, d
    return w, h


def _assign_ranks(nodes, edges):
    rank = {nid: 0 for nid in nodes}
    for _ in range(len(nodes) + 1):
        changed = False
        for e in edges:
            s, d = e["src"], e["dst"]
            if s in rank and d in rank:
                nr = rank[s] + 1
                if nr > rank[d]:
                    rank[d] = nr
                    changed = True
        if not changed:
            break
    return rank


def _order_ranks(nodes, edges, ranks):
    maxr = max(ranks.values()) if ranks else 0
    layers = {r: [] for r in range(maxr + 1)}
    for nid, r in ranks.items():
        layers.setdefault(r, []).append(nid)
    pos = {nid: i for r, ids in layers.items() for i, nid in enumerate(ids)}
    for _ in range(3):
        for r in range(1, maxr + 1):
            ids = layers.get(r, [])
            parents = {}
            for e in edges:
                if e["dst"] in ids and e["src"] in pos:
                    parents.setdefault(e["dst"], []).append(pos[e["src"]])
            ids.sort(key=lambda nid: (sum(parents.get(nid, [])) / len(parents[nid]))
                     if nid in parents else pos.get(nid, 0))
            for i, nid in enumerate(ids):
                pos[nid] = i
    return layers


def _boundary(rect, cx, cy):
    x, y, w, h = rect
    rx, ry = x + w / 2, y + h / 2
    dx, dy = cx - rx, cy - ry
    if dx == 0 and dy == 0:
        return rx, ry
    if dx == 0:
        return rx, ry + math.copysign(h / 2, dy)
    if dy == 0:
        return rx + math.copysign(w / 2, dx), ry
    t = min(w / 2 / abs(dx), h / 2 / abs(dy))
    return rx + dx * t, ry + dy * t


def _emit_edge(ops, x1, y1, x2, y2, kind):
    lc = LINE_COLOR
    if kind == "line":
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, None))
    elif kind == "arrow":
        ops.append(("arrow", x1, y1, x2, y2, lc, 1.2, None, False, False))
    elif kind == "thick":
        ops.append(("arrow", x1, y1, x2, y2, lc, 2.2, None, False, False))
    elif kind == "thickline":
        ops.append(("line", x1, y1, x2, y2, lc, 2.2, None))
    elif kind == "dotted":
        ops.append(("arrow", x1, y1, x2, y2, lc, 1.2, [3, 3], False, False))
    elif kind == "dottedline":
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, [3, 3]))
    elif kind == "circle_target":
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, None))
        ops.append(("circle_marker", x2, y2, lc, 1.2))
    elif kind == "cross_target":
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, None))
        ops.append(("x_marker", x2, y2, lc, 1.2))
    elif kind == "circle_source":
        ops.append(("circle_marker", x1, y1, lc, 1.2))
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, None))
    elif kind == "cross_source":
        ops.append(("x_marker", x1, y1, lc, 1.2))
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, None))
    elif kind == "circle_both":
        ops.append(("circle_marker", x1, y1, lc, 1.2))
        ops.append(("circle_marker", x2, y2, lc, 1.2))
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, None))
    elif kind == "cross_both":
        ops.append(("x_marker", x1, y1, lc, 1.2))
        ops.append(("x_marker", x2, y2, lc, 1.2))
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, None))


def _emit_label(ops, fonts, cx, cy, text):
    lines = wrap_label(fonts, text, EDGE_FONT, 140.0)
    w = max((measure(fonts, ln, EDGE_FONT) for ln in lines), default=0.0) + 6
    h = len(lines) * EDGE_FONT * LINE_HEIGHT + 4
    ops.append(("round", cx - w / 2, cy - h / 2, w, h, 3, LABEL_BG, None, 0.6))
    ty = cy - h / 2 + 2
    for ln in lines:
        lw = measure(fonts, ln, EDGE_FONT)
        ops.append(("text", cx - lw / 2, ty, ln, EDGE_FONT, "sans", "normal",
                    "normal", TEXT_COLOR, "left"))
        ty += EDGE_FONT * LINE_HEIGHT


def _emit_node(ops, fonts, n, x, y, w, h):
    fill, stroke, color = n["fill"], n["stroke"], n["color"]
    shape = n["shape"]
    if shape == "rect":
        ops.append(("rect", x, y, w, h, fill, stroke, 1.0))
    elif shape == "round":
        ops.append(("round", x, y, w, h, min(w, h) / 2, fill, stroke, 1.0))
    elif shape == "stadium":
        ops.append(("round", x, y, w, h, h / 2, fill, stroke, 1.0))
    elif shape == "circle":
        ops.append(("ellipse", x, y, w, h, fill, stroke, 1.0))
    elif shape == "diamond":
        ops.append(("diamond", x, y, w, h, fill, stroke, 1.0))
    elif shape == "hexagon":
        pts = [(x + w * 0.25, y), (x + w * 0.75, y), (x + w, y + h / 2),
               (x + w * 0.75, y + h), (x + w * 0.25, y + h), (x, y + h / 2)]
        ops.append(("poly", pts, fill, stroke, 1.0, True))
    elif shape == "subroutine":
        ops.append(("round", x, y, w, h, 6, fill, stroke, 1.0))
        ops.append(("round", x + 3, y + 3, w - 6, h - 6, 4, None, stroke, 1.0))
    else:  # cylinder, asym, etc.
        ops.append(("round", x, y, w, h, 6, fill, stroke, 1.0))

    lines = wrap_label(fonts, n["text"], NODE_FONT, max(10.0, w - 2 * PAD_X))
    text_h = len(lines) * NODE_FONT * LINE_HEIGHT
    ty = y + (h - text_h) / 2
    for ln in lines:
        lw = measure(fonts, ln, NODE_FONT)
        ops.append(("text", x + (w - lw) / 2, ty, ln, NODE_FONT, "sans", "normal",
                    "normal", color, "left"))
        ty += NODE_FONT * LINE_HEIGHT
