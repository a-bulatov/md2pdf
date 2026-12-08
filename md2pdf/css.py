"""A focused CSS parser and cascade resolver.

Supports the subset of CSS that matters for rendering Markdown: type / class /
id / descendant selectors, the box model (margin, padding, border), text
properties (color, font, decoration, alignment), and colors/lengths.  It is
pure Python and has no external dependencies.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .htmltree import Node

DEFAULT_CSS_PATH = Path(__file__).resolve().parent / "default_style.css"


def load_default_css() -> str:
    if DEFAULT_CSS_PATH.exists():
        return DEFAULT_CSS_PATH.read_text(encoding="utf-8")
    return _FALLBACK_CSS


# ---------------------------------------------------------------------------
# Colors and lengths
# ---------------------------------------------------------------------------

NAMED_COLORS: dict[str, tuple[int, int, int]] = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0),
    "green": (0, 128, 0), "blue": (0, 0, 255), "yellow": (255, 255, 0),
    "cyan": (0, 255, 255), "magenta": (255, 0, 255), "gray": (128, 128, 128),
    "grey": (128, 128, 128), "silver": (192, 192, 192), "maroon": (128, 0, 0),
    "olive": (128, 128, 0), "lime": (0, 255, 0), "teal": (0, 128, 128),
    "navy": (0, 0, 128), "purple": (128, 0, 128), "fuchsia": (255, 0, 255),
    "aqua": (0, 255, 255), "orange": (255, 165, 0), "pink": (255, 192, 203),
    "brown": (165, 42, 42), "gold": (255, 215, 0), "coral": (255, 127, 80),
    "salmon": (250, 128, 114), "tomato": (255, 99, 71), "khaki": (240, 230, 140),
    "violet": (238, 130, 238), "indigo": (75, 0, 130), "crimson": (220, 20, 60),
    "darkgray": (169, 169, 169), "darkgrey": (169, 169, 169),
    "lightgray": (211, 211, 211), "lightgrey": (211, 211, 211),
    "dimgray": (105, 105, 105), "dimgrey": (105, 105, 105),
    "darkslategray": (47, 79, 79), "slategray": (112, 128, 144),
    "seagreen": (46, 139, 87), "steelblue": (70, 130, 180),
    "skyblue": (135, 206, 235), "lightblue": (173, 216, 230),
    "lavender": (230, 230, 250), "beige": (245, 245, 220),
    "ivory": (255, 255, 240), "wheat": (245, 222, 179),
    "rebeccapurple": (102, 51, 153),
}


def parse_color(value: str):
    s = value.strip().lower()
    if s in ("", "transparent"):
        return None
    if s in NAMED_COLORS:
        return NAMED_COLORS[s]
    if s.startswith("#"):
        h = s[1:]
        try:
            if len(h) == 3:
                return tuple(int(c * 2, 16) for c in h)
            if len(h) == 6:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
            if len(h) == 8:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        except ValueError:
            return None
        return None
    m = re.match(r"rgba?\((.*)\)$", s)
    if m:
        parts = [p for p in re.split(r"[,\s]+", m.group(1).strip()) if p]
        try:
            nums = [float(p) for p in parts[:3]]
            rgb = tuple(min(255, max(0, round(n))) if n > 1 else
                        min(255, max(0, round(n * 255))) for n in nums)
            return rgb
        except (ValueError, IndexError):
            return None
    return None


_LEN_RE = re.compile(r"^([+-]?\d*\.?\d+)\s*(px|pt|in|cm|mm|pc|em|rem|%)?$")
_PX = 0.75  # 1 px = 0.75 pt


def parse_length(value: str, em_base: float):
    s = value.strip().lower()
    if s in ("", "0"):
        return 0.0
    if s == "auto":
        return None
    m = _LEN_RE.match(s)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2) or "pt"
    if unit == "px":
        return val * _PX
    if unit == "pt":
        return val
    if unit == "in":
        return val * 72.0
    if unit == "cm":
        return val * 72.0 / 2.54
    if unit == "mm":
        return val * 72.0 / 25.4
    if unit == "pc":
        return val * 12.0
    if unit in ("em", "rem"):
        return val * em_base
    if unit == "%":
        return val / 100.0 * em_base
    return val


FONT_SIZE_KEYWORDS = {
    "xx-small": 7.0, "x-small": 8.0, "small": 9.0, "medium": 11.0,
    "large": 13.0, "x-large": 16.0, "xx-large": 20.0,
}


# ---------------------------------------------------------------------------
# Selectors
# ---------------------------------------------------------------------------

@dataclass
class Compound:
    tag: str | None = None
    classes: frozenset = field(default_factory=frozenset)
    id: str | None = None

    def matches(self, node: Node) -> bool:
        if node.tag in ("#root",) and self.tag is not None:
            return False
        if self.tag is not None and self.tag != "*" and node.tag != self.tag:
            return False
        if self.id is not None and node.get("id") != self.id:
            return False
        if self.classes:
            node_classes = set(node.get("class", "").split())
            if not self.classes.issubset(node_classes):
                return False
        return True


@dataclass
class Rule:
    selector: list[Compound]  # rightmost = the element itself
    declarations: list[tuple[str, str]]
    specificity: tuple[int, int, int]
    order: int


def _parse_compound(text: str) -> Compound:
    tag = None
    classes: set[str] = set()
    ident = None
    # Scan tokens: #id, .class, tag
    parts = re.findall(r"#[\w-]+|\.[\w-]+|[\w-]+|\*", text)
    for p in parts:
        if p == "*":
            tag = "*"
        elif p.startswith("#"):
            ident = p[1:]
        elif p.startswith("."):
            classes.add(p[1:])
        else:
            tag = p.lower()
    return Compound(tag=tag, classes=frozenset(classes), id=ident)


def _parse_selector(text: str) -> list[Compound]:
    text = text.strip().replace(">", " ").replace("+", " ").replace("~", " ")
    comps = [c for c in re.split(r"\s+", text) if c]
    return [_parse_compound(c) for c in comps]


def _specificity(selector: list[Compound]) -> tuple[int, int, int]:
    ids = sum(1 for c in selector if c.id)
    classes = sum(len(c.classes) for c in selector)
    tags = sum(1 for c in selector if c.tag and c.tag != "*")
    return (ids, classes, tags)


def selector_matches(selector: list[Compound], node: Node) -> bool:
    if not selector:
        return False
    if not selector[-1].matches(node):
        return False
    if len(selector) == 1:
        return True
    i = len(selector) - 2
    cur = node.parent
    while cur is not None:
        if selector[i].matches(cur):
            i -= 1
            if i < 0:
                return True
        cur = cur.parent
    return False


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def _strip_comments(text: str) -> str:
    out = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            if j == -1:
                break
            i = j + 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def parse_css(text: str) -> tuple[list[Rule], dict]:
    """Parse CSS into rules plus page info (@page)."""
    text = _strip_comments(text)
    rules: list[Rule] = []
    page: dict = {}
    i = 0
    n = len(text)
    order = 0
    while i < n:
        # skip whitespace
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        if text.startswith("@page", i):
            j = text.find("{", i)
            k = _find_block_end(text, j)
            if j != -1 and k != -1:
                block = text[j + 1:k]
                for prop, val in _parse_declarations(block):
                    page[prop.lower()] = val.strip()
                i = k + 1
                continue
            else:
                break
        # read selector up to '{'
        j = text.find("{", i)
        if j == -1:
            break
        selector_text = text[i:j]
        k = _find_block_end(text, j)
        if k == -1:
            break
        block = text[j + 1:k]
        decls = _parse_declarations(block)
        if decls:
            for sel in selector_text.split(","):
                sel = sel.strip()
                if not sel:
                    continue
                selector = _parse_selector(sel)
                if selector:
                    rules.append(Rule(selector, decls, _specificity(selector), order))
                    order += 1
        i = k + 1
    return rules, page


def _find_block_end(text: str, start: int) -> int:
    depth = 0
    i = start
    while i < len(text):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _parse_declarations(block: str) -> list[tuple[str, str]]:
    decls = []
    for chunk in block.split(";"):
        if ":" not in chunk:
            continue
        prop, val = chunk.split(":", 1)
        prop = prop.strip().lower()
        val = val.strip()
        if prop and val:
            decls.append((prop, val))
    return decls


# ---------------------------------------------------------------------------
# Style resolution
# ---------------------------------------------------------------------------

_INHERITED = {
    "color", "font_family", "font_size", "font_weight", "font_style",
    "line_height", "text_align", "white_space", "list_style_type",
}


def default_style() -> dict:
    return {
        "color": (34, 34, 34),
        "background_color": None,
        "font_family": "sans",
        "font_size": 11.0,
        "font_weight": "normal",
        "font_style": "normal",
        "line_height": 1.2,
        "text_align": "left",
        "text_decoration": (),
        "white_space": "normal",
        "margin": (0.0, 0.0, 0.0, 0.0),
        "padding": (0.0, 0.0, 0.0, 0.0),
        "border": (None, None, None, None),
        "border_radius": 0.0,
        "list_style_type": "disc",
    }


def _family_key(value: str) -> str:
    v = value.lower()
    if any(k in v for k in ("mono", "courier", "consolas", "menlo", "source code")):
        return "mono"
    if any(k in v for k in ("serif", "times", "georgia", "garamond")):
        return "serif"
    return "sans"


def _weight_key(value: str) -> str:
    v = value.strip().lower()
    if v in ("bold", "bolder") or (v.isdigit() and int(v) >= 600):
        return "bold"
    return "normal"


def _style_key(value: str) -> str:
    return "italic" if value.strip().lower() in ("italic", "oblique") else "normal"


class StyleResolver:
    def __init__(self, rules: list[Rule]):
        self.rules = rules
        self._cache: dict[int, dict] = {}

    def style_for(self, node: Node, parent: dict | None) -> dict:
        if parent is None:
            parent = default_style()
        key = id(node)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        matched: list[Rule] = [r for r in self.rules if selector_matches(r.selector, node)]
        matched.sort(key=lambda r: (r.specificity, r.order))

        st = default_style()
        for k in _INHERITED:
            st[k] = parent[k]

        # Resolve font-size first (em base = parent font size).
        base = parent["font_size"]
        font_size = parent["font_size"]
        for r in matched:
            for prop, val in r.declarations:
                if prop == "font-size":
                    fs = self._resolve_font_size(val, base)
                    if fs is not None:
                        font_size = fs
        st["font_size"] = font_size

        # Now apply everything else (em base = element font size).
        for r in matched:
            for prop, val in r.declarations:
                self._apply(st, prop, val, font_size)
        self._cache[key] = st
        return st

    @staticmethod
    def _resolve_font_size(val: str, base: float):
        s = val.strip().lower()
        if s in FONT_SIZE_KEYWORDS:
            return FONT_SIZE_KEYWORDS[s]
        if s in ("smaller",):
            return base * 0.85
        if s == "larger":
            return base * 1.15
        return parse_length(val, base)

    def _apply(self, st: dict, prop: str, val: str, em_base: float) -> None:
        if prop == "color":
            c = parse_color(val)
            if c is not None:
                st["color"] = c
        elif prop == "background-color":
            st["background_color"] = parse_color(val)
        elif prop == "font-family":
            st["font_family"] = _family_key(val)
        elif prop == "font-weight":
            st["font_weight"] = _weight_key(val)
        elif prop == "font-style":
            st["font_style"] = _style_key(val)
        elif prop == "font-size":
            pass  # handled above
        elif prop == "line-height":
            v = val.strip().lower()
            if v == "normal":
                st["line_height"] = 1.2
            elif re.match(r"^[+-]?\d*\.?\d+$", v):
                # unitless number -> multiplier
                st["line_height"] = float(v)
            else:
                lh = parse_length(val, em_base)
                if lh is not None:
                    st["line_height"] = lh / em_base
        elif prop == "text-align":
            a = val.strip().lower()
            st["text_align"] = {"start": "left", "end": "right"}.get(a, a)
        elif prop == "text-decoration":
            if val.strip().lower() in ("none",):
                st["text_decoration"] = ()
            else:
                deco = []
                for tok in val.lower().split():
                    if tok in ("underline", "line-through"):
                        deco.append(tok)
                st["text_decoration"] = tuple(deco)
        elif prop == "white-space":
            v = val.strip().lower()
            st["white_space"] = "pre" if v in ("pre", "pre-wrap") else "normal"
        elif prop == "list-style-type":
            st["list_style_type"] = val.strip().lower()
        elif prop in ("margin", "margin-top", "margin-right", "margin-bottom", "margin-left"):
            self._apply_box(st, "margin", prop, val, em_base)
        elif prop in ("padding", "padding-top", "padding-right", "padding-bottom", "padding-left"):
            self._apply_box(st, "padding", prop, val, em_base)
        elif prop in ("border", "border-top", "border-right", "border-bottom", "border-left"):
            self._apply_border(st, prop, val, em_base)
        elif prop == "border-radius":
            r = parse_length(val, em_base)
            if r is not None:
                st["border_radius"] = r
        elif prop == "border-collapse":
            pass

    @staticmethod
    def _apply_box(st: dict, kind: str, prop: str, val: str, em_base: float) -> None:
        values = [parse_length(v, em_base) for v in val.split()]
        values = [v for v in values if v is not None]
        if not values:
            return
        current = list(st[kind])
        if len(values) == 1:
            t = r = b = l = values[0]
        elif len(values) == 2:
            t, b = values[0], values[0]
            r, l = values[1], values[1]
        elif len(values) == 3:
            t, r, b, l = values[0], values[1], values[2], values[1]
        else:
            t, r, b, l = values[0], values[1], values[2], values[3]
        idx = {"-top": 0, "-right": 1, "-bottom": 2, "-left": 3}
        if prop == kind:
            current = [t, r, b, l]
        else:
            side = prop[len(kind):]
            current[idx[side]] = values[0]
        st[kind] = tuple(current)

    @staticmethod
    def _apply_border(st: dict, prop: str, val: str, em_base: float) -> None:
        width = 1.0
        style = "solid"
        color: tuple[int, int, int] | None = (0, 0, 0)
        for tok in val.split():
            tl = tok.lower()
            if tl in ("solid", "dashed", "dotted", "double", "none", "hidden"):
                style = tl
            else:
                c = parse_color(tok)
                if c is not None:
                    color = c
                else:
                    w = parse_length(tok, em_base)
                    if w is not None:
                        width = w
        if style in ("none", "hidden"):
            side_val = None
        else:
            side_val = (width, style, color)

        sides = {"border": (0, 1, 2, 3),
                 "border-top": (0,), "border-right": (1,),
                 "border-bottom": (2,), "border-left": (3,)}
        borders = list(st["border"])
        for idx in sides[prop]:
            borders[idx] = side_val
        st["border"] = tuple(borders)


# Minimal fallback (kept in sync with default_style.css) in case the file is
# missing from the installation.
_FALLBACK_CSS = """
body { font-family: sans-serif; font-size: 11pt; color: #222222; line-height: 1.35; }
h1 { font-size: 24pt; margin: 18pt 0 12pt 0; font-weight: bold; }
h2 { font-size: 18pt; margin: 16pt 0 10pt 0; font-weight: bold; }
h3 { font-size: 14pt; margin: 14pt 0 8pt 0; font-weight: bold; }
h4 { font-size: 12pt; margin: 12pt 0 6pt 0; font-weight: bold; }
h5 { font-size: 11pt; margin: 10pt 0 6pt 0; font-weight: bold; }
h6 { font-size: 10pt; margin: 10pt 0 6pt 0; font-weight: bold; color: #555555; }
p { margin: 0 0 8pt 0; }
a { color: #1a5fb4; text-decoration: underline; }
code { font-family: monospace; font-size: 9.5pt; background-color: #f2f2f2; }
pre { font-family: monospace; font-size: 9.5pt; background-color: #f6f6f6; border: 1pt solid #dddddd; padding: 8pt; margin: 0 0 10pt 0; }
blockquote { margin: 0 0 10pt 0; padding: 6pt 12pt; border-left: 3pt solid #999999; background-color: #fafafa; }
ul, ol { margin: 0 0 8pt 0; padding-left: 22pt; }
table { border-collapse: collapse; margin: 0 0 12pt 0; }
th, td { border: 1pt solid #cccccc; padding: 4pt 8pt; text-align: left; }
th { background-color: #eeeeee; font-weight: bold; }
hr { border-top: 1pt solid #cccccc; margin: 12pt 0; }
"""
