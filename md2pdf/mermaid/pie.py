"""Pie charts."""
from __future__ import annotations

import math
import re

from . import Diagram, EDGE_FONT, LINE_HEIGHT, NODE_FONT, PIE_COLORS, TEXT_COLOR, measure


def parse(lines: list[str]) -> dict:
    title = ""
    slices = []
    showdata = False
    for raw in lines:
        s = raw.strip()
        if not s or s.startswith("%%"):
            continue
        if s.lower().startswith("title"):
            title = s[5:].strip().strip('"').strip()
            continue
        if s.lower() == "showdata":
            showdata = True
            continue
        m = re.match(r'^(?:"([^"]*)"|\'([^\']*)\'|([^:]+?))\s*:\s*([\d.]+)\s*$', s)
        if m:
            label = (m.group(1) or m.group(2) or m.group(3)).strip()
            try:
                val = float(m.group(4))
            except ValueError:
                continue
            slices.append((label, val))
    return {"title": title, "slices": slices, "showdata": showdata}


def layout(model: dict, max_width: float, fonts) -> Diagram:
    slices = model["slices"]
    title = model["title"]
    showdata = model["showdata"]
    if not slices:
        return Diagram(0, 0, [])

    R = 80.0
    title_h = (NODE_FONT * LINE_HEIGHT + 8) if title else 0.0
    cx, cy = R + 10, R + 10 + title_h
    ops = []

    total = sum(v for _l, v in slices) or 1.0
    start = 0.0
    for i, (label, val) in enumerate(slices):
        frac = val / total
        a0 = start
        a1 = start + frac * 360.0
        start = a1
        color = PIE_COLORS[i % len(PIE_COLORS)]
        pts = [(cx, cy)]
        n = max(2, int(frac * 60))
        for k in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * k / n)
            pts.append((cx + R * math.sin(a), cy - R * math.cos(a)))
        ops.append(("poly", pts, color, (255, 255, 255), 0.8, True))

    # legend
    legend_x = 2 * R + 40
    ly = title_h + 6
    max_lw = 0.0
    for i, (label, val) in enumerate(slices):
        color = PIE_COLORS[i % len(PIE_COLORS)]
        ops.append(("rect", legend_x - 14, ly + 2, 10, 10, color, None, 0.6))
        pct = val / total * 100
        txt = "%s (%.0f%%)" % (label, pct) if showdata else "%s" % label
        lines = _wrap(fonts, txt, EDGE_FONT, max(80.0, max_width - legend_x))
        for ln in lines:
            ops.append(("text", legend_x + 2, ly, ln, EDGE_FONT, "sans", "normal",
                        "normal", TEXT_COLOR, "left"))
            max_lw = max(max_lw, measure(fonts, ln, EDGE_FONT))
            ly += EDGE_FONT * LINE_HEIGHT
        ly += 4

    W = legend_x + max_lw + 20
    H = max(2 * R + 20 + title_h, ly)
    if title:
        lw = measure(fonts, title, NODE_FONT)
        ops.append(("text", (W - lw) / 2, 2, title, NODE_FONT, "sans", "bold",
                    "normal", TEXT_COLOR, "left"))
    return Diagram(W, H, ops)


def _wrap(fonts, text, size, max_width):
    from . import wrap_label
    return wrap_label(fonts, text, size, max_width)
