"""Translator tests: GeometryPolybox / GeometryPolygrid -> UsdGeomMesh."""

from __future__ import annotations

from pathlib import Path

import pytest
from pxr import Sdf, Usd, UsdGeom, UsdShade

from tropix.parser.parser import parse
from tropix.translators.base import TranslationContext
from tropix.translators.geometry import (
    GeometryPolyboxTranslator,
    GeometryPolygridTranslator,
    apply_deferred_bindings,
)

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def project():
    return parse((FIXTURES / "Retest.project").read_text(encoding="utf-8"))


@pytest.fixture
def stage_and_context(project):
    stage = Usd.Stage.CreateInMemory()
    UsdGeom.Xform.Define(stage, "/scene")
    UsdGeom.Scope.Define(stage, "/scene/mtl")
    ctx = TranslationContext(stage=stage, project=project)
    return stage, ctx


# ----------------------------------------------------------------- polybox


def test_polybox_translator_handles_polybox(project) -> None:
    box = project.find_item("polybox")
    assert GeometryPolyboxTranslator.handles(box)


def test_polybox_writes_mesh_prim(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = GeometryPolyboxTranslator(ctx).translate(project.find_item("polybox"))
    assert prim.IsValid()
    assert prim.GetPath() == Sdf.Path("/scene/polybox")
    assert prim.GetTypeName() == "Mesh"


def test_polybox_topology_is_canonical_cube(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = GeometryPolyboxTranslator(ctx).translate(project.find_item("polybox"))
    mesh = UsdGeom.Mesh(prim)

    points = mesh.GetPointsAttr().Get()
    counts = mesh.GetFaceVertexCountsAttr().Get()
    indices = mesh.GetFaceVertexIndicesAttr().Get()

    assert len(points) == 8
    assert list(counts) == [4] * 6
    assert len(indices) == 24
    extent = list(mesh.GetExtentAttr().Get())
    assert extent[0] == pytest.approx((-0.5, -0.5, -0.5))
    assert extent[1] == pytest.approx((0.5, 0.5, 0.5))


def test_polybox_subdivision_is_catmull_clark(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = GeometryPolyboxTranslator(ctx).translate(project.find_item("polybox"))
    mesh = UsdGeom.Mesh(prim)
    assert mesh.GetSubdivisionSchemeAttr().Get() == UsdGeom.Tokens.catmullClark


def test_polybox_uv_set_is_renamed_to_st(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = GeometryPolyboxTranslator(ctx).translate(project.find_item("polybox"))

    api = UsdGeom.PrimvarsAPI(prim)
    st = api.GetPrimvar("st")
    assert st.IsDefined(), "primvar 'st' must exist (renamed from 'parametric')"
    assert not api.GetPrimvar("parametric").IsDefined()
    assert st.GetInterpolation() == UsdGeom.Tokens.faceVarying
    values = st.Get()
    assert len(values) == 24  # 6 faces * 4 corners, face-varying


def test_polybox_translate_xformop(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = GeometryPolyboxTranslator(ctx).translate(project.find_item("polybox"))
    ops = UsdGeom.Xformable(prim).GetOrderedXformOps()
    translate_op = next(op for op in ops if op.GetOpName() == "xformOp:translate")
    t = translate_op.Get()
    assert pytest.approx(t[1], rel=1e-12) == 0.816187867756438
    assert t[0] == 0.0 and t[2] == 0.0


def test_polybox_material_binding_deferred_and_resolved(project, stage_and_context) -> None:
    stage, ctx = stage_and_context

    # Pre-create the target material prim so the deferred rel can resolve.
    UsdShade.Material.Define(stage, "/scene/mtl/autodesk_standard_surface")

    prim = GeometryPolyboxTranslator(ctx).translate(project.find_item("polybox"))
    assert ctx.deferred_bindings  # binding queued

    apply_deferred_bindings(ctx)

    binding = UsdShade.MaterialBindingAPI(prim).GetDirectBinding()
    assert binding.GetMaterialPath() == Sdf.Path("/scene/mtl/autodesk_standard_surface")


def test_polybox_visibility_inherited(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = GeometryPolyboxTranslator(ctx).translate(project.find_item("polybox"))
    imageable = UsdGeom.Imageable(prim)
    # `visibles yes` -> inherited (which is the USD default, attr may be unset)
    vis = imageable.GetVisibilityAttr().Get()
    assert vis in (UsdGeom.Tokens.inherited, None)


# ----------------------------------------------------------------- polygrid


def test_polygrid_translator_handles_polygrid(project) -> None:
    grid = project.find_item("polygrid")
    assert GeometryPolygridTranslator.handles(grid)


def test_polygrid_default_divisions_3x3_vertices(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = GeometryPolygridTranslator(ctx).translate(project.find_item("polygrid"))
    mesh = UsdGeom.Mesh(prim)

    points = mesh.GetPointsAttr().Get()
    counts = mesh.GetFaceVertexCountsAttr().Get()
    indices = mesh.GetFaceVertexIndicesAttr().Get()

    # divisions_x = divisions_y = 2 (Clarisse default) -> 3x3 vertices, 4 quads.
    assert len(points) == 9
    assert list(counts) == [4, 4, 4, 4]
    assert len(indices) == 16


def test_polygrid_lies_in_xz_plane(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = GeometryPolygridTranslator(ctx).translate(project.find_item("polygrid"))
    mesh = UsdGeom.Mesh(prim)
    for p in mesh.GetPointsAttr().Get():
        assert p[1] == 0.0  # Y up; the grid is horizontal


def test_polygrid_no_subdivision(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = GeometryPolygridTranslator(ctx).translate(project.find_item("polygrid"))
    mesh = UsdGeom.Mesh(prim)
    assert mesh.GetSubdivisionSchemeAttr().Get() == UsdGeom.Tokens.none


def test_polygrid_scale_xformop(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = GeometryPolygridTranslator(ctx).translate(project.find_item("polygrid"))
    ops = UsdGeom.Xformable(prim).GetOrderedXformOps()
    scale_op = next(op for op in ops if op.GetOpName() == "xformOp:scale")
    s = scale_op.Get()
    assert s[0] == pytest.approx(8.118174688756)
    assert s[1] == pytest.approx(8.118174688756)
    assert s[2] == pytest.approx(8.118174688756)


def test_polygrid_skips_default_material_with_warning(project, stage_and_context, caplog) -> None:
    """`materials "default://material"` is a Clarisse sentinel; do not bind."""
    import logging

    _, ctx = stage_and_context
    with caplog.at_level(logging.WARNING, logger="tropix.translators.geometry"):
        GeometryPolygridTranslator(ctx).translate(project.find_item("polygrid"))

    # No binding queued for the polygrid.
    queued_paths = [p for p, _ in ctx.deferred_bindings]
    assert Sdf.Path("/scene/polygrid") not in queued_paths
    assert any("default://material" in rec.message for rec in caplog.records)


def test_polygrid_uv_set_is_renamed_to_st(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = GeometryPolygridTranslator(ctx).translate(project.find_item("polygrid"))
    api = UsdGeom.PrimvarsAPI(prim)
    st = api.GetPrimvar("st")
    assert st.IsDefined()
    assert not api.GetPrimvar("parametric").IsDefined()
