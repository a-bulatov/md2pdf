"""Sequence diagrams."""
from __future__ import annotations

import re

from . import (
    Diagram, EDGE_FONT, LABEL_BG, LINE_COLOR, LINE_HEIGHT, NODE_FONT,
    TEXT_COLOR, measure, wrap_label,
)

_MSG_OPS = ["-->>", "->>", "-->", "->", "-x", "-)"]
_MSG_RE = re.compile(
    r"^([\w.\-]+)\s*(?P<op>-->>|->>|-->|->|-x|-\))\s*([\w.\-]+)\s*:?\s*(.*)$")
_PART_RE = re.compile(r"^(?:participant|actor)\s+([\w.\-]+)(?:\s+as\s+(.+))?$", re.I)
_NOTE_RE = re.compile(r"^note\s+(left of|right of|over)\s+([\w.,\-\s]+?)\s*:\s*(.*)$", re.I)
_ACT_RE = re.compile(r"^(activate|deactivate)\s+([\w.\-]+)$")


def parse(lines: list[str]) -> dict:
    participants: list[tuple[str, str]] = []
    known: set[str] = set()
    events: list = []

    def ensure(pid: str):
        if pid not in known:
            known.add(pid)
            participants.append((pid, pid))

    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        if re.match(r"^sequenceDiagram\b", line, re.I):
            continue
        m = _PART_RE.match(line)
        if m:
            pid, label = m.group(1), (m.group(2) or m.group(1)).strip()
            if pid not in known:
                known.add(pid)
                participants.append((pid, label))
            continue
        m = _ACT_RE.match(line)
        if m:
            ensure(m.group(2))
            events.append(("activate" if m.group(1) == "activate" else "deactivate",
                           m.group(2)))
            continue
        m = _NOTE_RE.match(line)
        if m:
            actors = [a.strip() for a in m.group(2).split(",") if a.strip()]
            for a in actors:
                ensure(a)
            events.append(("note", m.group(1), actors, m.group(3)))
            continue
        m = _MSG_RE.match(line)
        if m:
            frm, op, to, text = m.group(1), m.group("op"), m.group(3), m.group(4).strip()
            ensure(frm)
            ensure(to)
            events.append(("message", frm, to, op, text))
            continue
    return {"participants": participants, "events": events}


def layout(model: dict, max_width: float, fonts) -> Diagram:
    participants = model["participants"]
    events = model["events"]
    if not participants:
        return Diagram(0, 0, [])

    lane_w = []
    for _pid, label in participants:
        lane_w.append(max(measure(fonts, label, NODE_FONT) + 12, 78.0))
    total = sum(lane_w)
    if total > max_width and total > 0:
        lane_w = [w * max_width / total for w in lane_w]
    xpos = []
    cur = 0.0
    for w in lane_w:
        xpos.append(cur)
        cur += w
    W = cur
    center = [xpos[i] + lane_w[i] / 2 for i in range(len(lane_w))]
    index = {pid: i for i, (pid, _l) in enumerate(participants)}

    box_h = 26.0
    ops = []

    # participant boxes
    for i, (pid, label) in enumerate(participants):
        x = xpos[i] + 4
        w = lane_w[i] - 8
        ops.append(("round", x, 0, w, box_h, 6, (224, 233, 245),
                    (80, 90, 110), 0.9))
        lw = measure(fonts, label, NODE_FONT)
        ops.append(("text", x + (w - lw) / 2, (box_h - NODE_FONT * LINE_HEIGHT) / 2,
                    label, NODE_FONT, "sans", "bold", "normal", TEXT_COLOR, "left"))

    y = box_h + 18.0
    activations = {}
    for ev in events:
        kind = ev[0]
        if kind == "message":
            _frm, to, op, text = ev[1], ev[2], ev[3], ev[4]
            i, j = index[_frm], index[to]
            x1, x2 = center[i], center[j]
            text_h = 0.0
            if text:
                span = abs(center[j] - center[i])
                lines = wrap_label(fonts, text, EDGE_FONT, max(40.0, span - 8))
                text_h = len(lines) * EDGE_FONT * LINE_HEIGHT + 3
                mid = (center[i] + center[j]) / 2
                ty = y
                for ln in lines:
                    lw = measure(fonts, ln, EDGE_FONT)
                    ops.append(("text", mid - lw / 2, ty, ln, EDGE_FONT,
                                "sans", "normal", "normal", TEXT_COLOR, "left"))
                    ty += EDGE_FONT * LINE_HEIGHT
            arrow_y = y + text_h + 2
            _emit_msg(ops, x1, x2, arrow_y, op)
            y = arrow_y + 20.0
        elif kind == "note":
            placement, actors, text = ev[1], ev[2], ev[3]
            idxs = [index[a] for a in actors]
            left = min(center[i] for i in idxs)
            right = max(center[i] for i in idxs)
            if placement == "left of":
                left, right = center[idxs[0]] - lane_w[idxs[0]] / 2, center[idxs[0]]
            elif placement == "right of":
                left, right = center[idxs[0]], center[idxs[0]] + lane_w[idxs[0]] / 2
            lines = wrap_label(fonts, text, EDGE_FONT, max(60.0, right - left - 12))
            w = max((measure(fonts, ln, EDGE_FONT) for ln in lines), default=40.0) + 12
            h = len(lines) * EDGE_FONT * LINE_HEIGHT + 8
            nx = (left + right) / 2 - w / 2
            ops.append(("round", nx, y, w, h, 5, (255, 250, 220), (180, 160, 60), 0.8))
            ty = y + 4
            for ln in lines:
                lw = measure(fonts, ln, EDGE_FONT)
                ops.append(("text", nx + (w - lw) / 2, ty, ln, EDGE_FONT,
                            "sans", "normal", "normal", TEXT_COLOR, "left"))
                ty += EDGE_FONT * LINE_HEIGHT
            y += h + 8
        elif kind == "activate":
            activations[ev[1]] = y
        elif kind == "deactivate":
            start = activations.pop(ev[1], None)
            if start is not None:
                cx = center[index[ev[1]]]
                ops.append(("rect", cx - 4, start, 8, y - start, (224, 224, 224),
                            (150, 150, 150), 0.6))

    H = y + 6.0

    # lifelines (dashed) from box bottom to content bottom
    for i in range(len(participants)):
        cx = center[i]
        ops.append(("line", cx, box_h + 6, cx, H, (170, 170, 170), 0.7, [3, 3]))

    # redraw participant boxes on top of lifelines
    for i, (pid, label) in enumerate(participants):
        x = xpos[i] + 4
        w = lane_w[i] - 8
        ops.append(("round", x, 0, w, box_h, 6, (224, 233, 245),
                    (80, 90, 110), 0.9))
        lw = measure(fonts, label, NODE_FONT)
        ops.append(("text", x + (w - lw) / 2, (box_h - NODE_FONT * LINE_HEIGHT) / 2,
                    label, NODE_FONT, "sans", "bold", "normal", TEXT_COLOR, "left"))

    return Diagram(W, H, ops)


def _emit_msg(ops, x1, x2, y, op):
    lc = LINE_COLOR
    if op == "->":
        ops.append(("arrow", x1, y, x2, y, lc, 1.2, None, False, False))
    elif op == "-->":
        ops.append(("arrow", x1, y, x2, y, lc, 1.2, [4, 3], False, False))
    elif op == "->>":
        ops.append(("arrow", x1, y, x2, y, lc, 1.2, None, True, False))
    elif op == "-->>":
        ops.append(("arrow", x1, y, x2, y, lc, 1.2, [4, 3], True, False))
    elif op == "-x":
        ops.append(("line", x1, y, x2, y, lc, 1.2, None))
        ops.append(("x_marker", x2, y, lc, 1.2))
    elif op == "-)":
        ops.append(("line", x1, y, x2, y, lc, 1.2, None))
        ops.append(("circle_marker", x2, y, lc, 1.2))
