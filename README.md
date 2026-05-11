# Tropix

> Convert Clarisse iFX `.project` files to USD.

Tropix is an independent open-source bridge from Isotropix Clarisse iFX to the
USD ecosystem. It exists because Isotropix shut down in early 2025, taking with
it the canonical `.project → USD` exporter that shipped inside Clarisse — an
exporter that, in practice, dropped materials, lights and scatterers silently.

Tropix reads the `.project` text format directly, so nothing is lost in
translation: every material, light, texture, scatterer and shading-layer rule
is recovered from the source of truth.

## Goals

- **Lossless extraction** of materials, lights, textures, scatterers and
  shading layers from the `.project` format (versions 0.98 and later).
- **MaterialX-first output** so the produced USD is at home in Houdini Solaris
  with Karma, or any Hydra-compatible renderer.
- **`UsdGeomPointInstancer`** for scatterers — preserving instancing rather
  than baking transforms.
- **Layered USD** output (geo, mtl, lights, instancers as sublayers) for
  surgical override in downstream tools.

## Status

🚧 **Alpha — parser only.**

What works today:

- Lexer + AST parser for `.project` version 0.98 (Clarisse 5).
- AST navigation, item lookup by name, metadata preservation, nested
  `embedded_objects`, compound attributes (`color { value … texture … }`).
- 12/12 tests passing on a real Clarisse 5 SP14 fixture.

What is **not yet** implemented:

- USD writing of any kind.
- Material translators (Autodesk Standard Surface → MaterialX, Disney
  Principled → MaterialX, etc.).
- Light, camera, geometry translators.
- Scatterer → PointInstancer.
- CLI.

## Quick start

```bash
git clone https://github.com/romainguerif/tropix.git
cd tropix
pip install -e ".[dev]"
pytest
```

```python
from tropix import parse_file

project = parse_file("MyScene.project")

# Walk items
for item in project.iter_items():
    print(item.type_name, item.name)

# Look up by name
mat = project.find_item("autodesk_standard_surface")
print(mat.attributes["base_color"])
```

## Why "Tropix"?

A small nod to Isotropix. The team did remarkable work and Clarisse remains
one of the most distinctive layout, look-dev and rendering tools ever built.
This project is a way to keep its scenes alive in the USD era.

## License

Apache License 2.0.

## Acknowledgements

This project is not affiliated with or endorsed by Isotropix. It is built
purely from publicly observed `.project` files and the public Clarisse SDK
documentation hosted at clarissewiki.com.
