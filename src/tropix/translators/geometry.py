"""``GeometryPolybox`` / ``GeometryPolygrid`` -> ``UsdGeomMesh``.

The original Clarisse primitives carry no explicit mesh data — Clarisse
tessellates them at evaluation time. Tropix emits a minimal canonical
base mesh and lets the renderer subdivide when ``catmullClark`` is set.

Material bindings are **deferred**: the geometry translator queues a
``(prim_path, material_name)`` pair on the :class:`TranslationContext`,
and :func:`apply_deferred_bindings` resolves them once every prim is in
place. This avoids relying on translation order.
"""

from __future__ import annotations

import logging
from typing import ClassVar

from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, Vt

from ..parser.ast import Item
from ._utils import coerce_yes_no, sanitize_vec3
from .base import BaseTranslator, TranslationContext

logger = logging.getLogger("tropix.translators.geometry")

#: Clarisse sentinel meaning "use the renderer's default material". We do
#: not synthesize a stand-in material — bindings against this value are
#: dropped with a warning.
_DEFAULT_MATERIAL_SENTINEL = "default://material"


# ------------------------------------------------------------------------ shared


def _apply_xform(prim: Usd.Prim, item: Item) -> None:
    """Apply translate / rotateXYZ / scale ops in that fixed order."""
    attrs = item.attributes
    xformable = UsdGeom.Xformable(prim)

    if "translate" in attrs:
        t = sanitize_vec3(attrs["translate"])
        xformable.AddTranslateOp().Set(Gf.Vec3d(*t))
    if "rotate" in attrs:
        r = sanitize_vec3(attrs["rotate"])
        xformable.AddRotateXYZOp().Set(Gf.Vec3f(*r))
    if "scale" in attrs:
        s = sanitize_vec3(attrs["scale"])
        xformable.AddScaleOp().Set(Gf.Vec3f(*s))


def _apply_visibility(prim: Usd.Prim, item: Item) -> None:
    visibles = item.attributes.get("visibles")
    if visibles is None:
        return
    visible = coerce_yes_no(visibles)
    if not visible:
        UsdGeom.Imageable(prim).GetVisibilityAttr().Set(UsdGeom.Tokens.invisible)
    # else: leave attribute unset (USD default == inherited).


def _queue_material_binding(ctx: TranslationContext, prim_path: Sdf.Path, item: Item) -> None:
    mat_ref = item.attributes.get("materials")
    if not mat_ref:
        return
    if not isinstance(mat_ref, str):
        logger.warning(
            "%s: 'materials' is not a string (%r); skipping binding",
            item.name,
            mat_ref,
        )
        return
    if mat_ref == _DEFAULT_MATERIAL_SENTINEL:
        logger.warning(
            "%s: 'materials \"%s\"' is a Clarisse default sentinel; no USD binding emitted",
            item.name,
            mat_ref,
        )
        return
    ctx.deferred_bindings.append((prim_path, mat_ref))


def apply_deferred_bindings(ctx: TranslationContext) -> None:
    """Resolve every queued (geometry, material name) pair into a USD rel."""
    for prim_path, mat_name in ctx.deferred_bindings:
        mat_path = ctx.material_root.AppendChild(mat_name)
        prim = ctx.stage.GetPrimAtPath(prim_path)
        if not prim.IsValid():
            logger.warning("deferred binding skipped: prim %s missing", prim_path)
            continue
        mat_prim = ctx.stage.GetPrimAtPath(mat_path)
        if not mat_prim.IsValid():
            logger.warning(
                "deferred binding for %s skipped: material %s missing",
                prim_path,
                mat_path,
            )
            continue
        UsdShade.MaterialBindingAPI(prim).Bind(UsdShade.Material(mat_prim))
    ctx.deferred_bindings.clear()


# ------------------------------------------------------------------------ polybox

# Unit cube, centred at origin, edge length 1. CCW winding when viewed
# from outside so face normals point outward after subdivision.
_CUBE_POINTS: tuple[tuple[float, float, float], ...] = (
    (-0.5, -0.5, -0.5),  # 0
    ( 0.5, -0.5, -0.5),  # 1
    ( 0.5, -0.5,  0.5),  # 2
    (-0.5, -0.5,  0.5),  # 3
    (-0.5,  0.5, -0.5),  # 4
    ( 0.5,  0.5, -0.5),  # 5
    ( 0.5,  0.5,  0.5),  # 6
    (-0.5,  0.5,  0.5),  # 7
)
_CUBE_FACE_INDICES: tuple[int, ...] = (
    1, 2, 6, 5,   # +X
    3, 0, 4, 7,   # -X
    4, 5, 6, 7,   # +Y
    0, 3, 2, 1,   # -Y
    2, 3, 7, 6,   # +Z
    0, 1, 5, 4,   # -Z
)
# Standard 6-face unwrap: each face occupies [0,1]^2 in its own UV island.
# Four corners per face match the CCW vertex order of _CUBE_FACE_INDICES.
_CUBE_FACE_UV: tuple[tuple[float, float], ...] = (
    (0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0),
) * 6


class GeometryPolyboxTranslator(BaseTranslator):
    clarisse_types: ClassVar[tuple[str, ...]] = ("GeometryPolybox",)

    def translate(self, item: Item) -> Usd.Prim:
        if item.name is None:
            raise ValueError("polybox item must have a name")
        path = self.context.scene_root.AppendChild(item.name)
        mesh = UsdGeom.Mesh.Define(self.context.stage, path)
        prim = mesh.GetPrim()

        mesh.GetPointsAttr().Set(Vt.Vec3fArray([Gf.Vec3f(*p) for p in _CUBE_POINTS]))
        mesh.GetFaceVertexCountsAttr().Set(Vt.IntArray([4] * 6))
        mesh.GetFaceVertexIndicesAttr().Set(Vt.IntArray(list(_CUBE_FACE_INDICES)))
        mesh.GetExtentAttr().Set(
            Vt.Vec3fArray([Gf.Vec3f(-0.5, -0.5, -0.5), Gf.Vec3f(0.5, 0.5, 0.5)])
        )

        subdiv = (
            UsdGeom.Tokens.catmullClark
            if coerce_yes_no(item.attributes.get("enable_subdivision_surface", "no"))
            else UsdGeom.Tokens.none
        )
        mesh.GetSubdivisionSchemeAttr().Set(subdiv)

        _write_st_primvar(prim, _CUBE_FACE_UV, item)
        _apply_xform(prim, item)
        _apply_visibility(prim, item)
        _queue_material_binding(self.context, path, item)
        return prim


# ------------------------------------------------------------------------ polygrid

_DEFAULT_POLYGRID_DIVISIONS = 2


def _polygrid_mesh_data(
    divisions_x: int, divisions_y: int
) -> tuple[
    list[tuple[float, float, float]],
    list[int],
    list[int],
    list[tuple[float, float]],
]:
    """Build a unit XZ plane subdivided into ``divisions_x * divisions_y`` quads.

    The plane spans ``[-0.5, 0.5]`` along X and Z and lies at ``y = 0``.
    Returns (points, face_counts, face_indices, face_varying_uvs).
    """
    nx = divisions_x + 1
    ny = divisions_y + 1
    points: list[tuple[float, float, float]] = []
    for j in range(ny):
        z = -0.5 + j / divisions_y
        for i in range(nx):
            x = -0.5 + i / divisions_x
            points.append((x, 0.0, z))

    face_indices: list[int] = []
    face_counts: list[int] = []
    face_uvs: list[tuple[float, float]] = []
    for j in range(divisions_y):
        for i in range(divisions_x):
            v00 = j * nx + i
            v10 = v00 + 1
            v01 = v00 + nx
            v11 = v01 + 1
            face_indices += [v00, v10, v11, v01]
            face_counts.append(4)
            u0, u1 = i / divisions_x, (i + 1) / divisions_x
            t0, t1 = j / divisions_y, (j + 1) / divisions_y
            face_uvs += [(u0, t0), (u1, t0), (u1, t1), (u0, t1)]
    return points, face_counts, face_indices, face_uvs


class GeometryPolygridTranslator(BaseTranslator):
    clarisse_types: ClassVar[tuple[str, ...]] = ("GeometryPolygrid",)

    def translate(self, item: Item) -> Usd.Prim:
        if item.name is None:
            raise ValueError("polygrid item must have a name")
        path = self.context.scene_root.AppendChild(item.name)
        mesh = UsdGeom.Mesh.Define(self.context.stage, path)
        prim = mesh.GetPrim()

        dx = int(item.attributes.get("divisions_x", _DEFAULT_POLYGRID_DIVISIONS))
        dy = int(item.attributes.get("divisions_y", _DEFAULT_POLYGRID_DIVISIONS))
        points, counts, indices, uvs = _polygrid_mesh_data(dx, dy)

        mesh.GetPointsAttr().Set(Vt.Vec3fArray([Gf.Vec3f(*p) for p in points]))
        mesh.GetFaceVertexCountsAttr().Set(Vt.IntArray(counts))
        mesh.GetFaceVertexIndicesAttr().Set(Vt.IntArray(indices))
        mesh.GetExtentAttr().Set(
            Vt.Vec3fArray([Gf.Vec3f(-0.5, 0.0, -0.5), Gf.Vec3f(0.5, 0.0, 0.5)])
        )
        mesh.GetSubdivisionSchemeAttr().Set(UsdGeom.Tokens.none)

        _write_st_primvar(prim, uvs, item)
        _apply_xform(prim, item)
        _apply_visibility(prim, item)
        _queue_material_binding(self.context, path, item)
        return prim


# ------------------------------------------------------------------------ st primvar


def _write_st_primvar(
    prim: Usd.Prim, uvs: list[tuple[float, float]] | tuple[tuple[float, float], ...], item: Item
) -> None:
    """Write the renamed UV set under ``primvars:st``.

    Clarisse names the default UV set ``parametric``; MaterialX shaders
    expect ``st``. The rename is the whole point of doing this in Tropix.
    """
    uv_set = item.attributes.get("uv_maps")
    if uv_set not in (None, "parametric"):
        logger.warning(
            "%s: unsupported uv_maps %r; emitting as 'st' anyway",
            item.name,
            uv_set,
        )
    api = UsdGeom.PrimvarsAPI(prim)
    st = api.CreatePrimvar(
        "st",
        Sdf.ValueTypeNames.TexCoord2fArray,
        interpolation=UsdGeom.Tokens.faceVarying,
    )
    st.Set(Vt.Vec2fArray([Gf.Vec2f(u, v) for u, v in uvs]))
