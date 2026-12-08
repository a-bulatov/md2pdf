"""A minimal, pure-Python PDF writer.

Produces PDF 1.4 documents with embedded TrueType fonts (as CIDFontType2 /
Identity-H, so arbitrary Unicode such as Cyrillic is supported).  Everything is
generated from scratch: no compiled extensions, no subprocesses, no network.

Coordinate convention used by :class:`Page` and the renderer: the *top-left*
origin, with ``y`` growing downwards.  ``Page`` converts to PDF's bottom-left
origin internally.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .fonts import Font

Color = Optional[tuple[int, int, int]]


def _f(x: float) -> str:
    """Compact float formatting for content streams."""
    s = "%.3f" % x
    s = s.rstrip("0").rstrip(".")
    if s in ("", "-", "-0"):
        return "0"
    return s


def _pdf_string(s: str) -> str:
    """Escape and wrap a literal PDF string."""
    out = []
    for ch in s:
        b = ch.encode("utf-8")
        # For robustness with PDF 1.4 viewers, keep it simple and safe.
        if ch in "\\()":
            out.append("\\" + ch)
        elif ord(ch) < 32 or ord(ch) > 126:
            out.append("\\%03o" % ord(ch))
        else:
            out.append(ch)
    return "(" + "".join(out) + ")"


class PDFFont:
    """A registered, embeddable font with a PDF resource name."""

    def __init__(self, font: Font, name: str) -> None:
        self.font = font
        self.name = name  # e.g. "/F1"
        self.used: dict[int, int] = {}  # glyph id -> width in glyph space

    def encode(self, text: str) -> list[int]:
        gids: list[int] = []
        cmap = self.font.cmap
        for ch in text:
            gid = cmap.get(ord(ch), 0)
            gids.append(gid)
            self.used.setdefault(gid, self._glyph_space_width(gid))
        return gids

    def _glyph_space_width(self, gid: int) -> int:
        return round(self.font.advances.get(gid, 0) * 1000 / self.font.units_per_em)

    def text_width(self, gids: list[int], size: float) -> float:
        return sum(self.font.glyph_width(g, size) for g in gids)


@dataclass
class Page:
    """A single page: collects drawing commands and serializes them."""

    writer: "PDFWriter"
    width: float
    height: float
    fonts: dict[str, PDFFont] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._stream = bytearray()

    # -- low-level state ------------------------------------------------
    def set_fill(self, color: Color) -> None:
        if color is None:
            return
        r, g, b = color
        self._stream += b"%.3f %.3f %.3f rg\n" % (r / 255, g / 255, b / 255)

    def set_stroke(self, color: Color) -> None:
        if color is None:
            return
        r, g, b = color
        self._stream += b"%.3f %.3f %.3f RG\n" % (r / 255, g / 255, b / 255)

    def set_line_width(self, w: float) -> None:
        self._stream += b"%s w\n" % _f(w).encode()

    def set_dash(self, pattern: Optional[list[float]] = None) -> None:
        if pattern:
            self._stream += b"[%s] 0 d\n" % b" ".join(_f(p).encode() for p in pattern)
        else:
            self._stream += b"[] 0 d\n"

    # -- geometry -------------------------------------------------------
    def rect(self, x: float, y: float, w: float, h: float,
             fill: Color = None, stroke: Color = None, line_width: float = 0.6) -> None:
        """Rectangle with top-left corner (x, y)."""
        self._stream += b"%s %s %s %s re\n" % (
            _f(x).encode(), _f(self.height - y - h).encode(),
            _f(w).encode(), _f(h).encode(),
        )
        self._paint(fill, stroke, line_width)

    def rounded_rect(self, x: float, y: float, w: float, h: float, r: float,
                     fill: Color = None, stroke: Color = None, line_width: float = 0.6) -> None:
        r = min(r, w / 2, h / 2)
        x0, y0 = x, y
        x1, y1 = x + w, y + h
        pt = self.height - y0   # top edge (PDF y)
        pb = self.height - y1   # bottom edge (PDF y)
        k = 0.5522847498 * r
        s = self._stream
        s += b"%s %s m\n" % (_f(x0 + r).encode(), _f(pt).encode())
        s += b"%s %s l\n" % (_f(x1 - r).encode(), _f(pt).encode())
        s += b"%s %s %s %s %s %s c\n" % (
            _f(x1 - r + k).encode(), _f(pt).encode(),
            _f(x1).encode(), _f(pt - r + k).encode(),
            _f(x1).encode(), _f(pt - r).encode())
        s += b"%s %s l\n" % (_f(x1).encode(), _f(pb + r).encode())
        s += b"%s %s %s %s %s %s c\n" % (
            _f(x1).encode(), _f(pb + r - k).encode(),
            _f(x1 - r + k).encode(), _f(pb).encode(),
            _f(x1 - r).encode(), _f(pb).encode())
        s += b"%s %s l\n" % (_f(x0 + r).encode(), _f(pb).encode())
        s += b"%s %s %s %s %s %s c\n" % (
            _f(x0 + r - k).encode(), _f(pb).encode(),
            _f(x0).encode(), _f(pb - r + k).encode(),
            _f(x0).encode(), _f(pb - r).encode())
        s += b"%s %s l\n" % (_f(x0).encode(), _f(pt + r).encode())
        s += b"%s %s %s %s %s %s c\n" % (
            _f(x0).encode(), _f(pt + r - k).encode(),
            _f(x0 + r - k).encode(), _f(pt).encode(),
            _f(x0 + r).encode(), _f(pt).encode())
        s += b"h\n"
        self._paint(fill, stroke, line_width)

    def line(self, x1: float, y1: float, x2: float, y2: float,
             stroke: Color = None, line_width: float = 0.6, dash: Optional[list[float]] = None) -> None:
        if dash:
            self.set_dash(dash)
        self.set_line_width(line_width)
        self.set_stroke(stroke)
        self._stream += b"%s %s m %s %s l S\n" % (
            _f(x1).encode(), _f(self.height - y1).encode(),
            _f(x2).encode(), _f(self.height - y2).encode(),
        )
        if dash:
            self.set_dash(None)

    def polyline(self, points: list[tuple[float, float]], stroke: Color = None,
                 line_width: float = 0.6, close: bool = False, dash: Optional[list[float]] = None) -> None:
        if not points:
            return
        if dash:
            self.set_dash(dash)
        self.set_line_width(line_width)
        self.set_stroke(stroke)
        px, py = points[0]
        self._stream += b"%s %s m\n" % (_f(px).encode(), _f(self.height - py).encode())
        for px, py in points[1:]:
            self._stream += b"%s %s l\n" % (_f(px).encode(), _f(self.height - py).encode())
        self._stream += b"h\n" if close else b""
        self._stream += b"S\n"
        if dash:
            self.set_dash(None)

    def polygon(self, points: list[tuple[float, float]], fill: Color = None,
                stroke: Color = None, line_width: float = 0.6) -> None:
        if not points:
            return
        self.set_line_width(line_width)
        px, py = points[0]
        self._stream += b"%s %s m\n" % (_f(px).encode(), _f(self.height - py).encode())
        for px, py in points[1:]:
            self._stream += b"%s %s l\n" % (_f(px).encode(), _f(self.height - py).encode())
        self._stream += b"h\n"
        self._paint(fill, stroke, line_width)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float,
                fill: Color = None, stroke: Color = None, line_width: float = 0.6) -> None:
        """Ellipse centered at (cx, cy) — y is top-left coordinate."""
        cy_pdf = self.height - cy
        k = 0.5522847498
        self.set_line_width(line_width)
        self._stream += b"%s %s m\n" % (_f(cx + rx).encode(), _f(cy_pdf).encode())
        self._stream += b"%s %s %s %s %s %s c\n" % (
            _f(cx + rx).encode(), _f(cy_pdf + k * ry).encode(),
            _f(cx + k * rx).encode(), _f(cy_pdf + ry).encode(),
            _f(cx).encode(), _f(cy_pdf + ry).encode(),
        )
        self._stream += b"%s %s %s %s %s %s c\n" % (
            _f(cx - k * rx).encode(), _f(cy_pdf + ry).encode(),
            _f(cx - rx).encode(), _f(cy_pdf + k * ry).encode(),
            _f(cx - rx).encode(), _f(cy_pdf).encode(),
        )
        self._stream += b"%s %s %s %s %s %s c\n" % (
            _f(cx - rx).encode(), _f(cy_pdf - k * ry).encode(),
            _f(cx - k * rx).encode(), _f(cy_pdf - ry).encode(),
            _f(cx).encode(), _f(cy_pdf - ry).encode(),
        )
        self._stream += b"%s %s %s %s %s %s c\n" % (
            _f(cx + k * rx).encode(), _f(cy_pdf - ry).encode(),
            _f(cx + rx).encode(), _f(cy_pdf - k * ry).encode(),
            _f(cx + rx).encode(), _f(cy_pdf).encode(),
        )
        self._paint(fill, stroke, line_width)

    def arc(self, cx: float, cy: float, rx: float, ry: float,
            start_deg: float, end_deg: float, fill: Color = None,
            stroke: Color = None, line_width: float = 0.6) -> None:
        """Circular/elliptical arc from start_deg to end_deg (degrees, CCW in
        screen space).  Approximation via cubic Bezier segments."""
        import math
        cy_pdf = self.height - cy
        self.set_line_width(line_width)
        start = math.radians(start_deg)
        end = math.radians(end_deg)
        if end <= start:
            end += 2 * math.pi
        sweep = end - start
        segments = max(1, int(math.ceil(sweep / (math.pi / 2))))
        seg = sweep / segments
        def pt(a):
            return (cx + rx * math.cos(a), cy_pdf - ry * math.sin(a))
        x0, y0 = pt(start)
        self._stream += b"%s %s m\n" % (_f(x0).encode(), _f(y0).encode())
        for i in range(segments):
            a0 = start + i * seg
            a1 = a0 + seg
            # control points for a quarter-ish arc
            k = 4 / 3 * math.tan(seg / 4)
            p0 = pt(a0)
            p3 = pt(a1)
            c1x = p0[0] - k * rx * math.sin(a0)
            c1y = p0[1] - k * ry * math.cos(a0)
            c2x = p3[0] + k * rx * math.sin(a1)
            c2y = p3[1] + k * ry * math.cos(a1)
            self._stream += b"%s %s %s %s %s %s c\n" % (
                _f(c1x).encode(), _f(c1y).encode(),
                _f(c2x).encode(), _f(c2y).encode(),
                _f(p3[0]).encode(), _f(p3[1]).encode(),
            )
        self._paint(fill, stroke, line_width)

    # -- text -----------------------------------------------------------
    def text(self, x: float, y: float, pdf_font: PDFFont, gids: list[int],
             size: float, color: Color, strike: bool = False,
             underline: bool = False, underline_color: Color = None) -> float:
        """Draw a text run; ``y`` is the baseline (top-left coordinate).
        Returns the rendered width in points."""
        if not gids:
            return 0.0
        hexs = "".join("%04x" % g for g in gids)
        self._stream += b"BT\n/%s %s Tf\n" % (
            pdf_font.name[1:].encode(), _f(size).encode())
        self.set_fill(color)
        self._stream += b"1 0 0 1 %s %s Tm\n" % (_f(x).encode(), _f(self.height - y).encode())
        self._stream += b"<%s> Tj\nET\n" % hexs.encode()
        width = pdf_font.text_width(gids, size)
        if strike:
            sy = y - size * 0.32
            self.line(x, sy, x + width, sy, stroke=color, line_width=size * 0.05)
        if underline:
            uy = y + self._descent(pdf_font, size) * 0.9
            self.line(x, uy, x + width, uy,
                      stroke=underline_color or color, line_width=size * 0.05)
        return width

    @staticmethod
    def _descent(pdf_font: PDFFont, size: float) -> float:
        f = pdf_font.font
        return f.descender * size / f.units_per_em

    # -- helpers --------------------------------------------------------
    def _paint(self, fill: Color, stroke: Color, line_width: float) -> None:
        if fill is not None and stroke is not None:
            self.set_fill(fill)
            self.set_stroke(stroke)
            self.set_line_width(line_width)
            self._stream += b"B\n"
        elif fill is not None:
            self.set_fill(fill)
            self._stream += b"f\n"
        elif stroke is not None:
            self.set_stroke(stroke)
            self.set_line_width(line_width)
            self._stream += b"S\n"

    def content_bytes(self) -> bytes:
        return bytes(self._stream)


class PDFWriter:
    """Accumulates pages and fonts, then serializes a PDF file."""

    def __init__(self, page_width: float = 595.28, page_height: float = 841.89,
                 title: str = "") -> None:
        self.page_width = page_width
        self.page_height = page_height
        self.title = title
        self._pages: list[Page] = []
        self._fonts: dict[str, PDFFont] = {}  # key -> PDFFont
        self._font_counter = 0

    def register_font(self, font: Font, family: str, weight: str, style: str) -> PDFFont:
        key = (family, weight, style)
        if key not in self._fonts:
            self._font_counter += 1
            self._fonts[key] = PDFFont(font, "/F%d" % self._font_counter)
        return self._fonts[key]

    def new_page(self) -> Page:
        page = Page(self, self.page_width, self.page_height)
        self._pages.append(page)
        return page

    # -- serialization --------------------------------------------------
    def save(self, path) -> None:
        objects: list[bytes] = []

        def add(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        # 1. Font objects.
        font_refs: dict[str, int] = {}
        for key, pdf_font in self._fonts.items():
            font_refs[key] = self._build_font_objects(pdf_font, add)

        # 2. Reserve the Pages node, then create pages (they reference it).
        pages_num = add(b"")
        self._pages_node_num = pages_num
        page_refs = [self._build_page_objects(p, font_refs, add) for p in self._pages]
        pages_kids = b" ".join(b"%d 0 R" % n for n in page_refs)
        objects[pages_num - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
            pages_kids, len(page_refs))

        # 3. Catalog and Info.
        catalog_num = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_num)
        info_num = add(b"<< /Producer %s /Creator %s /Title %s >>" % (
            _pdf_string("md2pdf").encode(),
            _pdf_string("md2pdf").encode(),
            _pdf_string(self.title).encode(),
        ))

        self._write_file(path, objects, catalog_num, info_num)

    def _build_font_objects(self, pf: PDFFont, add) -> int:
        font = pf.font
        scale = 1000.0 / font.units_per_em

        # FontFile2 stream (the raw sfnt bytes).
        file2_num = add(b"<< /Length1 %d /Length %d >>\nstream\n%s\nendstream" % (
            len(font.raw), len(font.raw), font.raw))

        head = None
        italic_angle = 0.0
        cap_height = font.ascender
        try:
            from fontTools.ttLib import TTFont
            tt = TTFont(font.path)
            head = tt["head"]
            if "post" in tt:
                italic_angle = float(getattr(tt["post"], "italicAngle", 0.0))
            if "OS/2" in tt and tt["OS/2"].sCapHeight:
                cap_height = tt["OS/2"].sCapHeight
            tt.close()
        except Exception:
            head = None

        if head is not None:
            bbox = [head.xMin * scale, head.yMin * scale,
                    head.xMax * scale, head.yMax * scale]
        else:
            bbox = [0, -200, 1000, 1000]

        ps_name = font.path.stem.replace(" ", "")
        flags = 32  # non-symbolic
        if font.style == "italic":
            flags |= 64  # italic
        if font.family == "mono":
            flags |= 1  # fixed pitch

        ascent = round(font.ascender * scale)
        descent = round(font.descender * scale)
        cap_height = round(cap_height * scale)

        fd_num = add(b"<< /Type /FontDescriptor /FontName /%s /Flags %d "
                     b"/FontBBox [%s %s %s %s] /ItalicAngle %s "
                     b"/Ascent %d /Descent %d /CapHeight %d /StemV 80 "
                     b"/FontFile2 %d 0 R >>" % (
                         ps_name.encode(), flags,
                         _f(bbox[0]).encode(), _f(bbox[1]).encode(),
                         _f(bbox[2]).encode(), _f(bbox[3]).encode(),
                         _f(italic_angle).encode(),
                         ascent, descent, cap_height, file2_num))

        # /W array from used glyphs.
        w = self._build_w_array(pf)
        cid_num = add(b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /%s "
                      b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
                      b"/FontDescriptor %d 0 R /CIDToGIDMap /Identity /DW 1000 /W [%s] >>" % (
                          ps_name.encode(), fd_num, w.encode()))

        tounicode_num = add(b"<< /Length %d >>\nstream\n%s\nendstream" % (
            len(self._tounicode(pf)), self._tounicode(pf)))

        type0_num = add(b"<< /Type /Font /Subtype /Type0 /BaseFont /%s "
                        b"/Encoding /Identity-H /DescendantFonts [%d 0 R] "
                        b"/ToUnicode %d 0 R >>" % (
                            ps_name.encode(), cid_num, tounicode_num))
        return type0_num

    def _build_w_array(self, pf: PDFFont) -> str:
        items = sorted(pf.used.items())
        parts: list[str] = []
        i = 0
        while i < len(items):
            gid, width = items[i]
            j = i
            while j + 1 < len(items) and items[j + 1][0] == items[j][0] + 1 \
                    and items[j + 1][1] == width:
                j += 1
            if j > i:
                parts.append("%d %d %d" % (gid, items[j][0], width))
            else:
                parts.append("%d [%d]" % (gid, width))
            i = j + 1
        return " ".join(parts)

    def _tounicode(self, pf: PDFFont) -> bytes:
        reverse = pf.font.reverse
        entries = []
        for gid in sorted(pf.used):
            cp = reverse.get(gid)
            if cp is None:
                continue
            dst = self._utf16_hex(cp)
            entries.append("<%04x> <%s>" % (gid, dst))
        body = ("/CIDInit /ProcSet findresource begin\n"
                "12 dict begin\n"
                "begincmap\n"
                "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
                "/CMapName /Adobe-Identity-UCS def\n"
                "/CMapType 2 def\n"
                "1 begincodespacerange\n"
                "<0000> <FFFF>\n"
                "endcodespacerange\n"
                "%d beginbfchar\n%s\nendbfchar\n"
                "endcmap\n"
                "CMapName currentdict /CMap defineresource pop\n"
                "end\nend\n" % (len(entries), "\n".join(entries)))
        return body.encode("ascii")

    @staticmethod
    def _utf16_hex(cp: int) -> str:
        if cp < 0x10000:
            return "%04x" % cp
        v = cp - 0x10000
        hi = 0xD800 + (v >> 10)
        lo = 0xDC00 + (v & 0x3FF)
        return "%04x%04x" % (hi, lo)

    def _build_page_objects(self, page: Page, font_refs: dict, add) -> int:
        content = page.content_bytes()
        import zlib
        compressed = zlib.compress(content)
        content_num = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream"
                          % (len(compressed), compressed))
        font_res = b" ".join(b"/%s %d 0 R" % (pf.name[1:].encode(), font_refs[k])
                             for k, pf in self._fonts.items())
        page_num = add(b"<< /Type /Page /Parent %d 0 R "
                       b"/MediaBox [0 0 %s %s] /Resources << /Font << %s >> >> "
                       b"/Contents %d 0 R >>" % (
                           self._pages_node_num, _f(page.width).encode(),
                           _f(page.height).encode(), font_res, content_num))
        return page_num

    def _write_file(self, path, objects: list[bytes], catalog_num: int, info_num: int) -> None:
        out = bytearray()
        out += b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
        offsets: list[int] = []
        for i, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % i
            out += body
            out += b"\nendobj\n"
        xref_pos = len(out)
        count = len(objects) + 1
        out += b"xref\n0 %d\n" % count
        out += b"0000000000 65535 f \n"
        for off in offsets:
            out += b"%010d 00000 n \n" % off
        out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\n" % (
            count, catalog_num, info_num)
        out += b"startxref\n%d\n%%%%EOF\n" % xref_pos
        with open(path, "wb") as fh:
            fh.write(out)
