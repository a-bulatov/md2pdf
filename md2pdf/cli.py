"""Command-line interface for md2pdf."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .converter import convert


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="md2pdf",
        description="Convert a Markdown file to PDF (supports tables and Mermaid).",
    )
    parser.add_argument("input", metavar="INPUT.md",
                        help="path to the source Markdown file (required)")
    parser.add_argument("-o", "--output", metavar="OUTPUT.pdf",
                        help="path for the generated PDF "
                             "(default: same as input, with .pdf extension)")
    parser.add_argument("--css", metavar="STYLE.css",
                        help="path to a CSS stylesheet used to style the output "
                             "(default: built-in stylesheet)")
    parser.add_argument("--page-size", metavar="SIZE", default="a4",
                        help="page size: a4, letter, legal, a5, a3 (default: a4)")
    parser.add_argument("--version", action="version",
                        version="md2pdf %s" % __version__)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not Path(args.input).is_file():
        parser.error("input file does not exist: %s" % args.input)
    if args.css is not None and not Path(args.css).is_file():
        parser.error("CSS file does not exist: %s" % args.css)

    try:
        out = convert(args.input, args.output, args.css, args.page_size)
    except Exception as exc:  # noqa: BLE001 - surface a clean message
        print("error: %s" % exc, file=sys.stderr)
        return 1

    print("wrote %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
