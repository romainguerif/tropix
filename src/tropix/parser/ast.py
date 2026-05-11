"""AST nodes for the Clarisse .project format.

The format is a typed S-expression-like tree. Every entity is a class instance
identified by a `name` attribute, with typed parameters and optional embedded
children.

Design notes
------------
* References between items are by name (string). Resolution is deferred to the
  linker pass.
* Values are kept as raw Python primitives (str, int, float, bool, list).
* The `<empty>` sentinel maps to ``EMPTY`` so it round-trips losslessly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class _Empty:
    """Sentinel for Clarisse's ``<empty>`` token. Singleton."""

    _instance: "_Empty | None" = None

    def __new__(cls) -> "_Empty":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "<empty>"

    def __bool__(self) -> bool:
        return False


EMPTY = _Empty()


@dataclass
class Item:
    """A typed Clarisse item, e.g. ``GeometryPolybox { name "polybox" ... }``.

    Attributes
    ----------
    type_name:
        The Clarisse class name (e.g. ``MaterialPhysicalAutodeskStandardSurface``).
    name:
        The ``name "..."`` attribute, or None for anonymous nested blocks.
    attributes:
        Flat dict of attribute name -> value. Values can be scalars, lists,
        nested AttributeBlock, or Item lists (for ``embedded_objects``).
    metadata:
        Hash-prefixed lines such as ``#version 0.96`` parsed as a dict.
    """

    type_name: str
    name: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AttributeBlock:
    """A nested ``{ ... }`` block that is not a typed Item.

    Used for compound attributes like ``color { value 1 1 1 texture "ibl_tx" }``
    or ``units { units_file "..." time "frame" ... }``.
    """

    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class Context:
    """A Clarisse Context block, e.g. ``Context "scene" { ... }``.

    Contexts are the hierarchical containers. They map naturally to USD Xforms.
    """

    name: str
    items: list[Item] = field(default_factory=list)
    sub_contexts: list["Context"] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Project:
    """Top-level result of parsing a .project file."""

    serial_version: str | None = None
    clarisse_version: str | None = None
    project_version: str | None = None
    contexts: list[Context] = field(default_factory=list)
    preferences: AttributeBlock | None = None

    def root_context(self) -> Context | None:
        """Return the first top-level context, typically ``"scene"``."""
        return self.contexts[0] if self.contexts else None

    def iter_items(self) -> list[Item]:
        """Flatten all items across all contexts (non-recursive into embedded)."""
        result: list[Item] = []
        stack: list[Context] = list(self.contexts)
        while stack:
            ctx = stack.pop()
            result.extend(ctx.items)
            stack.extend(ctx.sub_contexts)
        return result

    def find_item(self, name: str) -> Item | None:
        """Find an item by its ``name`` attribute, searching all contexts."""
        for item in self.iter_items():
            if item.name == name:
                return item
        return None
