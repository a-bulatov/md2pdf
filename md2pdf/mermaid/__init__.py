"""Pure-Python Mermaid rendering.

Parses a subset of Mermaid diagrams and renders them as vector graphics in the
PDF.  Supported diagram types:

* ``flowchart`` / ``graph`` (TB, TD, BT, LR, RL) — nodes, edges, subgraphs
* ``sequenceDiagram`` — participants, messages, notes, activations
* ``classDiagram`` — classes and relationships
* ``stateDiagram-v2`` — states and transitions
* ``pie`` — pie charts with a legend
* ``gantt`` — timelines with sections and tasks
* ``erDiagram`` — entities and relationships

No JavaScript, no subprocess, no network: diagrams are parsed and laid out in
pure Python and drawn directly into the PDF.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..css import parse_color

# ---- palette ---------------------------------------------------------------
NODE_FILL = (236, 244, 255)
NODE_STROKE = (52, 110, 170)
TEXT_COLOR = (30, 30, 30)
LINE_COLOR = (90, 90, 90)
LABEL_BG = (255, 255, 255)
EDGE_FONT = 9.0
NODE_FONT = 10.0
LINE_HEIGHT = 1.25

PIE_COLORS = [
    (79, 129, 189), (192, 80, 77), (155, 187, 89), (128, 100, 162),
    (247, 150, 70), (75, 172, 198), (255, 192, 0), (147, 205, 221),
]


@dataclass
class Diagram:
    width: float
    height: float
    ops: list = field(default_factory=list)

    def draw(self, renderer, x: float, y: float, scale: float = 1.0) -> None:
        draw_ops(renderer, self.ops, x, y, scale)


def build(source: str, max_width: float, fonts) -> Diagram:
    lines = source.split("\n")
    kind = _detect(lines)
    if kind == "flowchart":
        from . import flowchart
        return flowchart.layout(flowchart.parse(lines), max_width, fonts)
    if kind == "sequence":
        from . import sequence
        return sequence.layout(sequence.parse(lines), max_width, fonts)
    if kind == "class":
        from . import classdiagram
        return classdiagram.layout(classdiagram.parse(lines), max_width, fonts)
    if kind == "state":
        from . import statediagram
        return statediagram.layout(statediagram.parse(lines), max_width, fonts)
    if kind == "pie":
        from . import pie
        return pie.layout(pie.parse(lines), max_width, fonts)
    if kind == "gantt":
        from . import gantt
        return gantt.layout(gantt.parse(lines), max_width, fonts)
    if kind == "er":
        from . import erdiagram
        return erdiagram.layout(erdiagram.parse(lines), max_width, fonts)
    raise ValueError("Unsupported mermaid diagram type")


def _detect(lines: list[str]) -> str:
    for line in lines:
        s = line.strip()
        if not s or s.startswith("%%"):
            continue
        low = s.lower()
        if low.startswith("flowchart") or low.startswith("graph"):
            return "flowchart"
        if low.startswith("sequencediagram"):
            return "sequence"
        if low.startswith("classdiagram"):
            return "class"
        if low.startswith("statediagram"):
            return "state"
        if low.startswith("pie"):
            return "pie"
        if low.startswith("gantt"):
            return "gantt"
        if low.startswith("erdiagram"):
            return "er"
    raise ValueError("Unknown diagram type")


# ---- text helpers ----------------------------------------------------------
def split_label(text: str) -> list[str]:
    text = text.replace("<br/>", "\n").replace("<br>", "\n")
    return [ln for ln in text.split("\n")]


def measure(fonts, text: str, size: float, family="sans",
            weight="normal", style="normal") -> float:
    return fonts.resolve(family, weight, style).width(text, size)


def wrap_label(fonts, text: str, size: float, max_width: float) -> list[str]:
    """Word-wrap a label to ``max_width``, breaking long words."""
    out: list[str] = []
    for raw in split_label(text):
        if raw == "":
            out.append("")
            continue
        font = fonts.resolve("sans", "normal", "normal")
        line = ""
        for word in raw.split(" "):
            candidate = (line + " " + word) if line else word
            if line and font.width(candidate, size) > max_width:
                out.append(line)
                line = word
            else:
                line = candidate
        # break words longer than the width
        if font.width(line, size) > max_width:
            cur = ""
            for ch in line:
                if cur and font.width(cur + ch, size) > max_width:
                    out.append(cur)
                    cur = ch
                else:
                    cur += ch
            line = cur
        out.append(line)
    return out


def label_size(fonts, text: str, size: float, max_width: float) -> tuple[float, float]:
    lines = wrap_label(fonts, text, size, max_width)
    font = fonts.resolve("sans", "normal", "normal")
    w = max((font.width(ln, size) for ln in lines), default=0.0)
    h = len(lines) * size * LINE_HEIGHT
    return w, h


# ---- draw operations -------------------------------------------------------
def draw_ops(renderer, ops: list, ox: float, oy: float, scale: float = 1.0) -> None:
    import math
    page = renderer.page
    for op in ops:
        kind = op[0]
        if kind == "rect":
            _, x, y, w, h, fill, stroke, lw = op
            page.rect(ox + x * scale, oy + y * scale, w * scale, h * scale,
                      fill=fill, stroke=stroke, line_width=lw * scale)
        elif kind == "round":
            _, x, y, w, h, r, fill, stroke, lw = op
            page.rounded_rect(ox + x * scale, oy + y * scale, w * scale, h * scale,
                              r * scale, fill=fill, stroke=stroke, line_width=lw * scale)
        elif kind == "diamond":
            _, x, y, w, h, fill, stroke, lw = op
            cx, cy = x + w / 2, y + h / 2
            pts = [(cx, y), (x + w, cy), (cx, y + h), (x, cy)]
            page.polygon([(ox + px * scale, oy + py * scale) for px, py in pts],
                         fill=fill, stroke=stroke, line_width=lw * scale)
        elif kind == "ellipse":
            _, x, y, w, h, fill, stroke, lw = op
            page.ellipse(ox + (x + w / 2) * scale, oy + (y + h / 2) * scale,
                         w / 2 * scale, h / 2 * scale, fill=fill, stroke=stroke,
                         line_width=lw * scale)
        elif kind == "circle":
            _, cx, cy, r, fill, stroke, lw = op
            page.ellipse(ox + cx * scale, oy + cy * scale, r * scale, r * scale,
                         fill=fill, stroke=stroke, line_width=lw * scale)
        elif kind == "line":
            _, x1, y1, x2, y2, stroke, lw, dash = op
            page.line(ox + x1 * scale, oy + y1 * scale, ox + x2 * scale,
                      oy + y2 * scale, stroke=stroke, line_width=lw * scale,
                      dash=[d * scale for d in dash] if dash else None)
        elif kind == "poly":
            _, pts, fill, stroke, lw, close = op
            page.polygon([(ox + px * scale, oy + py * scale) for px, py in pts],
                         fill=fill, stroke=stroke, line_width=lw * scale)
        elif kind == "arrow":
            _, x1, y1, x2, y2, stroke, lw, dash, open_head, both = op
            _draw_arrow(page, ox + x1 * scale, oy + y1 * scale,
                        ox + x2 * scale, oy + y2 * scale, stroke, lw * scale,
                        [d * scale for d in dash] if dash else None,
                        open_head, both, scale)
        elif kind == "circle_marker":
            _, cx, cy, stroke, lw = op
            page.ellipse(ox + cx * scale, oy + cy * scale, 4.0 * scale, 4.0 * scale,
                         fill=LABEL_BG, stroke=stroke, line_width=lw * scale)
        elif kind == "x_marker":
            _, cx, cy, stroke, lw = op
            d = 4.0 * scale
            page.line(ox + cx * scale - d, oy + cy * scale - d,
                      ox + cx * scale + d, oy + cy * scale + d,
                      stroke=stroke, line_width=lw * scale)
            page.line(ox + cx * scale - d, oy + cy * scale + d,
                      ox + cx * scale + d, oy + cy * scale - d,
                      stroke=stroke, line_width=lw * scale)
        elif kind == "text":
            _, x, y, text, size, family, weight, style, color, align = op
            renderer.draw_mermaid_text(ox + x * scale, oy + y * scale, text,
                                       size * scale, family, weight, style,
                                       color, align)
        elif kind == "textbox":
            _, x, y, w, h, text, size, family, weight, style, color, align, fill = op
            if fill is not None:
                page.rect(ox + x * scale, oy + y * scale, w * scale, h * scale,
                          fill=fill)
            renderer.draw_mermaid_text(ox + (x + 2) * scale, oy + (y + 2) * scale,
                                       text, size * scale, family, weight, style,
                                       color, align)


def _draw_arrow(page, x1, y1, x2, y2, stroke, lw, dash, open_head, both, scale=1.0):
    import math
    dx, dy = x2 - x1, y2 - y1
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        return
    ux, uy = dx / dist, dy / dist
    head = 8.0 * scale
    half = 3.4 * scale

    if both:
        # shaft between two heads
        s1x, s1y = x1 + ux * head, y1 + uy * head
        s2x, s2y = x2 - ux * head, y2 - uy * head
        page.line(s1x, s1y, s2x, s2y, stroke=stroke, line_width=lw, dash=dash)
    else:
        basex, basey = x2 - ux * head, y2 - uy * head
        page.line(x1, y1, basex, basey, stroke=stroke, line_width=lw, dash=dash)

    def head_tri(tipx, tipy, backward):
        bx = tipx - ux * head * backward
        by = tipy - uy * head * backward
        px, py = -uy * half, ux * half
        return [(tipx, tipy), (bx + px, by + py), (bx - px, by - py)]

    if open_head:
        tri = head_tri(x2, y2, 1)
        page.polyline(tri, stroke=stroke, line_width=lw, close=True)
    else:
        tri = head_tri(x2, y2, 1)
        page.polygon(tri, fill=stroke, stroke=stroke, line_width=lw)
    if both:
        tri = head_tri(x1, y1, -1)
        if open_head:
            page.polyline(tri, stroke=stroke, line_width=lw, close=True)
        else:
            page.polygon(tri, fill=stroke, stroke=stroke, line_width=lw)
