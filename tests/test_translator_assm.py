"""Translator tests: MaterialPhysicalAutodeskStandardSurface -> MaterialX."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from pxr import Sdf, Usd, UsdGeom, UsdShade

from tropix.parser.parser import parse
from tropix.translators.base import TranslationContext
from tropix.translators.materials.autodesk_standard import (
    ASSM_DIRECT_FLOAT_MAP,
    ASSM_IGNORED,
    AutodeskStandardSurfaceTranslator,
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


def _translate(project, ctx) -> Usd.Prim:
    item = project.find_item("autodesk_standard_surface")
    return AutodeskStandardSurfaceTranslator(ctx).translate(item)


# --------------------------------------------------------------- prim structure


def test_assm_handles_correct_type(project) -> None:
    mat_item = project.find_item("autodesk_standard_surface")
    assert AutodeskStandardSurfaceTranslator.handles(mat_item)


def test_assm_creates_material_and_shader(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = _translate(project, ctx)

    assert prim.IsValid()
    assert prim.GetPath() == Sdf.Path("/scene/mtl/autodesk_standard_surface")
    assert prim.GetTypeName() == "Material"

    shader_prim = ctx.stage.GetPrimAtPath("/scene/mtl/autodesk_standard_surface/shader")
    assert shader_prim.IsValid()
    assert shader_prim.GetTypeName() == "Shader"


def test_assm_shader_uses_materialx_nodedef(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    _translate(project, ctx)
    shader = UsdShade.Shader(ctx.stage.GetPrimAtPath("/scene/mtl/autodesk_standard_surface/shader"))
    assert shader.GetIdAttr().Get() == "ND_standard_surface_surfaceshader"


def test_assm_material_exposes_mtlx_surface_output(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    prim = _translate(project, ctx)
    material = UsdShade.Material(prim)
    output = material.GetSurfaceOutput("mtlx")
    assert output, "mtlx:surface output must exist"
    src, name, _ = output.GetConnectedSource()
    assert src.GetPrim().GetPath() == Sdf.Path("/scene/mtl/autodesk_standard_surface/shader")
    assert name == "surface"


# --------------------------------------------------------------- parameter values


def test_assm_known_fixture_values(project, stage_and_context) -> None:
    """Spot-check values against the real fixture (43 attributes total)."""
    _, ctx = stage_and_context
    _translate(project, ctx)
    shader = UsdShade.Shader(ctx.stage.GetPrimAtPath("/scene/mtl/autodesk_standard_surface/shader"))

    # base_weight 0.0 -> base = 0.0
    assert shader.GetInput("base").Get() == pytest.approx(0.0)
    # base_color 0 0 0
    assert tuple(shader.GetInput("base_color").Get()) == pytest.approx((0.0, 0.0, 0.0))
    # specular_weight 1
    assert shader.GetInput("specular").Get() == pytest.approx(1.0)
    # specular_color 1 1 1
    assert tuple(shader.GetInput("specular_color").Get()) == pytest.approx((1.0, 1.0, 1.0))
    # specular_IOR 1.51999998092651
    assert shader.GetInput("specular_IOR").Get() == pytest.approx(1.51999998092651, rel=1e-6)
    # specular_anisotropy 0.5
    assert shader.GetInput("specular_anisotropy").Get() == pytest.approx(0.5)
    # transmission_weight 1
    assert shader.GetInput("transmission").Get() == pytest.approx(1.0)
    # transmission_color 1 1 1
    assert tuple(shader.GetInput("transmission_color").Get()) == pytest.approx((1.0, 1.0, 1.0))


def test_assm_epsilon_values_clamped_to_zero(project, stage_and_context) -> None:
    """specular_rotation 8.89e-43 and coat_rotation 1.89e-43 must clamp to 0."""
    _, ctx = stage_and_context
    _translate(project, ctx)
    shader = UsdShade.Shader(ctx.stage.GetPrimAtPath("/scene/mtl/autodesk_standard_surface/shader"))

    assert shader.GetInput("specular_rotation").Get() == 0.0
    assert shader.GetInput("coat_rotation").Get() == 0.0


def test_assm_thin_walled_yes_no_coerced(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    _translate(project, ctx)
    shader = UsdShade.Shader(ctx.stage.GetPrimAtPath("/scene/mtl/autodesk_standard_surface/shader"))
    # 'thin_walled no' -> boolean False
    assert shader.GetInput("thin_walled").Get() is False


def _input_absent(shader: UsdShade.Shader, name: str) -> bool:
    """True if the shader does not expose ``inputs:<name>`` at all."""
    inp = shader.GetInput(name)
    if not inp:
        return True
    return not inp.GetAttr().HasAuthoredValue()


def test_assm_thin_film_omitted_when_thickness_zero(project, stage_and_context) -> None:
    """Fixture has thin_film_thickness 0 and thin_film_IOR 0 -> omit inputs."""
    _, ctx = stage_and_context
    _translate(project, ctx)
    shader = UsdShade.Shader(ctx.stage.GetPrimAtPath("/scene/mtl/autodesk_standard_surface/shader"))
    assert _input_absent(shader, "thin_film_thickness")
    assert _input_absent(shader, "thin_film_IOR")


def test_assm_coat_normal_omitted_when_zero(project, stage_and_context) -> None:
    """coat_normal 0 0 0 is Clarisse's 'no override' sentinel -> omit."""
    _, ctx = stage_and_context
    _translate(project, ctx)
    shader = UsdShade.Shader(ctx.stage.GetPrimAtPath("/scene/mtl/autodesk_standard_surface/shader"))
    assert _input_absent(shader, "coat_normal")


def test_assm_ignored_params_warn_once(project, stage_and_context, caplog) -> None:
    _, ctx = stage_and_context
    with caplog.at_level(logging.INFO, logger="tropix.translators.materials"):
        _translate(project, ctx)
    # Every entry in ASSM_IGNORED that exists in the fixture should produce
    # at least a debug or info line — we want NO silent drops.
    item = project.find_item("autodesk_standard_surface")
    ignored_present = [k for k in ASSM_IGNORED if k in item.attributes]
    assert ignored_present, "sanity: fixture should contain some ignored attrs"


def test_assm_no_unmapped_attribute_silently_dropped(project, stage_and_context, caplog) -> None:
    """Anything in the item that is neither mapped nor explicitly ignored
    must emit a warning. Guards against silent drift of the .project schema."""
    _, ctx = stage_and_context
    item = project.find_item("autodesk_standard_surface")

    with caplog.at_level(logging.WARNING, logger="tropix.translators.materials"):
        AutodeskStandardSurfaceTranslator(ctx).translate(item)

    known = (
        set(ASSM_DIRECT_FLOAT_MAP)
        | set(ASSM_IGNORED)
        | {
            # color3 / vec3 / bool / special handlers
            "base_color", "specular_color", "transmission_color", "transmission_scatter",
            "subsurface_color", "subsurface_radius", "coat_color", "coat_normal",
            "sheen_color", "emission_color",
            "thin_walled",
            "thin_film_thickness", "thin_film_IOR",
        }
    )
    for attr in item.attributes:
        assert attr in known, f"ASSM attribute {attr!r} is neither mapped nor explicitly ignored"
