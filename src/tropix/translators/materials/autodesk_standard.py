"""``MaterialPhysicalAutodeskStandardSurface`` -> MaterialX ``ND_standard_surface_surfaceshader``.

The mapping is mostly 1-to-1 because Clarisse's ASSM is built from the
same Autodesk reference as Arnold's `standard_surface` and the MaterialX
nodedef. See ``docs/translation_tables.md`` for the authoritative table.
"""

from __future__ import annotations

import logging
from typing import ClassVar

from pxr import Sdf, Usd, UsdShade

from ...parser.ast import Item
from .._utils import (
    EPSILON_SENTINEL_THRESHOLD,
    coerce_yes_no,
    sanitize_color3,
    sanitize_float,
    sanitize_vec3,
)
from ..base import BaseTranslator

logger = logging.getLogger("tropix.translators.materials")

MATERIALX_NODEDEF_ID: str = "ND_standard_surface_surfaceshader"

#: Clarisse attribute -> MaterialX input, for parameters that are plain
#: float scalars and need only epsilon clamping.
ASSM_DIRECT_FLOAT_MAP: dict[str, str] = {
    "base_weight": "base",
    "diffuse_roughness": "diffuse_roughness",
    "metalness": "metalness",
    "specular_weight": "specular",
    "specular_roughness": "specular_roughness",
    "specular_IOR": "specular_IOR",
    "specular_anisotropy": "specular_anisotropy",
    "specular_rotation": "specular_rotation",
    "transmission_weight": "transmission",
    "transmittance_depth": "transmission_depth",
    "transmission_scatter_anisotropy": "transmission_scatter_anisotropy",
    "dispersion_abbe": "transmission_dispersion",
    "transmission_extra_roughness": "transmission_extra_roughness",
    "subsurface_weight": "subsurface",
    "subsurface_scale": "subsurface_scale",
    "subsurface_anisotropy": "subsurface_anisotropy",
    "coat_weight": "coat",
    "coat_roughness": "coat_roughness",
    "coat_IOR": "coat_IOR",
    "coat_anisotropy": "coat_anisotropy",
    "coat_rotation": "coat_rotation",
    "sheen_weight": "sheen",
    "sheen_roughness": "sheen_roughness",
    "emission_weight": "emission",
}

#: Clarisse attribute -> MaterialX input, for color3 / vec3 parameters.
ASSM_COLOR3_MAP: dict[str, str] = {
    "base_color": "base_color",
    "specular_color": "specular_color",
    "transmission_color": "transmission_color",
    "transmission_scatter": "transmission_scatter",
    "subsurface_color": "subsurface_color",
    "subsurface_radius": "subsurface_radius",
    "coat_color": "coat_color",
    "sheen_color": "sheen_color",
    "emission_color": "emission_color",
}

#: Attributes recognized as ASSM-specific but deliberately not translated.
#: They are logged at INFO when seen, never silently dropped.
ASSM_IGNORED: frozenset[str] = frozenset(
    {
        "opacity",
        "reflective_caustics",
        "refractive_caustics",
        "subsurface_mode",
        "kappa",
        "positions",  # Material Editor UI placement
        "private",
    }
)


class AutodeskStandardSurfaceTranslator(BaseTranslator):
    clarisse_types: ClassVar[tuple[str, ...]] = (
        "MaterialPhysicalAutodeskStandardSurface",
    )

    def translate(self, item: Item) -> Usd.Prim:
        if item.name is None:
            raise ValueError("ASSM material must have a name")
        mat_path = self.context.material_root.AppendChild(item.name)
        material = UsdShade.Material.Define(self.context.stage, mat_path)
        shader = UsdShade.Shader.Define(self.context.stage, mat_path.AppendChild("shader"))
        shader.CreateIdAttr(MATERIALX_NODEDEF_ID)

        self._write_inputs(shader, item)
        self._wire_surface_output(material, shader)
        return material.GetPrim()

    # ----------------------------------------------------------------- internals

    def _write_inputs(self, shader: UsdShade.Shader, item: Item) -> None:
        attrs = item.attributes
        for clarisse_key, mtlx_key in ASSM_DIRECT_FLOAT_MAP.items():
            if clarisse_key in attrs:
                value = sanitize_float(attrs[clarisse_key])
                shader.CreateInput(mtlx_key, Sdf.ValueTypeNames.Float).Set(value)

        for clarisse_key, mtlx_key in ASSM_COLOR3_MAP.items():
            if clarisse_key in attrs:
                rgb = sanitize_color3(attrs[clarisse_key])
                shader.CreateInput(mtlx_key, Sdf.ValueTypeNames.Color3f).Set(rgb)

        # coat_normal: vec3, omit if (0,0,0) sentinel.
        if "coat_normal" in attrs:
            cn = sanitize_vec3(attrs["coat_normal"])
            if any(abs(c) > EPSILON_SENTINEL_THRESHOLD for c in cn):
                shader.CreateInput("coat_normal", Sdf.ValueTypeNames.Vector3f).Set(cn)
            else:
                logger.debug(
                    "%s: coat_normal is zero; not writing the input", item.name
                )

        # thin_walled: yes/no IDENT -> bool.
        if "thin_walled" in attrs:
            shader.CreateInput("thin_walled", Sdf.ValueTypeNames.Bool).Set(
                coerce_yes_no(attrs["thin_walled"])
            )

        # Thin film: omit both inputs entirely when thickness is zero.
        thickness_raw = attrs.get("thin_film_thickness")
        if thickness_raw is not None:
            thickness = sanitize_float(thickness_raw)
            if thickness > 0.0:
                shader.CreateInput(
                    "thin_film_thickness", Sdf.ValueTypeNames.Float
                ).Set(thickness)
                if "thin_film_IOR" in attrs:
                    shader.CreateInput(
                        "thin_film_IOR", Sdf.ValueTypeNames.Float
                    ).Set(sanitize_float(attrs["thin_film_IOR"]))
            else:
                logger.debug(
                    "%s: thin_film_thickness is zero; skipping thin film inputs",
                    item.name,
                )

        for key in attrs:
            if key in ASSM_IGNORED:
                logger.info(
                    "%s: ignoring ASSM attribute %r (not translated to MaterialX)",
                    item.name,
                    key,
                )

    def _wire_surface_output(
        self, material: UsdShade.Material, shader: UsdShade.Shader
    ) -> None:
        shader_out = shader.CreateOutput("surface", Sdf.ValueTypeNames.Token)
        mat_surface = material.CreateSurfaceOutput("mtlx")
        mat_surface.ConnectToSource(shader_out)
