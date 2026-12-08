"""Entity-relationship diagrams."""
from __future__ import annotations

import re

from . import (
    Diagram, EDGE_FONT, LINE_COLOR, LINE_HEIGHT, TEXT_COLOR, measure, wrap_label,
)

_ENTITY_RE = re.compile(r"^([\w.\-]+)\s*\{\s*$")
_REL_RE = re.compile(
    r"^([\w.\-]+)\s+([|o}\{]{0,2})--([|o}\{]{0,2})\s+([\w.\-]+)(?:\s*:\s*(.*))?$")

_CARD = {"": "", "|": "1", "||": "1", "o|": "0..1", "o{": "0..*",
         "|{": "1..*", "}|": "1..*", "{": "*", "}o": "0..*"}


def parse(lines: list[str]) -> dict:
    entities = {}
    relations = []
    cur = None
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        if re.match(r"^erDiagram\b", line, re.I):
            continue
        m = _ENTITY_RE.match(line)
        if m:
            cur = m.group(1)
            entities.setdefault(cur, [])
            continue
        if line == "}":
            cur = None
            continue
        m = _REL_RE.match(line)
        if m:
            relations.append({"src": m.group(1), "dst": m.group(4),
                              "lcard": _CARD.get(m.group(2), m.group(2)),
                              "rcard": _CARD.get(m.group(3), m.group(3)),
                              "label": (m.group(5) or "").strip()})
            continue
        if cur is not None and line:
            entities[cur].append(line)
    return {"entities": entities, "relations": relations}


def layout(model: dict, max_width: float, fonts) -> Diagram:
    entities = dict(model["entities"])
    relations = model["relations"]
    # auto-create entities referenced by relationships
    for rel in relations:
        for end in ("src", "dst"):
            if rel[end] not in entities:
                entities[rel[end]] = []
    if not entities:
        return Diagram(0, 0, [])

    boxes = {}
    for name, attrs in entities.items():
        lines = [name] + attrs
        w = max((measure(fonts, ln, EDGE_FONT) for ln in lines), default=0.0) + 16
        h = len(lines) * EDGE_FONT * LINE_HEIGHT + 12
        boxes[name] = {"w": w, "h": h, "lines": lines}

    gap = 46.0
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
    for rel in relations:
        s, d = rel["src"], rel["dst"]
        if s not in boxes or d not in boxes:
            continue
        r1 = (pos[s][0], pos[s][1], boxes[s]["w"], boxes[s]["h"])
        r2 = (pos[d][0], pos[d][1], boxes[d]["w"], boxes[d]["h"])
        bx, by = r1[0] + r1[2] / 2, r1[1] + r1[3] / 2
        dx, dy = r2[0] + r2[2] / 2, r2[1] + r2[3] / 2
        x1, y1 = _boundary(r1, dx, dy)
        x2, y2 = _boundary(r2, bx, by)
        ops.append(("line", x1, y1, x2, y2, LINE_COLOR, 1.2, None))
        if rel["label"]:
            _label(ops, fonts, (x1 + x2) / 2, (y1 + y2) / 2, rel["label"])
        if rel["lcard"]:
            ops.append(("text", x1 - 8, y1 - 12, rel["lcard"], EDGE_FONT, "sans",
                        "bold", "normal", LINE_COLOR, "left"))
        if rel["rcard"]:
            ops.append(("text", x2 + 2, y2 - 12, rel["rcard"], EDGE_FONT, "sans",
                        "bold", "normal", LINE_COLOR, "left"))

    for name, b in boxes.items():
        x, y = pos[name]
        ops.append(("rect", x, y, b["w"], b["h"], (240, 244, 248),
                    (90, 100, 120), 1.0))
        ty = y + 4
        for i, ln in enumerate(b["lines"]):
            weight = "bold" if i == 0 else "normal"
            ops.append(("text", x + 6, ty, ln, EDGE_FONT, "sans", weight,
                        "normal", TEXT_COLOR, "left"))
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
