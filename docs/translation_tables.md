# Translation tables

How Clarisse items map to USD / MaterialX prims and attributes.
Authoritative reference for the `src/tropix/translators/` package.

> Numerical defaults below come from the official MaterialX 1.39
> `ND_standard_surface_surfaceshader` nodedef and from observed values in
> `tests/fixtures/Retest.project` (Clarisse 5 SP14).

## Conventions

- **Sensor convention (cameras):** Tropix uses a fixed `horizontalAperture = 36`
  (35 mm full-frame, industry standard) and derives `focalLength` from the
  horizontal field of view. This differs from Clarisse's native USD exporter,
  which freezes `focalLength = 50` and varies the aperture instead. The
  resulting *projection* is identical; only the apparent numbers differ.
- **Transform ops:** Tropix emits decomposed `xformOp:translate`,
  `xformOp:rotateXYZ`, `xformOp:scale` (in that order) rather than a single
  `xformOp:transform` matrix. This preserves Clarisse's parametric intent
  and is friendlier to downstream overrides.
- **Epsilon clamping:** values whose magnitude is below `1e-30` are treated
  as Clarisse's uninitialized-zero sentinel and clamped to exact `0.0`.
- **`yes`/`no` IDENTs** are coerced to Python `bool` at translation time.
- **MaterialX render context:** materials expose a `mtlx:surface` output
  bound to a `UsdShade.Shader` with `info:id = "ND_standard_surface_surfaceshader"`.

## USD hierarchy

```
/scene                                      Xform
├── camera                                  Camera
├── polybox                                 Mesh   (subdivisionScheme=catmullClark)
├── polygrid                                Mesh   (subdivisionScheme=none)
└── mtl                                     Scope
    └── autodesk_standard_surface           Material
        └── shader                          Shader (ND_standard_surface_surfaceshader)
```

Materials live under `/scene/mtl/` (Karma/Solaris convention). Geometry
references its material through a `material:binding` rel.

## Camera — `CameraPerspective` → `UsdGeomCamera`

| Clarisse attribute | USD attribute | Conversion |
|---|---|---|
| `translate`              | `xformOp:translate`   | direct (vec3d, meters) |
| `rotate`                 | `xformOp:rotateXYZ`   | direct (vec3f, XYZ Euler degrees) |
| `scale`                  | `xformOp:scale`       | direct (vec3f, default `1,1,1`) |
| `field_of_view` (deg)    | `focalLength`         | `focalLength = (sensor / 2) / tan(fov/2)` with `sensor = 36` |
| —                        | `horizontalAperture`  | constant `36.0` |
| —                        | `verticalAperture`    | `horizontalAperture / aspectRatio`. Phase 2 hard-codes `36 * 9/16 = 20.25` (1080p default). Will be derived from `Image.resolution` in Phase 3. |
| `aim_distance`           | `focusDistance`       | direct (meters) |
| —                        | `fStop`               | Clarisse does not store an fStop on the camera in this project version; Tropix omits it. The native exporter writes `5.6` as a hard-coded default; we do not. |

**Sensor math sanity check** (with fov = 25°):
`focalLength = (36/2) / tan(12.5°) = 18 / 0.2217 ≈ 81.197`.
That gives the same projection angle as Clarisse's `(50, 22.169)` pair
because `2·atan(36/(2·81.197)) = 2·atan(22.169/(2·50)) = 25°`. ✓

## Geometry — `GeometryPolybox` / `GeometryPolygrid` → `UsdGeomMesh`

### Shared attributes

| Clarisse attribute | USD attribute | Notes |
|---|---|---|
| `translate`               | `xformOp:translate` | |
| `rotate`                  | `xformOp:rotateXYZ` | |
| `scale`                   | `xformOp:scale`     | default `1,1,1` |
| `visibles` (`yes`/`no`)   | `visibility`        | `inherited` / `invisible` |
| `materials "<name>"`      | `material:binding`  | rel to `/scene/mtl/<name>`. **Skip with warning if the value is the sentinel `"default://material"`.** |
| `uv_maps "parametric"`    | `primvars:st`       | **Renamed `parametric` → `st`** so MaterialX shaders find it. |
| `enable_subdivision_surface` | `subdivisionScheme` | `yes` → `catmullClark`, `no`/absent → `none` |
| `positions "mat_1" …`     | — | Material Editor UI placement. **Ignored.** |

### `GeometryPolybox` mesh data

Tropix emits a canonical 8-vertex unit cube (1 m edge) and lets the
renderer subdivide it. Vertex positions are `±0.5` on each axis. Faces
are 6 quads with CCW winding (outward normals when subdivision is on).

| | Clarisse attribute | Tropix behavior |
|---|---|---|
| Topology     | parametric — Clarisse tessellates internally to a 56-vertex / 54-quad patch with face corners split. | Emit 8-vertex cube; rely on `subdivisionScheme = catmullClark` to produce a smooth result. |
| UV layout    | `uv_maps "parametric"` | Standard 6-face unwrap, face-varying (24 entries), named `st`. Each face occupies `[0,1]²`. |
| Subdivision  | `raytrace_tessellation_level 6` | Not translated for Phase 2; controls Karma-side dicing automatically when Catmull-Clark is set. |

### `GeometryPolygrid` mesh data

| | Clarisse attribute | Tropix behavior |
|---|---|---|
| Size         | unit grid before scale; `scale 8.118…` in fixture | Emit a `1×1` plane in local space; let `xformOp:scale` do the rest. |
| Divisions    | `divisions_x`, `divisions_y` (absent → default `2`) | Read with default `2` → 3×3 vertex grid → 4 quads. |
| UVs          | `uv_maps "parametric"` | Linear `[0,1]²` grid over the vertices, face-varying, named `st`. |
| Subdivision  | `enable_subdivision_surface` absent | `subdivisionScheme = none` |

## Material — `MaterialPhysicalAutodeskStandardSurface` → MaterialX `ND_standard_surface_surfaceshader`

The mapping is **mostly 1-to-1** because Clarisse's Autodesk Standard Surface
implementation is built from the same Autodesk reference as Arnold's and the
MaterialX nodedef.

### Direct scalar / color / vector parameters

| Clarisse | MaterialX input | Type | Notes |
|---|---|---|---|
| `base_weight`                       | `base`                       | float    | |
| `base_color`                        | `base_color`                 | color3   | |
| `diffuse_roughness`                 | `diffuse_roughness`          | float    | |
| `metalness`                         | `metalness`                  | float    | |
| `specular_weight`                   | `specular`                   | float    | |
| `specular_color`                    | `specular_color`             | color3   | |
| `specular_roughness`                | `specular_roughness`         | float    | |
| `specular_IOR`                      | `specular_IOR`               | float    | |
| `specular_anisotropy`               | `specular_anisotropy`        | float    | |
| `specular_rotation`                 | `specular_rotation`          | float    | clamp epsilon → `0.0` |
| `transmission_weight`               | `transmission`               | float    | |
| `transmission_color`                | `transmission_color`         | color3   | |
| `transmittance_depth`               | `transmission_depth`         | float    | unit difference suspected; documented but Phase 2 maps 1-to-1. Revisit Phase 4. |
| `transmission_scatter`              | `transmission_scatter`       | color3   | |
| `transmission_scatter_anisotropy`   | `transmission_scatter_anisotropy` | float | |
| `dispersion_abbe`                   | `transmission_dispersion`    | float    | MaterialX 1.39 nodedef accepts an Abbe-style value directly. |
| `transmission_extra_roughness`      | `transmission_extra_roughness` | float  | |
| `subsurface_weight`                 | `subsurface`                 | float    | |
| `subsurface_color`                  | `subsurface_color`           | color3   | |
| `subsurface_radius`                 | `subsurface_radius`          | color3   | |
| `subsurface_scale`                  | `subsurface_scale`           | float    | |
| `subsurface_anisotropy`             | `subsurface_anisotropy`      | float    | |
| `coat_weight`                       | `coat`                       | float    | |
| `coat_color`                        | `coat_color`                 | color3   | |
| `coat_roughness`                    | `coat_roughness`             | float    | |
| `coat_IOR`                          | `coat_IOR`                   | float    | |
| `coat_anisotropy`                   | `coat_anisotropy`            | float    | |
| `coat_rotation`                     | `coat_rotation`              | float    | clamp epsilon → `0.0` |
| `coat_normal`                       | `coat_normal`                | vector3  | Omit input entirely if value is `(0,0,0)` (sentinel "no override"). |
| `sheen_weight`                      | `sheen`                      | float    | |
| `sheen_color`                       | `sheen_color`                | color3   | |
| `sheen_roughness`                   | `sheen_roughness`            | float    | |
| `emission_weight`                   | `emission`                   | float    | |
| `emission_color`                    | `emission_color`             | color3   | |
| `thin_film_thickness`               | `thin_film_thickness`        | float    | Omit thin film inputs entirely if thickness ≤ epsilon. |
| `thin_film_IOR`                     | `thin_film_IOR`              | float    | See above. |
| `thin_walled` (`yes`/`no`)          | `thin_walled`                | boolean  | Coerce IDENT → bool. |

### Ignored on purpose (warn once, no stub)

| Clarisse | Reason |
|---|---|
| `opacity`                | MaterialX `opacity` exists but Clarisse's per-component meaning differs in subtle ways; revisit in Phase 4 with a real opacity fixture. |
| `reflective_caustics`    | Clarisse renderer hint, not a shading parameter. |
| `refractive_caustics`    | Same. |
| `subsurface_mode`        | Clarisse enum (1 = "diffusion-based"). Default mode in MaterialX is already diffusion; no exposed switch. |
| `kappa`                  | Complex IOR companion for metals; no direct equivalent in `standard_surface`. |
| `positions "mat_1" …`    | Material Editor UI placement. |
| `private`                | Clarisse-internal flag for embedded defaults. |

### Output binding

The material prim exposes a single `mtlx:surface` output. The shader prim
has `info:id = "ND_standard_surface_surfaceshader"` and a `surface` output
of type `surfaceshader` connected back to the material.

```
Material "autodesk_standard_surface" {
    token outputs:mtlx:surface.connect = </scene/mtl/autodesk_standard_surface/shader.outputs:surface>
    Shader "shader" {
        uniform token info:id = "ND_standard_surface_surfaceshader"
        float inputs:base = 0
        color3f inputs:base_color = (0, 0, 0)
        ...
        token outputs:surface
    }
}
```

## Future phases (referenced here so they are not forgotten)

| Phase | Mapping | Notes |
|---|---|---|
| 3 | `LightPhysicalEnvironment` → `UsdLuxDomeLight`, `TextureMapFile` → MaterialX `image` | `projection 5` = spherical (HDRI). |
| 4 | `MaterialPhysicalDisney` → MaterialX `standard_surface` (document divergences) | |
| 4 | `MaterialPhysicalStandard` → MaterialX `standard_surface` (older Clarisse shader) | Needs a hand-mapped table. |
| 5 | `Scatterer*` → `UsdGeomPointInstancer` | Procedural — decide bake vs. reproduce. |
