"""High-level Markdown -> PDF conversion."""
from __future__ import annotations

from pathlib import Path

import markdown

from .css import StyleResolver, load_default_css, parse_css, parse_length
from .fonts import FontManager
from .htmltree import parse_html
from .pdfwriter import PDFWriter
from .renderer import Renderer

PAGE_SIZES = {
    "a4": (595.28, 841.89),
    "letter": (612.0, 792.0),
    "legal": (612.0, 1008.0),
    "a5": (419.53, 595.28),
    "a3": (841.89, 1190.55),
}


def convert(md_path: str | Path, pdf_path: str | Path | None = None,
            css_path: str | Path | None = None,
            page_size: str = "a4") -> Path:
    """Convert a Markdown file to PDF.

    ``pdf_path`` defaults to the source path with a ``.pdf`` suffix.
    ``css_path`` defaults to the built-in stylesheet.
    """
    md_path = Path(md_path)
    md_text = md_path.read_text(encoding="utf-8")

    if pdf_path is None:
        pdf_path = md_path.with_suffix(".pdf")
    else:
        pdf_path = Path(pdf_path)

    # CSS: built-in stylesheet first, then optional overrides from a file.
    css_text = load_default_css()
    if css_path is not None:
        css_text += "\n" + Path(css_path).read_text(encoding="utf-8")
    rules, page_info = parse_css(css_text)
    resolver = StyleResolver(rules)

    html = markdown.markdown(
        md_text,
        extensions=["tables", "fenced_code", "sane_lists"],
        output_format="html",
    )
    tree = parse_html("<body>" + html + "</body>")

    width, height = _page_dimensions(page_size, page_info)
    margin = _page_margin(page_info)

    writer = PDFWriter(page_width=width, page_height=height, title=md_path.stem)
    font_manager = FontManager()
    renderer = Renderer(writer, font_manager, resolver, margin=margin)
    renderer.render(tree)
    writer.save(pdf_path)
    return pdf_path


def _page_dimensions(size: str, page_info: dict) -> tuple[float, float]:
    key = page_info.get("size", size).strip().lower()
    return PAGE_SIZES.get(key, PAGE_SIZES["a4"])


def _page_margin(page_info: dict) -> tuple[float, float, float, float]:
    val = page_info.get("margin", "").strip()
    if not val:
        return (56.7, 56.7, 56.7, 56.7)  # ~2 cm
    parts = [parse_length(v, 16.0) for v in val.split()]
    parts = [p for p in parts if p is not None]
    if not parts:
        return (56.7, 56.7, 56.7, 56.7)
    if len(parts) == 1:
        t = r = b = l = parts[0]
    elif len(parts) == 2:
        t = b = parts[0]
        r = l = parts[1]
    elif len(parts) == 3:
        t, r, b = parts[0], parts[1], parts[2]
        l = parts[1]
    else:
        t, r, b, l = parts[:4]
    return (t, r, b, l)
