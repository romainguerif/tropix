"""The translator contract.

Every translator consumes one Clarisse :class:`~tropix.parser.ast.Item`
and writes one or more prims into a target :class:`pxr.Usd.Stage`.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import ClassVar

from pxr import Sdf, Usd

from ..parser.ast import Item, Project

logger = logging.getLogger("tropix.translators")


@dataclass
class TranslationContext:
    """State shared by all translators in a single :func:`build_stage` pass.

    Attributes
    ----------
    stage:
        The target USD stage; translators add prims to it directly.
    project:
        The source Project AST, kept available for cross-references
        (e.g. resolving ``materials "<name>"`` to a material prim path).
    scene_root:
        Path of the top-level ``Xform`` that contains everything. Defaults
        to ``/scene`` to mirror Clarisse's root Context name.
    material_root:
        Path of the scope under which material prims are written.
    deferred_bindings:
        Geometry-to-material bindings collected during geometry translation
        and applied after every prim has been created, so material paths
        are guaranteed to exist when the rel is set.
    """

    stage: Usd.Stage
    project: Project
    scene_root: Sdf.Path = Sdf.Path("/scene")
    material_root: Sdf.Path = Sdf.Path("/scene/mtl")
    deferred_bindings: list[tuple[Sdf.Path, str]] = field(default_factory=list)


class BaseTranslator(ABC):
    """Common base for every item translator.

    Subclasses set :attr:`clarisse_types` to the Clarisse type names they
    handle (e.g. ``("CameraPerspective",)``) and implement :meth:`translate`.
    """

    clarisse_types: ClassVar[tuple[str, ...]] = ()

    def __init__(self, context: TranslationContext) -> None:
        self.context = context

    @abstractmethod
    def translate(self, item: Item) -> Usd.Prim:
        """Translate one Clarisse item to a USD prim. Returns the new prim."""

    @classmethod
    def handles(cls, item: Item) -> bool:
        """True if this translator class accepts the given item."""
        return item.type_name in cls.clarisse_types
