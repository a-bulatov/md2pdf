"""Pure-Python font handling.

Loads bundled TrueType fonts with ``fontTools`` (pure Python, no C extensions)
and exposes the metrics the layout engine needs: glyph ids, advance widths,
and vertical metrics.

The bundled fonts are the Liberation family (Sans + Mono), redistributed under
the SIL Open Font License 1.1 (see ``fonts/LICENSE.txt``).  They cover Latin,
Cyrillic and Greek, so the converter renders non-ASCII text out of the box.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fontTools.ttLib import TTFont

FONT_DIR = Path(__file__).resolve().parent / "fonts"

# family -> (weight, style) -> file name
_FAMILY_FILES: dict[str, dict[tuple[str, str], str]] = {
    "sans": {
        ("normal", "normal"): "LiberationSans-Regular.ttf",
        ("bold", "normal"): "LiberationSans-Bold.ttf",
        ("normal", "italic"): "LiberationSans-Italic.ttf",
        ("bold", "italic"): "LiberationSans-BoldItalic.ttf",
    },
    "mono": {
        ("normal", "normal"): "LiberationMono-Regular.ttf",
        ("bold", "normal"): "LiberationMono-Bold.ttf",
        ("normal", "italic"): "LiberationMono-Italic.ttf",
        ("bold", "italic"): "LiberationMono-BoldItalic.ttf",
    },
}

# "serif" is not bundled; it transparently falls back to "sans".


@dataclass
class Font:
    """A loaded TrueType font with precomputed metrics."""

    family: str
    weight: str
    style: str
    path: Path
    raw: bytes
    units_per_em: int
    ascender: int
    descender: int
    line_gap: int
    cmap: dict[int, int]      # unicode code point -> glyph id
    reverse: dict[int, int]   # glyph id -> code point (best effort)
    advances: dict[int, int]  # glyph id -> advance width in font units
    notdef: int = 0

    # -- metrics ---------------------------------------------------------
    def width(self, text: str, size: float) -> float:
        """Width in points of ``text`` rendered at ``size`` pt."""
        scale = size / self.units_per_em
        total = 0
        for ch in text:
            total += self.advances.get(self.cmap.get(ord(ch), self.notdef), 0)
        return total * scale

    def glyph_width(self, gid: int, size: float) -> float:
        return self.advances.get(gid, 0) * (size / self.units_per_em)

    def line_height(self) -> float:
        """Natural line height as a multiple of the em (i.e. of font size)."""
        return (self.ascender - self.descender + self.line_gap) / self.units_per_em


class FontManager:
    """Resolves logical (family, weight, style) triples to :class:`Font`.

    Fonts are loaded lazily and cached.  ``serif`` falls back to ``sans``.
    """

    def __init__(self) -> None:
        self._cache: dict[tuple[str, str, str], Font] = {}

    def resolve(self, family: str, weight: str, style: str) -> Font:
        family = family if family in ("sans", "mono") else "sans"
        weight = "bold" if weight == "bold" else "normal"
        style = "italic" if style == "italic" else "normal"
        key = (family, weight, style)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        font = self._load(family, weight, style)
        self._cache[key] = font
        return font

    def _load(self, family: str, weight: str, style: str) -> Font:
        try:
            name = _FAMILY_FILES[family][(weight, style)]
        except KeyError:
            # Any missing variant falls back to regular of the same family.
            name = _FAMILY_FILES[family][("normal", "normal")]
        path = FONT_DIR / name
        raw = path.read_bytes()
        tt = TTFont(path)

        units = tt["head"].unitsPerEm
        hhea = tt["hhea"]
        best = tt.getBestCmap() or {}

        # code point -> glyph id
        cmap: dict[int, int] = {}
        reverse: dict[int, int] = {}
        for cp, glyph_name in best.items():
            gid = tt.getGlyphID(glyph_name)
            cmap[cp] = gid
            reverse.setdefault(gid, cp)

        metrics = tt["hmtx"].metrics
        advances: dict[int, int] = {}
        notdef_advance = 0
        for glyph_name, (advance, _lsb) in metrics.items():
            gid = tt.getGlyphID(glyph_name)
            advances[gid] = advance
            if glyph_name == ".notdef":
                notdef_advance = advance

        tt.close()

        return Font(
            family=family,
            weight=weight,
            style=style,
            path=path,
            raw=raw,
            units_per_em=units,
            ascender=hhea.ascent,
            descender=hhea.descent,
            line_gap=hhea.lineGap,
            cmap=cmap,
            reverse=reverse,
            advances=advances,
            notdef=advances.get(0, notdef_advance),
        )
