"""Parser for the Clarisse iFX ``.project`` text format."""

from .ast import EMPTY, AttributeBlock, Context, Item, Project
from .parser import ParserError, parse

__all__ = [
    "EMPTY",
    "AttributeBlock",
    "Context",
    "Item",
    "Project",
    "ParserError",
    "parse",
]
