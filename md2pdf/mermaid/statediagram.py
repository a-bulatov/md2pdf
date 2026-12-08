"""State diagrams (built on top of the flowchart layout)."""
from __future__ import annotations

import re

from . import Diagram
from . import flowchart


def parse(lines: list[str]) -> dict:
    direction = "LR"
    nodes = {}
    edges = []
    aliases = {}
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        if re.match(r"^stateDiagram", line, re.I):
            m = re.search(r"\b(TB|TD|BT|LR|RL)\b", line, re.I)
            if m:
                direction = m.group(1).upper()
            continue
        m = re.match(r'^state\s+"([^"]*)"\s+as\s+([\w.\-]+)$', line)
        if m:
            aliases[m.group(2)] = m.group(1)
            continue
        m = re.match(r"^state\s+([\w.\-]+)$", line)
        if m:
            aliases.setdefault(m.group(1), m.group(1))
            continue
        m = re.match(r"^([\w.\-]+|\[\*\])\s*(?:-->|->)\s*([\w.\-]+|\[\*\])(?:\s*:\s*(.*))?$", line)
        if m:
            src = "__start__" if m.group(1) == "[*]" else m.group(1)
            dst = "__end__" if m.group(2) == "[*]" else m.group(2)
            edges.append({"src": src, "dst": dst, "kind": "arrow",
                          "label": (m.group(3) or "").strip()})
            continue
    for e in edges:
        for end in ("src", "dst"):
            nid = e[end]
            if nid in ("__start__", "__end__"):
                nodes[nid] = {"id": nid, "text": "", "shape": "circle"}
            elif nid not in nodes:
                nodes[nid] = {"id": nid, "text": aliases.get(nid, nid), "shape": "round"}
    for alias, label in aliases.items():
        if alias not in nodes:
            nodes[alias] = {"id": alias, "text": label, "shape": "round"}
    return {"direction": direction, "nodes": nodes, "edges": edges,
            "subgraphs": [], "class_of": {}, "class_defs": {}}


def layout(model: dict, max_width: float, fonts) -> Diagram:
    return flowchart.layout(model, max_width, fonts)
