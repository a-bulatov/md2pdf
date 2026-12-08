"""md2pdf — a pure-Python Markdown to PDF converter.

Supports tables and Mermaid diagrams, uses no compiled extensions, no
subprocesses and no network access.
"""
from __future__ import annotations

__version__ = "1.0.0"

from .converter import convert

__all__ = ["convert", "__version__"]
