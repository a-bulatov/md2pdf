"""Class diagrams."""
from __future__ import annotations

import re

from . import (
    Diagram, EDGE_FONT, LINE_COLOR, LINE_HEIGHT, NODE_FONT, TEXT_COLOR,
    measure, wrap_label,
)

_REL_RE = re.compile(
    r"^([\w.\-]+)\s*(?:<\|--|\*--|o--|-->|--|\.\.>|\.\.\|>)\s*([\w.\-]+)(?:\s*:\s*(.*))?$")
_CLASS_RE = re.compile(r"^class\s+([\w.\-]+)\s*$")


def parse(lines: list[str]) -> dict:
    classes = {}   # name -> list of member lines
    relations = []
    cur_class = None
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        if re.match(r"^classDiagram\b", line, re.I):
            continue
        m = re.match(r"^class\s+([\w.\-]+)\s*\{?\s*$", line)
        if m:
            cur_class = m.group(1)
            classes.setdefault(cur_class, [])
            continue
        if line == "}":
            cur_class = None
            continue
        m = _REL_RE.match(line)
        if m:
            relations.append({"src": m.group(1), "dst": m.group(2),
                              "label": m.group(3) or "",
                              "op": _op_of(line, m.group(1), m.group(2))})
            continue
        if cur_class is not None:
            classes[cur_class].append(line)
    return {"classes": classes, "relations": relations}


def _op_of(line: str, src: str, dst: str) -> str:
    for op in ("..|>", "<|--", "*--", "o--", "..>", "-->", "--"):
        if op in line:
            return op
    return "--"


def layout(model: dict, max_width: float, fonts) -> Diagram:
    classes = model["classes"]
    relations = model["relations"]
    if not classes:
        return Diagram(0, 0, [])

    # compute box sizes
    boxes = {}
    for name, members in classes.items():
        lines = [name]
        lines.extend(members)
        w = max((measure(fonts, ln, EDGE_FONT) for ln in lines), default=0.0) + 16
        h = len(lines) * EDGE_FONT * LINE_HEIGHT + 12
        boxes[name] = {"w": w, "h": h, "lines": lines}

    # grid placement
    gap = 40.0
    pos = {}
    cx_cur = 0.0
    cy_cur = 0.0
    row_h = 0.0
    for name, b in boxes.items():
        if cx_cur + b["w"] > max_width and cx_cur > 0:
            cy_cur += row_h + gap
            cx_cur = 0.0
            row_h = 0.0
        pos[name] = (cx_cur, cy_cur)
        cx_cur += b["w"] + gap
        row_h = max(row_h, b["h"])
    W = max((pos[n][0] + boxes[n]["w"] for n in boxes), default=0.0)
    H = max((pos[n][1] + boxes[n]["h"] for n in boxes), default=0.0)

    ops = []

    # relations (under boxes)
    for rel in relations:
        s, d = rel["src"], rel["dst"]
        if s not in boxes or d not in boxes:
            continue
        bx, by = pos[s][0] + boxes[s]["w"] / 2, pos[s][1] + boxes[s]["h"] / 2
        dx, dy = pos[d][0] + boxes[d]["w"] / 2, pos[d][1] + boxes[d]["h"] / 2
        r1 = (pos[s][0], pos[s][1], boxes[s]["w"], boxes[s]["h"])
        r2 = (pos[d][0], pos[d][1], boxes[d]["w"], boxes[d]["h"])
        x1, y1 = _boundary(r1, dx, dy)
        x2, y2 = _boundary(r2, bx, by)
        _emit_rel(ops, x1, y1, x2, y2, rel["op"])
        if rel["label"]:
            _label(ops, fonts, (x1 + x2) / 2, (y1 + y2) / 2, rel["label"])

    # boxes
    for name, b in boxes.items():
        x, y = pos[name]
        ops.append(("rect", x, y, b["w"], b["h"], (240, 244, 248),
                    (90, 100, 120), 1.0))
        ty = y + 4
        for i, ln in enumerate(b["lines"]):
            weight = "bold" if i == 0 else "normal"
            color = TEXT_COLOR
            ops.append(("text", x + 6, ty, ln, EDGE_FONT, "sans", weight,
                        "normal", color, "left"))
            ty += EDGE_FONT * LINE_HEIGHT
            if i == 0:
                ops.append(("line", x, ty + 1, x + b["w"], ty + 1,
                            (150, 155, 165), 0.7, None))
                ty += 3

    return Diagram(W, H, ops)


def _boundary(rect, cx, cy):
    import math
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


def _emit_rel(ops, x1, y1, x2, y2, op):
    lc = LINE_COLOR
    if op == "<|--":
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, None))
        _triangle(ops, x1, y1, x2, y2, open=True)
    elif op == "*--":
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, None))
        _diamond(ops, x1, y1, x2, y2, open=False)
    elif op == "o--":
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, None))
        _diamond(ops, x1, y1, x2, y2, open=True)
    elif op == "-->":
        ops.append(("arrow", x1, y1, x2, y2, lc, 1.2, None, False, False))
    elif op == "..>":
        ops.append(("arrow", x1, y1, x2, y2, lc, 1.2, [3, 3], False, False))
    elif op == "..|>":
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, [3, 3]))
        _triangle(ops, x2, y2, x1, y1, open=True)
    else:  # "--"
        ops.append(("line", x1, y1, x2, y2, lc, 1.2, None))


def _triangle(ops, tipx, tipy, fromx, fromy, open):
    import math
    dx, dy = tipx - fromx, tipy - fromy
    dist = math.hypot(dx, dy) or 1.0
    ux, uy = dx / dist, dy / dist
    basex, basey = tipx - ux * 9, tipy - uy * 9
    px, py = -uy * 5, ux * 5
    tri = [(tipx, tipy), (basex + px, basey + py), (basex - px, basey - py)]
    if open:
        ops.append(("poly", tri, (255, 255, 255), LINE_COLOR, 1.0, True))
    else:
        ops.append(("poly", tri, LINE_COLOR, LINE_COLOR, 1.0, True))


def _diamond(ops, tipx, tipy, fromx, fromy, open):
    import math
    dx, dy = tipx - fromx, tipy - fromy
    dist = math.hypot(dx, dy) or 1.0
    ux, uy = dx / dist, dy / dist
    cx, cy = tipx - ux * 8, tipy - uy * 8
    px, py = -uy * 5, ux * 5
    pts = [(cx + ux * 5, cy + uy * 5), (cx + px, cy + py),
           (cx - ux * 5, cy - uy * 5), (cx - px, cy - py)]
    if open:
        ops.append(("poly", pts, (255, 255, 255), LINE_COLOR, 1.0, True))
    else:
        ops.append(("poly", pts, LINE_COLOR, LINE_COLOR, 1.0, True))


def _label(ops, fonts, cx, cy, text):
    lines = wrap_label(fonts, text, EDGE_FONT, 140.0)
    w = max((measure(fonts, ln, EDGE_FONT) for ln in lines), default=0.0) + 6
    h = len(lines) * EDGE_FONT * LINE_HEIGHT + 4
    ops.append(("round", cx - w / 2, cy - h / 2, w, h, 3, (255, 255, 255), None, 0.6))
    ty = cy - h / 2 + 2
    for ln in lines:
        lw = measure(fonts, ln, EDGE_FONT)
        ops.append(("text", cx - lw / 2, ty, ln, EDGE_FONT, "sans", "normal",
                    "normal", TEXT_COLOR, "left"))
        ty += EDGE_FONT * LINE_HEIGHT
