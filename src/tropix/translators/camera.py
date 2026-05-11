"""``CameraPerspective`` -> ``UsdGeomCamera``.

Sensor convention
-----------------
Tropix fixes ``horizontalAperture = 36`` (35 mm full-frame, photography
industry standard) and derives ``focalLength`` from the Clarisse
``field_of_view`` value, which is the **horizontal** FOV in degrees.

This differs from Clarisse's own USD exporter, which freezes
``focalLength = 50`` and varies the aperture instead. The projection is
mathematically identical (only the apparent numbers differ), and the
36 mm convention reads more naturally to people coming from photography.
"""

from __future__ import annotations

import logging
import math
from typing import ClassVar

from pxr import Gf, Sdf, Usd, UsdGeom

from ..parser.ast import Item
from ._utils import sanitize_float, sanitize_vec3
from .base import BaseTranslator

logger = logging.getLogger("tropix.translators.camera")

#: Sensor width in millimetres used to derive ``focalLength`` from FOV.
#: 36 mm = full-frame 35 mm photographic sensor.
SENSOR_WIDTH_MM: float = 36.0

#: 16:9 by default. Will be derived from ``Image.resolution`` in Phase 3.
_DEFAULT_ASPECT_RATIO: float = 16.0 / 9.0


def _focal_from_horizontal_fov(fov_deg: float, sensor_mm: float) -> float:
    """``focal = (sensor / 2) / tan(fov / 2)`` — standard photogrammetry."""
    if fov_deg <= 0.0 or fov_deg >= 180.0:
        raise ValueError(f"invalid horizontal field of view: {fov_deg} deg")
    return (sensor_mm / 2.0) / math.tan(math.radians(fov_deg) / 2.0)


class CameraTranslator(BaseTranslator):
    clarisse_types: ClassVar[tuple[str, ...]] = ("CameraPerspective",)

    def translate(self, item: Item) -> Usd.Prim:
        if item.name is None:
            raise ValueError("camera item must have a name")
        path = self.context.scene_root.AppendChild(item.name)
        cam = UsdGeom.Camera.Define(self.context.stage, path)
        prim = cam.GetPrim()

        self._apply_transform(cam, item)
        self._apply_projection(cam, item)

        return prim

    # ------------------------------------------------------------------ helpers

    def _apply_transform(self, cam: UsdGeom.Camera, item: Item) -> None:
        attrs = item.attributes

        if "translate" in attrs:
            t = sanitize_vec3(attrs["translate"])
            cam.AddTranslateOp().Set(Gf.Vec3d(*t))

        if "rotate" in attrs:
            r = sanitize_vec3(attrs["rotate"])
            cam.AddRotateXYZOp().Set(Gf.Vec3f(*r))

        if "scale" in attrs:
            s = sanitize_vec3(attrs["scale"])
            cam.AddScaleOp().Set(Gf.Vec3f(*s))

    def _apply_projection(self, cam: UsdGeom.Camera, item: Item) -> None:
        attrs = item.attributes
        cam.GetProjectionAttr().Set(UsdGeom.Tokens.perspective)

        if "field_of_view" in attrs:
            fov_deg = sanitize_float(attrs["field_of_view"])
            focal = _focal_from_horizontal_fov(fov_deg, SENSOR_WIDTH_MM)
            cam.GetFocalLengthAttr().Set(focal)
            cam.GetHorizontalApertureAttr().Set(SENSOR_WIDTH_MM)
            cam.GetVerticalApertureAttr().Set(SENSOR_WIDTH_MM / _DEFAULT_ASPECT_RATIO)
        else:
            logger.warning(
                "camera %r has no field_of_view; leaving focalLength at the USD default",
                item.name,
            )

        if "aim_distance" in attrs:
            cam.GetFocusDistanceAttr().Set(sanitize_float(attrs["aim_distance"]))
