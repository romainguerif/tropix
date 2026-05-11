"""End-to-end parser tests against the real Clarisse 5 SP14 fixture."""

from __future__ import annotations

from pathlib import Path

import pytest

from tropix.parser.ast import AttributeBlock, Item
from tropix.parser.parser import parse


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def project():
    src = (FIXTURES / "Retest.project").read_text(encoding="utf-8")
    return parse(src)


# ----------------------------------------------------------------- header & top level


def test_file_header(project) -> None:
    assert project.serial_version == "1.2"
    assert project.clarisse_version == "5"
    assert project.project_version == "0.98"


def test_root_context(project) -> None:
    scene = project.root_context()
    assert scene is not None
    assert scene.name == "scene"
    # 8 top-level items: camera, renderer, image, polybox, ASSM material,
    # ibl_tx texture, ibl light, polygrid.
    assert len(scene.items) == 8


def test_preferences_captured(project) -> None:
    assert project.preferences is not None


# ----------------------------------------------------------------- items


def test_camera_extraction(project) -> None:
    cam = project.find_item("camera")
    assert cam is not None
    assert cam.type_name == "CameraPerspective"
    assert cam.attributes["translate"] == [4.79834084981255, 3.97819654975408, 4.67186540499379]
    assert cam.attributes["rotate"] == [-27.938, 45, 0.0]
    assert cam.attributes["field_of_view"] == 25


def test_material_assm_extraction(project) -> None:
    mat = project.find_item("autodesk_standard_surface")
    assert mat is not None
    assert mat.type_name == "MaterialPhysicalAutodeskStandardSurface"
    # The full ASSM parameter set is expected (43 attributes including the
    # editor "positions" node placement we'll ignore at translation time).
    assert len(mat.attributes) == 43
    assert mat.attributes["base_weight"] == 0.0
    assert mat.attributes["specular_IOR"] == 1.51999998092651
    assert mat.attributes["specular_color"] == [1, 1, 1]
    assert mat.attributes["thin_walled"] == "no"


def test_texture_extraction(project) -> None:
    tex = project.find_item("ibl_tx")
    assert tex is not None
    assert tex.type_name == "TextureMapFile"
    assert tex.attributes["filename"].endswith("BellaBaseHDRI.exr")
    assert tex.attributes["file_color_space"] == "linear"
    assert tex.attributes["projection"] == 5


def test_environment_light_with_texture_reference(project) -> None:
    light = project.find_item("ibl")
    assert light is not None
    assert light.type_name == "LightPhysicalEnvironment"
    # ``color { value 1 1 1 texture "ibl_tx" }`` must be a compound attribute,
    # not a sub-item — snake_case key disambiguates.
    color = light.attributes["color"]
    assert isinstance(color, AttributeBlock)
    assert color.attributes["value"] == [1, 1, 1]
    assert color.attributes["texture"] == "ibl_tx"
    assert light.attributes["sample_count"] == 128


def test_geometry_with_material_binding(project) -> None:
    box = project.find_item("polybox")
    assert box is not None
    assert box.type_name == "GeometryPolybox"
    assert box.attributes["materials"] == "autodesk_standard_surface"
    assert box.attributes["shading_groups"] == "surface"
    assert box.attributes["enable_subdivision_surface"] == "yes"
    assert box.attributes["uv_maps"] == "parametric"


# ----------------------------------------------------------------- embedded objects


def test_renderer_embedded_integrators(project) -> None:
    renderer = project.find_item("path_tracer")
    embedded = renderer.attributes["embedded_objects"]
    assert isinstance(embedded, list)
    assert len(embedded) == 3
    types = [it.type_name for it in embedded]
    assert types == ["IntegratorPathtracer", "IntegratorAmbientOcclusion", "IntegratorUtility"]
    # Hash directives like #version must end up in metadata, not attributes.
    pathtracer = embedded[0]
    assert "version" in pathtracer.metadata
    assert "#version" not in pathtracer.attributes


def test_nested_embedded_objects(project) -> None:
    renderer = project.find_item("path_tracer")
    pathtracer = renderer.attributes["embedded_objects"][0]
    inner = pathtracer.attributes["embedded_objects"]
    assert isinstance(inner, list)
    inner_types = sorted(it.type_name for it in inner)
    assert inner_types == [
        "MaterialPhysicalHair",
        "MaterialPhysicalStandard",
        "MaterialPhysicalVolume",
    ]


# ----------------------------------------------------------------- metadata preservation


def test_item_metadata_preserved(project) -> None:
    mat = project.find_item("autodesk_standard_surface")
    assert mat.metadata["version"] == 0.96
    assert mat.metadata["created"] == 1778509724
    assert mat.metadata["modified"] == 1778510206


def test_find_item_returns_none_for_missing(project) -> None:
    assert project.find_item("does_not_exist") is None
