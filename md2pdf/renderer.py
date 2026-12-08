"""Layout engine: renders the styled HTML tree into PDF pages.

Handles block flow (headings, paragraphs, lists, block quotes, code blocks,
tables, horizontal rules) and inline flow (bold, italic, code, links, strikethrough),
with word wrapping, page breaks, and CSS-driven styling.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .css import StyleResolver
from .fonts import Font, FontManager
from .htmltree import Node
from .pdfwriter import PDFWriter, Page

BLOCK_TAGS = {
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "ul", "ol",
    "blockquote", "pre", "table", "hr", "body", "section", "article",
}


@dataclass
class Run:
    text: str
    family: str
    weight: str
    style: str
    size: float
    color: tuple
    decoration: tuple
    line_height: float
    font: Font


def _roman(n: int) -> str:
    vals = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
            (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
            (5, "V"), (4, "IV"), (1, "I")]
    out = []
    for v, s in vals:
        while n >= v:
            out.append(s)
            n -= v
    return "".join(out)


class Renderer:
    def __init__(self, writer: PDFWriter, font_manager: FontManager,
                 resolver: StyleResolver,
                 margin: tuple[float, float, float, float] = (56.7, 56.7, 56.7, 56.7)):
        self.writer = writer
        self.fonts = font_manager
        self.resolver = resolver
        self.margin = margin
        self.top_limit = margin[0]
        self.right_limit = writer.page_width - margin[1]
        self.bottom_limit = writer.page_height - margin[2]
        self.left = margin[3]
        self.content_width = writer.page_width - margin[3] - margin[1]

        self.page: Page | None = None
        self.y = 0.0
        self._at_page_top = True
        self._pending_bottom = 0.0
        self._font_cache: dict = {}
        self._pdf_font_cache: dict = {}

    # -- fonts ----------------------------------------------------------
    def _font(self, run: Run) -> Font:
        key = (run.family, run.weight, run.style)
        f = self._font_cache.get(key)
        if f is None:
            f = self.fonts.resolve(run.family, run.weight, run.style)
            self._font_cache[key] = f
        return f

    def _pdf_font(self, run: Run):
        key = (run.family, run.weight, run.style)
        pf = self._pdf_font_cache.get(key)
        if pf is None:
            pf = self.writer.register_font(self._font(run), run.family, run.weight, run.style)
            self._pdf_font_cache[key] = pf
        return pf

    def _token_width(self, text: str, run: Run) -> float:
        return run.font.width(text, run.size)

    # -- paging ---------------------------------------------------------
    def _new_page(self) -> None:
        self.page = self.writer.new_page()
        self.y = self.top_limit
        self._at_page_top = True
        self._pending_bottom = 0.0

    def _ensure_space(self, height: float) -> None:
        if self.y + height > self.bottom_limit and self.y > self.top_limit + 0.5:
            self._new_page()

    # -- margins --------------------------------------------------------
    def _apply_margin_top(self, st: dict) -> None:
        if self._at_page_top:
            self._at_page_top = False
            return
        m = max(self._pending_bottom, st["margin"][0])
        self._pending_bottom = 0.0
        self.y += m

    def _apply_margin_bottom(self, st: dict) -> None:
        self._pending_bottom = st["margin"][2]

    # -- entry point ----------------------------------------------------
    def render(self, root: Node) -> None:
        body = None
        for c in root.children:
            if isinstance(c, Node) and c.tag == "body":
                body = c
                break
        container = body if body is not None else root
        body_style = self.resolver.style_for(container, None)
        self._new_page()
        for child in container.children:
            if isinstance(child, Node):
                self._render_block(child, body_style)
            elif isinstance(child, str) and child.strip():
                self._render_text_block(child, body_style)

    # -- block dispatch -------------------------------------------------
    def _render_block(self, node: Node, parent_style: dict) -> None:
        st = self.resolver.style_for(node, parent_style)
        tag = node.tag
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._block_heading(node, st)
        elif tag == "p":
            self._block_paragraph(node, st)
        elif tag in ("ul", "ol"):
            self._block_list(node, st, self.left, 0)
        elif tag == "blockquote":
            self._block_quote(node, st)
        elif tag == "pre":
            self._block_pre(node, st)
        elif tag == "table":
            self._block_table(node, st)
        elif tag == "hr":
            self._block_hr(st)
        else:
            for child in node.children:
                if isinstance(child, Node):
                    self._render_block(child, st)
                elif isinstance(child, str) and child.strip():
                    self._render_text_block(child, st)

    # -- text blocks ----------------------------------------------------
    def _render_text_block(self, text: str, st: dict) -> None:
        runs = [self._make_run(text, st)]
        self._emit_lines(runs, st, self.left, self.content_width)
        self._apply_margin_bottom(st)

    def _block_heading(self, node: Node, st: dict) -> None:
        self._apply_margin_top(st)
        runs = self._collect_runs(node, st)
        self._emit_lines(runs, st, self.left, self.content_width)
        self._apply_margin_bottom(st)

    def _block_paragraph(self, node: Node, st: dict) -> None:
        self._apply_margin_top(st)
        runs = self._collect_runs(node, st)
        self._emit_lines(runs, st, self.left, self.content_width)
        self._apply_margin_bottom(st)

    def _emit_lines(self, runs: list, st: dict, base_x: float, avail: float) -> None:
        lines = self._wrap(runs, avail)
        for line in lines:
            h = self._line_height(line)
            self._ensure_space(h)
            asc = self._line_ascent(line)
            baseline = self.y + asc
            self._draw_line_at(line, st, base_x, baseline, avail)
            self.y += h

    # -- inline collection ---------------------------------------------
    def _make_run(self, text: str, st: dict) -> Run:
        return Run(
            text=text,
            family=st["font_family"],
            weight=st["font_weight"],
            style=st["font_style"],
            size=st["font_size"],
            color=st["color"],
            decoration=st["text_decoration"],
            line_height=st["line_height"],
            font=self.fonts.resolve(st["font_family"], st["font_weight"], st["font_style"]),
        )

    def _collect_runs(self, node: Node, block_style: dict) -> list[Run]:
        runs: list[Run] = []
        self._collect_inline(node, block_style, runs)
        return runs

    def _collect_inline(self, node: Node, parent_style: dict, runs: list) -> None:
        for child in node.children:
            if isinstance(child, str):
                if child:
                    runs.append(self._make_run(child, parent_style))
            else:
                st = self.resolver.style_for(child, parent_style)
                tag = child.tag
                if tag == "br":
                    runs.append(self._make_run("\n", parent_style))
                elif tag == "img":
                    alt = child.get("alt", "").strip()
                    if alt:
                        runs.append(self._make_run("[%s]" % alt, st))
                else:
                    self._collect_inline(child, st, runs)

    # -- line wrapping --------------------------------------------------
    def _wrap(self, runs: list[Run], max_width: float) -> list[list]:
        tokens: list = []
        for run in runs:
            parts = run.text.split("\n")
            for pi, part in enumerate(parts):
                if pi > 0:
                    tokens.append(("BR", None))
                for m in re.finditer(r"\S+|[ \t]+", part):
                    tokens.append((m.group(), run))
        lines: list = []
        line: list = []
        width = 0.0

        def flush():
            nonlocal line, width
            while line and line[-1][0].isspace():
                width -= self._token_width(*line[-1])
                line.pop()
            if line:
                lines.append(line)
            line = []
            width = 0.0

        for text, run in tokens:
            if text == "BR":
                flush()
                continue
            if text.isspace():
                if line and not line[-1][0].isspace():
                    line.append((text, run))
                    width += self._token_width(text, run)
                continue
            w = self._token_width(text, run)
            if line and width + w > max_width:
                flush()
            if w > max_width:
                for chunk in self._break_word(text, run, max_width):
                    lines.append([(chunk, run)])
                continue
            line.append((text, run))
            width += w
        flush()
        return lines

    def _break_word(self, text: str, run: Run, max_width: float) -> list[str]:
        chunks = []
        current = ""
        for ch in text:
            if current and run.font.width(current + ch, run.size) > max_width:
                chunks.append(current)
                current = ch
            else:
                current += ch
        if current:
            chunks.append(current)
        return chunks

    def _line_height(self, tokens: list) -> float:
        h = 0.0
        for _t, run in tokens:
            h = max(h, run.size * run.line_height)
        return h

    def _line_ascent(self, tokens: list) -> float:
        a = 0.0
        for _t, run in tokens:
            a = max(a, run.font.ascender * run.size / run.font.units_per_em)
        return a

    # -- line drawing ---------------------------------------------------
    def _draw_line_at(self, tokens: list, st: dict, base_x: float,
                      baseline: float, avail: float) -> None:
        total = sum(self._token_width(t, r) for t, r in tokens)
        align = st["text_align"]
        if align == "center":
            x = base_x + (avail - total) / 2
        elif align == "right":
            x = base_x + (avail - total)
        else:
            x = base_x
        for text, run in tokens:
            if not text or text.isspace():
                if text:
                    x += self._token_width(text, run)
                continue
            pdf_font = self._pdf_font(run)
            gids = pdf_font.encode(text)
            deco = run.decoration
            self.page.text(x, baseline, pdf_font, gids, run.size, run.color,
                           strike="line-through" in deco,
                           underline="underline" in deco)
            x += self._token_width(text, run)

    # -- lists ----------------------------------------------------------
    def _block_list(self, node: Node, st: dict, x: float, depth: int) -> None:
        self._apply_margin_top(st)
        marker_type = st["list_style_type"]
        pad_left = st["padding"][3]
        content_x = x + pad_left
        index = 0
        for child in node.children:
            if not isinstance(child, Node) or child.tag != "li":
                continue
            index += 1
            self._render_li(child, self.resolver.style_for(child, st),
                            x, content_x, marker_type, index, depth)
        self._apply_margin_bottom(st)

    def _render_li(self, li: Node, li_style: dict, x: float, content_x: float,
                   marker_type: str, index: int, depth: int) -> None:
        self.y += li_style["margin"][0]
        # marker
        marker = self._marker_text(marker_type, index)
        mfont = self.fonts.resolve("sans", "normal", "normal")
        msize = li_style["font_size"]
        if marker:
            mw = mfont.width(marker, msize)
            marker_x = content_x - 6.0 - mw
            # baseline: align with first line
            first_ascent = li_style["font_size"] * (mfont.ascender / mfont.units_per_em)
            # We draw the marker now; content rendering starts at self.y.
            baseline = self.y + first_ascent
            self._draw_simple_text(marker_x, baseline, marker, mfont, msize,
                                   li_style["color"])
        # content
        self._render_li_children(li, li_style, content_x, depth)

    def _render_li_children(self, li: Node, li_style: dict, content_x: float,
                            depth: int) -> None:
        inline_nodes: list = []
        block_nodes: list = []
        for child in li.children:
            if isinstance(child, str):
                if child.strip():
                    inline_nodes.append(child)
            elif child.tag in BLOCK_TAGS:
                block_nodes.append(child)
            else:
                inline_nodes.append(child)
        avail = self.right_limit - content_x
        if inline_nodes:
            runs = self._collect_inline_nodes(inline_nodes, li_style)
            self._emit_lines(runs, li_style, content_x, avail)
        for bnode in block_nodes:
            self._render_block(bnode, li_style)

    def _collect_inline_nodes(self, nodes: list, parent_style: dict) -> list[Run]:
        runs: list[Run] = []
        for n in nodes:
            if isinstance(n, str):
                runs.append(self._make_run(n, parent_style))
            else:
                self._collect_inline(n, parent_style, runs)
        return runs

    @staticmethod
    def _marker_text(marker_type: str, index: int) -> str:
        if marker_type == "none":
            return ""
        if marker_type == "circle":
            return "\u25cb"
        if marker_type == "square":
            return "\u25aa"
        if marker_type == "decimal":
            return "%d." % index
        if marker_type == "decimal-leading-zero":
            return "%02d." % index
        if marker_type == "lower-alpha":
            return chr(96 + ((index - 1) % 26) + 1) + "."
        if marker_type == "upper-alpha":
            return chr(64 + ((index - 1) % 26) + 1) + "."
        if marker_type == "lower-roman":
            return _roman(index).lower() + "."
        if marker_type == "upper-roman":
            return _roman(index) + "."
        return "\u2022"

    def _draw_simple_text(self, x: float, baseline: float, text: str,
                          font: Font, size: float, color: tuple) -> None:
        pdf_font = self.writer.register_font(font, font.family, font.weight, font.style)
        gids = pdf_font.encode(text)
        self.page.text(x, baseline, pdf_font, gids, size, color)

    # -- block quote ----------------------------------------------------
    def _block_quote(self, node: Node, st: dict) -> None:
        self._apply_margin_top(st)
        pad_t, pad_r, pad_b, pad_l = st["padding"]
        border_left = st["border"][3]
        border_w = border_left[0] if border_left else 0.0
        inner_x = self.left + pad_l + border_w
        inner_avail = self.content_width - pad_l - pad_r - border_w
        start_y = self.y + pad_t
        # Render children blocks into the indented area.
        for child in node.children:
            if isinstance(child, Node):
                self._render_block(child, self.resolver.style_for(child, st))
            elif isinstance(child, str) and child.strip():
                self._render_text_block(child, st)
        end_y = self.y + pad_b
        # Draw background + left border after knowing the extent.
        if st["background_color"] is not None:
            self.page.rect(self.left, start_y, self.content_width, end_y - start_y,
                           fill=st["background_color"])
        if border_left:
            bw, bstyle, bcolor = border_left
            self.page.line(self.left + bw / 2, start_y, self.left + bw / 2, end_y,
                           stroke=bcolor, line_width=bw, dash=self._dash(bstyle))
        self._apply_margin_bottom(st)

    @staticmethod
    def _dash(style: str):
        if style == "dashed":
            return [3, 3]
        if style == "dotted":
            return [1, 2]
        return None

    # -- code block / mermaid ------------------------------------------
    def _block_pre(self, node: Node, st: dict) -> None:
        self._apply_margin_top(st)
        code_text = node.text_content()
        if self._is_mermaid(node):
            self._render_mermaid(code_text, st)
        else:
            self._render_code_block(code_text, st)
        self._apply_margin_bottom(st)

    @staticmethod
    def _is_mermaid(pre_node: Node) -> bool:
        for c in pre_node.children:
            if isinstance(c, Node) and c.tag == "code":
                if "mermaid" in c.get("class", ""):
                    return True
        return "mermaid" in pre_node.get("class", "")

    def _render_code_block(self, text: str, st: dict) -> None:
        pad_t, pad_r, pad_b, pad_l = st["padding"]
        border = st["border"][0]
        border_w = border[0] if border else 0.0
        mono = self.fonts.resolve("mono", "normal", "normal")
        size = st["font_size"]
        line_h = size * st["line_height"]
        inner_w = self.content_width - pad_l - pad_r - 2 * border_w
        lines = self._pre_lines(text, mono, size, inner_w)
        total_h = len(lines) * line_h + pad_t + pad_b + 2 * border_w
        asc = mono.ascender * size / mono.units_per_em

        single_page = self.y + total_h <= self.bottom_limit
        if single_page:
            self._ensure_space(total_h)
            top = self.y
            if st["background_color"] is not None:
                self.page.rect(self.left, top, self.content_width, total_h,
                               fill=st["background_color"])
            if border:
                bw, bstyle, bcolor = border
                self.page.rect(self.left, top, self.content_width, total_h,
                               stroke=bcolor, line_width=bw)
            ty = top + pad_t + border_w + asc
            for line in lines:
                self._draw_code_line(line, mono, size, st["color"],
                                     self.left + pad_l + border_w, ty)
                ty += line_h
            self.y += total_h
        else:
            # Render across pages: per-line background, no outer border.
            self._ensure_space(line_h)
            x0 = self.left
            for line in lines:
                if self.y + line_h > self.bottom_limit:
                    self._new_page()
                if st["background_color"] is not None:
                    self.page.rect(x0, self.y, self.content_width, line_h,
                                   fill=st["background_color"])
                self._draw_code_line(line, mono, size, st["color"], x0 + pad_l,
                                     self.y + asc)
                self.y += line_h

    def _draw_code_line(self, line: str, font: Font, size: float, color: tuple,
                        x: float, baseline: float) -> None:
        if not line:
            return
        pdf_font = self.writer.register_font(font, "mono", "normal", "normal")
        gids = pdf_font.encode(line)
        self.page.text(x, baseline, pdf_font, gids, size, color)

    @staticmethod
    def _pre_lines(text: str, font: Font, size: float, max_width: float) -> list[str]:
        out = []
        for raw in text.split("\n"):
            raw = raw.expandtabs(4)
            if raw == "":
                out.append("")
                continue
            if font.width(raw, size) <= max_width:
                out.append(raw)
                continue
            cur = ""
            for ch in raw:
                if cur and font.width(cur + ch, size) > max_width:
                    out.append(cur)
                    cur = ch
                else:
                    cur += ch
            if cur:
                out.append(cur)
        return out

    def _render_mermaid(self, source: str, st: dict) -> None:
        try:
            from . import mermaid as mm
            diagram = mm.build(source, self.content_width, self.fonts)
        except Exception:
            self._render_code_block(source, st)
            return
        scale = 1.0
        if diagram.width > self.content_width:
            scale = self.content_width / diagram.width
        height = diagram.height * scale
        self._ensure_space(height)
        x = self.left + max(0.0, (self.content_width - diagram.width * scale) / 2)
        diagram.draw(self, x, self.y, scale)
        self.y += height

    # -- horizontal rule -----------------------------------------------
    def _block_hr(self, st: dict) -> None:
        self._apply_margin_top(st)
        border = st["border"][0]
        if border:
            bw, bstyle, bcolor = border
            y = self.y + bw / 2
            self.page.line(self.left, y, self.right_limit, y,
                           stroke=bcolor, line_width=bw, dash=self._dash(bstyle))
        self.y += 4.0
        self._apply_margin_bottom(st)

    # -- table ----------------------------------------------------------
    def _block_table(self, node: Node, st: dict) -> None:
        self._apply_margin_top(st)
        rows = self._table_rows(node)
        if not rows:
            self._apply_margin_bottom(st)
            return
        ncols = max(len(cells) for cells, _h in rows)
        avail = self.content_width
        col_min = [0.0] * ncols
        col_max = [0.0] * ncols
        prepared = []
        for cells, is_header in rows:
            row_runs = []
            for ci in range(ncols):
                if ci < len(cells):
                    cst = self.resolver.style_for(cells[ci], st)
                    runs = self._collect_runs(cells[ci], cst)
                    pad_l, pad_r = cst["padding"][3], cst["padding"][1]
                    mn, mx = self._cell_widths(runs)
                    mn += pad_l + pad_r
                    mx += pad_l + pad_r
                    col_min[ci] = max(col_min[ci], mn)
                    col_max[ci] = max(col_max[ci], mx)
                    row_runs.append((runs, cst))
                else:
                    row_runs.append(([], st))
            prepared.append((row_runs, is_header))
        col_widths = self._distribute_widths(col_min, col_max, avail)
        border_spec = self._table_border_spec(prepared)

        row_tops: list[float] = []
        for row_runs, is_header in prepared:
            self._render_table_row(row_runs, is_header, col_widths, row_tops)
        table_bottom = self.y
        self._draw_table_grid(border_spec, row_tops, table_bottom, col_widths)
        self._apply_margin_bottom(st)

    @staticmethod
    def _table_rows(node: Node) -> list:
        rows = []
        def visit(n):
            for c in n.children:
                if not isinstance(c, Node):
                    continue
                if c.tag == "tr":
                    cells = [x for x in c.children
                             if isinstance(x, Node) and x.tag in ("th", "td")]
                    if cells:
                        rows.append((cells, any(x.tag == "th" for x in cells)))
                else:
                    visit(c)
        visit(node)
        return rows

    @staticmethod
    def _cell_widths(runs: list[Run]) -> tuple[float, float]:
        mn = 0.0
        mx = 0.0
        for run in runs:
            f = run.font
            for w in run.text.split():
                mn = max(mn, f.width(w, run.size))
            mx += f.width(run.text, run.size)
        return mn, mx

    @staticmethod
    def _distribute_widths(col_min: list, col_max: list, avail: float) -> list:
        n = len(col_min)
        s_min = sum(col_min)
        s_max = sum(col_max)
        if s_max <= avail:
            widths = list(col_max)
            extra = avail - s_max
            if extra > 0:
                total = s_max or 1.0
                for i in range(n):
                    widths[i] += extra * col_max[i] / total
            return widths
        if s_min >= avail:
            ratio = avail / s_min if s_min > 0 else 1.0
            return [w * ratio for w in col_min]
        remaining = avail - s_min
        weights = [col_max[i] - col_min[i] for i in range(n)]
        total_weight = sum(weights) or 1.0
        return [col_min[i] + remaining * weights[i] / total_weight for i in range(n)]

    @staticmethod
    def _table_border_spec(prepared) -> tuple:
        for row_runs, _h in prepared:
            for _runs, cst in row_runs:
                for b in cst["border"]:
                    if b is not None:
                        return b
        return None

    def _render_table_row(self, row_runs: list, is_header: bool,
                          col_widths: list, row_tops: list) -> None:
        n = len(col_widths)
        lines_per_cell = []
        heights = []
        for ci in range(n):
            runs, cst = row_runs[ci]
            pad_t, pad_r, pad_b, pad_l = cst["padding"]
            cw = max(1.0, col_widths[ci] - pad_l - pad_r)
            lines = self._wrap(runs, cw)
            lines_per_cell.append(lines)
            line_h = 0.0
            for line in lines:
                line_h = max(line_h, self._line_height(line))
            if line_h == 0.0:
                line_h = cst["font_size"] * cst["line_height"]
            heights.append(len(lines) * line_h + pad_t + pad_b)
        row_height = max(heights)
        self._ensure_space(row_height)
        row_top = self.y
        row_tops.append(row_top)
        x = self.left
        for ci in range(n):
            runs, cst = row_runs[ci]
            cw = col_widths[ci]
            pad_t, pad_r, pad_b, pad_l = cst["padding"]
            if cst["background_color"] is not None:
                self.page.rect(x, row_top, cw, row_height, fill=cst["background_color"])
            lines = lines_per_cell[ci]
            ty = row_top + pad_t
            content_w = max(1.0, cw - pad_l - pad_r)
            for line in lines:
                asc = self._line_ascent(line)
                self._draw_line_at(line, cst, x + pad_l, ty + asc, content_w)
                ty += self._line_height(line)
            x += cw
        self.y = row_top + row_height

    def _draw_table_grid(self, spec, row_tops: list, table_bottom: float,
                         col_widths: list) -> None:
        if spec is None:
            return
        bw, bstyle, bcolor = spec
        dash = self._dash(bstyle)
        table_top = row_tops[0]
        x_left = self.left
        x_right = self.left + sum(col_widths)
        # vertical lines at every column boundary.
        x = x_left
        for i in range(len(col_widths) + 1):
            self.page.line(x, table_top, x, table_bottom, stroke=bcolor,
                           line_width=bw, dash=dash)
            if i < len(col_widths):
                x += col_widths[i]
        # horizontal lines: top of every row plus the bottom edge.
        for y in row_tops:
            self.page.line(x_left, y, x_right, y, stroke=bcolor,
                           line_width=bw, dash=dash)
        self.page.line(x_left, table_bottom, x_right, table_bottom, stroke=bcolor,
                       line_width=bw, dash=dash)

    # -- mermaid text helper (used by mermaid.draw) --------------------
    def draw_mermaid_text(self, x: float, y: float, text: str, size: float,
                          family: str = "sans", weight: str = "normal",
                          style: str = "normal", color: tuple = (0, 0, 0),
                          align: str = "left", max_width: float = 0.0) -> float:
        """Draw (possibly multi-line) text for diagram labels; y is the top."""
        font = self.fonts.resolve(family, weight, style)
        pdf_font = self.writer.register_font(font, family, weight, style)
        line_h = size * 1.2
        asc = font.ascender * size / font.units_per_em
        lines = text.split("\n")
        maxw = 0.0
        for line in lines:
            w = font.width(line, size)
            maxw = max(maxw, w)
            if max_width and w > max_width:
                for chunk in self._break_mm(line, font, size, max_width):
                    lx = self._align_x(x, font.width(chunk, size), align, max_width)
                    gids = pdf_font.encode(chunk)
                    self.page.text(lx, y + asc, pdf_font, gids, size, color)
                    y += line_h
            else:
                lx = self._align_x(x, w, align, max_width)
                gids = pdf_font.encode(line)
                self.page.text(lx, y + asc, pdf_font, gids, size, color)
                y += line_h
        return maxw

    @staticmethod
    def _align_x(x: float, w: float, align: str, max_width: float) -> float:
        if align == "center" and max_width:
            return x + (max_width - w) / 2
        if align == "right" and max_width:
            return x + (max_width - w)
        return x

    @staticmethod
    def _break_mm(line: str, font: Font, size: float, max_width: float) -> list:
        chunks = []
        cur = ""
        for ch in line:
            if cur and font.width(cur + ch, size) > max_width:
                chunks.append(cur)
                cur = ch
            else:
                cur += ch
        if cur:
            chunks.append(cur)
        return chunks
