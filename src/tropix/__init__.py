"""Tropix — convert Clarisse iFX ``.project`` files to USD.

Public API
----------
``parse(source: str) -> Project``
    Parse a .project file content into the AST.

``parse_file(path: str | Path) -> Project``
    Convenience wrapper for ``parse(open(path).read())``.
"""

from __future__ import annotations

from pathlib import Path

from .parser.ast import EMPTY, AttributeBlock, Context, Item, Project
from .parser.parser import ParserError, parse

__all__ = [
    "EMPTY",
    "AttributeBlock",
    "Context",
    "Item",
    "Project",
    "ParserError",
    "parse",
    "parse_file",
]

__version__ = "0.1.0"


def parse_file(path: str | Path) -> Project:
    """Read a ``.project`` file from disk and return the parsed AST."""
    text = Path(path).read_text(encoding="utf-8")
    return parse(text)
