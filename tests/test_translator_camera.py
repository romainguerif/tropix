"""Translator test: CameraPerspective -> UsdGeomCamera.

Asserts on the real Retest.project fixture; the camera item must round-trip
its transform, FOV (as focalLength under the documented 36 mm sensor
convention) and focus distance into the USD prim.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from pxr import Sdf, Usd, UsdGeom

from tropix.parser.parser import parse
from tropix.translators.base import TranslationContext
from tropix.translators.camera import CameraTranslator, SENSOR_WIDTH_MM

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def project():
    return parse((FIXTURES / "Retest.project").read_text(encoding="utf-8"))


@pytest.fixture
def stage_and_context(project):
    stage = Usd.Stage.CreateInMemory()
    UsdGeom.Xform.Define(stage, "/scene")
    ctx = TranslationContext(stage=stage, project=project)
    return stage, ctx


def _expected_focal(fov_deg: float, sensor: float = SENSOR_WIDTH_MM) -> float:
    return (sensor / 2.0) / math.tan(math.radians(fov_deg) / 2.0)


def test_camera_translator_handles_camera_perspective(project) -> None:
    cam_item = project.find_item("camera")
    assert CameraTranslator.handles(cam_item)


def test_camera_translator_writes_camera_prim(project, stage_and_context) -> None:
    stage, ctx = stage_and_context
    cam_item = project.find_item("camera")

    prim = CameraTranslator(ctx).translate(cam_item)

    assert prim.IsValid()
    assert prim.GetPath() == Sdf.Path("/scene/camera")
    assert prim.GetTypeName() == "Camera"


def test_camera_translator_translate_xformop(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    cam_item = project.find_item("camera")

    prim = CameraTranslator(ctx).translate(cam_item)
    xformable = UsdGeom.Xformable(prim)

    ops = xformable.GetOrderedXformOps()
    op_names = [op.GetOpName() for op in ops]
    assert "xformOp:translate" in op_names
    assert "xformOp:rotateXYZ" in op_names

    translate_op = next(op for op in ops if op.GetOpName() == "xformOp:translate")
    t = translate_op.Get()
    assert pytest.approx(t[0], rel=1e-9) == 4.79834084981255
    assert pytest.approx(t[1], rel=1e-9) == 3.97819654975408
    assert pytest.approx(t[2], rel=1e-9) == 4.67186540499379


def test_camera_translator_rotate_xformop(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    cam_item = project.find_item("camera")

    prim = CameraTranslator(ctx).translate(cam_item)
    ops = UsdGeom.Xformable(prim).GetOrderedXformOps()
    rotate_op = next(op for op in ops if op.GetOpName() == "xformOp:rotateXYZ")

    r = rotate_op.Get()
    assert pytest.approx(r[0], rel=1e-6) == -27.938
    assert pytest.approx(r[1], rel=1e-6) == 45.0
    assert r[2] == 0.0


def test_camera_translator_focal_length_from_fov_25(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    cam_item = project.find_item("camera")

    prim = CameraTranslator(ctx).translate(cam_item)
    cam = UsdGeom.Camera(prim)

    focal = cam.GetFocalLengthAttr().Get()
    assert focal == pytest.approx(_expected_focal(25.0), rel=1e-6)
    assert cam.GetHorizontalApertureAttr().Get() == pytest.approx(SENSOR_WIDTH_MM)


def test_camera_translator_focus_distance(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    cam_item = project.find_item("camera")

    prim = CameraTranslator(ctx).translate(cam_item)
    cam = UsdGeom.Camera(prim)

    # focusDistance is a float (single precision) per UsdGeomCamera schema.
    assert cam.GetFocusDistanceAttr().Get() == pytest.approx(7.7798583878682, rel=1e-6)


def test_camera_translator_projection_is_perspective(project, stage_and_context) -> None:
    _, ctx = stage_and_context
    cam_item = project.find_item("camera")

    prim = CameraTranslator(ctx).translate(cam_item)
    cam = UsdGeom.Camera(prim)

    assert cam.GetProjectionAttr().Get() == UsdGeom.Tokens.perspective
