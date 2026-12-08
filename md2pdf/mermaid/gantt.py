"""Gantt charts."""
from __future__ import annotations

import datetime as dt
import re

from . import Diagram, EDGE_FONT, LINE_HEIGHT, NODE_FONT, TEXT_COLOR, measure

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DUR_RE = re.compile(r"^(\d+)\s*(d|w|m|h|day|days|week|weeks)$", re.I)


def parse(lines: list[str]) -> dict:
    title = ""
    sections = []
    cur_section = None
    for raw in lines:
        s = raw.strip()
        if not s or s.startswith("%%"):
            continue
        if s.lower().startswith("title"):
            title = s[5:].strip().strip('"').strip()
            continue
        if s.lower().startswith("dateformat"):
            continue
        if s.lower().startswith("section"):
            cur_section = s[len("section"):].strip()
            sections.append({"title": cur_section, "tasks": []})
            continue
        if ":" in s:
            label, spec = s.split(":", 1)
            label = label.strip()
            start, dur = _parse_spec(spec.strip())
            task = {"label": label, "start": start, "dur": dur}
            if cur_section is not None and sections:
                sections[-1]["tasks"].append(task)
            else:
                sections.append({"title": "", "tasks": [task]})
    return {"title": title, "sections": sections}


def _parse_spec(spec: str):
    start = None
    dur = None
    for tok in spec.split(","):
        tok = tok.strip()
        if _DATE_RE.match(tok):
            try:
                start = dt.date.fromisoformat(tok)
            except ValueError:
                pass
        elif tok.lower().startswith("after"):
            continue
        else:
            m = _DUR_RE.match(tok)
            if m:
                n = int(m.group(1))
                u = m.group(2).lower()
                dur = {"d": n, "day": n, "days": n, "w": n * 7, "week": n * 7,
                       "weeks": n * 7, "m": n * 30, "h": n / 24.0}[u]
    return start, dur


def layout(model: dict, max_width: float, fonts) -> Diagram:
    title = model["title"]
    sections = model["sections"]
    tasks = []
    for sec in sections:
        for t in sec["tasks"]:
            tasks.append((sec["title"], t))

    if not tasks:
        return Diagram(0, 0, [])

    # resolve dates
    known = [t["start"] for _s, t in tasks if t["start"] is not None]
    if known:
        project_start = min(known)
    else:
        project_start = dt.date.today()
    resolved = []
    for sec_title, t in tasks:
        start = t["start"] or project_start
        dur = t["dur"] if t["dur"] is not None else 1.0
        resolved.append((sec_title, t["label"], start, dur))
    end_dates = [start + dt.timedelta(days=dur) for _s, _l, start, dur in resolved]
    project_end = max(end_dates)
    total_days = max(1.0, (project_end - project_start).days)

    label_w = 110.0
    x_left = label_w + 8
    chart_w = max(100.0, max_width - x_left)
    scale = chart_w / total_days

    ops = []
    title_h = (NODE_FONT * LINE_HEIGHT + 8) if title else 0.0
    header_h = 22.0
    row_h = 22.0

    def y_of(i):
        return title_h + header_h + i * row_h

    # title
    if title:
        lw = measure(fonts, title, NODE_FONT)
        ops.append(("text", (max_width - lw) / 2, 2, title, NODE_FONT, "sans",
                    "bold", "normal", TEXT_COLOR, "left"))

    # date ticks
    tick = _tick_interval(total_days)
    grid_y0 = title_h
    grid_y1 = y_of(len(resolved)) + row_h
    d = 0
    while d <= total_days + 0.001:
        x = x_left + d * scale
        ops.append(("line", x, grid_y0, x, grid_y1, (225, 225, 225), 0.5, None))
        label = (project_start + dt.timedelta(days=int(d))).isoformat()
        lw = measure(fonts, label, 7.0)
        ops.append(("text", x - lw / 2, title_h + 2, label, 7.0, "sans", "normal",
                    "normal", (110, 110, 110), "left"))
        d += tick

    # rows
    colors = [(219, 229, 241), (223, 233, 220), (248, 233, 214)]
    ci = 0
    for i, (sec_title, label, start, dur) in enumerate(resolved):
        color = colors[ci % len(colors)]
        is_header = bool(sec_title) and (i == 0 or resolved[i - 1][0] != sec_title)
        if is_header:
            ops.append(("text", 0, y_of(i), sec_title, EDGE_FONT, "sans", "bold",
                        "normal", TEXT_COLOR, "left"))
        else:
            # task label in left column
            lw = measure(fonts, label, EDGE_FONT)
            ops.append(("text", label_w - lw, y_of(i) + 4, label, EDGE_FONT, "sans",
                        "normal", "normal", TEXT_COLOR, "left"))
        bx = x_left + (start - project_start).days * scale
        bw = max(2.0, dur * scale)
        ops.append(("round", bx, y_of(i) + 2, bw, row_h - 6, 3, color,
                    (110, 110, 110), 0.6))
        if is_header and dur >= 2 and bw > measure(fonts, label, EDGE_FONT) + 6:
            lw = measure(fonts, label, EDGE_FONT)
            ops.append(("text", bx + (bw - lw) / 2, y_of(i) + 4, label, EDGE_FONT,
                        "sans", "normal", "normal", TEXT_COLOR, "left"))
        ci += 1

    H = y_of(len(resolved)) + row_h + 8
    return Diagram(max_width, H, ops)


def _tick_interval(total_days: float) -> float:
    for t in (1, 2, 5, 7, 14, 30, 60, 90, 180, 365):
        if total_days / t <= 12:
            return float(t)
    return 365.0
