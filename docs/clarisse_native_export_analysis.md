# Clarisse native USD exporter — empirical analysis

Source: `tests/fixtures/export2.usda`, produced by
**Clarisse iFX 5.0 SP14** via `File > Export > Context As USD…` on a scene
that contained one cube with an `MaterialPhysicalAutodeskStandardSurface`
applied, one polygrid, one environment light with an HDRI texture, and a
perspective camera.

## What the exporter writes

- Top-level metadata: Clarisse version string, fps, time-code range, `upAxis`.
- A single `Xform "scene"` containing:
  - `Camera "camera"` with `focalLength`, `fStop`, `horizontalAperture` and a
    transform matrix.
  - `Mesh "polybox"` with `points`, `faceVertexCounts`, `faceVertexIndices`,
    face-varying `normals`, a `primvars:parametric` UV set (face-varying with
    indices), `subdivisionScheme = "catmullClark"` and a transform matrix.
  - `Mesh "polygrid"` with the same shape, `subdivisionScheme = "none"`.

## What the exporter silently drops

Even with **all** exporter checkboxes enabled in the dialog (materials,
lights, textures, instances), the produced file contains:

- **No materials.** Zero `Material` prims, no `material:binding` rels.
  The Autodesk Standard Surface that was bound to the cube in Clarisse
  is **completely absent** from the output.
- **No lights.** Zero `UsdLux*` prims. The environment light with its HDRI
  is gone.
- **No textures.** Predictably, since materials are gone.
- **No scatterers.** Not tested in this fixture but reported missing in
  community discussions; needs its own fixture for verification.
- **No render settings.** No `RenderSettings`, no AOV declarations.

## Naming quirk: the `st` UV set

Clarisse names the default UV set `parametric`. The exporter preserves
that name verbatim:

```
texCoord2f[] primvars:parametric = [...]
```

Karma's `mtlxstandard_surface` and the vast majority of MaterialX nodes
read `st` by default. **Any downstream lookup will silently fail** with the
native exporter's output.

## Conclusion

The native exporter is a **geometry-only** exporter, despite advertising
otherwise. For anything that resembles a real lookdev session, this is not
viable.

Tropix's approach — parsing the `.project` source directly — is the only
path that recovers the full scene description.
