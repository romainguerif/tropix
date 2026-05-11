# Claude Code briefing — Tropix

> Read this **before** touching any file in this repo.

## What this project is

Tropix is a **Python library and CLI** that converts Isotropix Clarisse iFX
`.project` files into USD. It is born from the fact that Isotropix shut down
in early 2025 and the official `.project → USD` exporter that shipped inside
Clarisse silently drops materials, lights and scatterers — see
`docs/clarisse_native_export_analysis.md` for the empirical proof.

Tropix bypasses that by parsing the `.project` text format directly. That
file is the source of truth: every parameter, every reference, every shading
rule is in there.

## Hard constraints

These are not preferences. They are non-negotiable.

1. **Python ≥ 3.10**, type-annotated throughout, `from __future__ import
   annotations` at the top of every module.
2. **No silent failure.** If a translator does not know how to handle a node,
   it must raise or warn explicitly. Never produce a stub material that looks
   correct but is wrong.
3. **Real fixtures only.** Every parser change must be validated against
   `tests/fixtures/*.project`. No invented `.project` snippets in tests.
4. **No regex parsing of `.project` files.** The lexer/parser is hand-written
   and lives in `src/tropix/parser/`. Do not add a `re` import to
   `parser/`.
5. **USD-core only** for now. No `pxr.UsdImaging`, no Houdini-side
   dependencies. The output is a `.usda` (or `.usdc`) file. If Houdini
   integration becomes interesting later, it goes in a separate package
   (`tropix-houdini`).
6. **MaterialX is the default for materials.** Not UsdPreviewSurface, not
   custom shaders. Karma reads MaterialX natively; that is the target.
7. **License: Apache 2.0**. No GPL deps.

## What's already done

- `src/tropix/parser/lexer.py` — tokenizer (whitespace-aware, `<empty>`
  sentinel, `#directive` handling, scientific notation).
- `src/tropix/parser/parser.py` — recursive-descent parser producing the AST.
- `src/tropix/parser/ast.py` — `Item`, `Context`, `AttributeBlock`, `Project`.
- `tests/test_parser.py` — 12 tests passing on a real Clarisse 5 SP14 file.
- `tests/fixtures/Retest.project` — the reference fixture. **Never edit it.**

Run: `pytest` from the repo root. Should be green before any commit.

## What's next, in order

Phase 2 has priority. Don't skip ahead.

### Phase 2 — Minimal USD writer (geo + camera + ASSM)

Goal: load `Retest.project`, write `Retest.usda`, open in `usdview`,
see the cube, see the polygrid, see the camera, see a MaterialX
`standard_surface` bound to the cube.

Modules to create:

- `src/tropix/usd_builder/stage.py` — `build_stage(project) -> Usd.Stage`.
- `src/tropix/translators/base.py` — `BaseTranslator` interface.
- `src/tropix/translators/camera.py` — `CameraPerspective` → `UsdGeomCamera`.
  Careful: Clarisse stores `field_of_view` (degrees) and `aim_distance`, not
  `focalLength` and `horizontalAperture`. Convert with a documented sensor
  width; default 36 mm full-frame.
- `src/tropix/translators/geometry.py` — `GeometryPolybox`,
  `GeometryPolygrid` → `UsdGeomMesh`. Skip the actual mesh tessellation for
  primitives (they're parametric); generate the polygon data ourselves from
  the `enable_subdivision_surface` flag. **Rename `parametric` UV set to
  `st`** so MaterialX shaders find it.
- `src/tropix/translators/materials/autodesk_standard.py` —
  `MaterialPhysicalAutodeskStandardSurface` → MaterialX
  `ND_standard_surface_surfaceshader`. The parameter names are
  near-1-to-1 (`base_weight` → `base`, `base_color` → `base_color`, etc.)
  See `docs/translation_tables.md` once it exists.

Tests to add:

- `tests/test_translator_camera.py`
- `tests/test_translator_geometry.py`
- `tests/test_translator_assm.py`
- `tests/test_end_to_end.py` — full round-trip on `Retest.project`,
  validates the resulting stage opens cleanly and contains the expected prims.

### Phase 3 — Lights + textures

`LightPhysicalEnvironment` → `UsdLuxDomeLight`, `TextureMapFile` →
MaterialX `image` node, color-space honoured.

### Phase 4 — Disney Principled, Standard, Physical*

Additional material translators. Disney → MaterialX standard_surface (1-to-1
where possible, document divergences). The `MaterialPhysicalStandard` is
Clarisse's older standard shader; needs a manual mapping table.

### Phase 5 — Scatterer → PointInstancer

This is the hard one. Scatterers in Clarisse are procedural — the positions
are not stored in the `.project`. Options:
- Bake by driving Clarisse via `clarisse_helper` (requires Clarisse installed).
- Parse the dependency tree and reproduce a deterministic distribution.

Decide with the user before implementing.

## Format gotchas — read this once, save days later

These are real surprises from `Retest.project`. Document new ones as you find
them.

- **CRLF line endings.** The lexer must tolerate `\r`.
- **`<empty>` is a token, not a string.** Use the `EMPTY` sentinel from
  `tropix.parser.ast`.
- **`#directive value` is single-line.** Newlines terminate value lists for
  both directives and attributes. The lexer emits `NEWLINE` tokens; the
  parser respects them in `_parse_attribute` and `_parse_hash_directive` and
  ignores them elsewhere.
- **`yes`/`no` are unquoted IDENTs**, not booleans. Translators must coerce.
- **PascalCase = type name; snake_case = attribute.** `_looks_like_item`
  uses this to distinguish `Material { ... }` items from `color { ... }`
  compound attributes. **Do not break this invariant.**
- **References are by name string**, not by ID. The geometry has
  `materials "autodesk_standard_surface"`, which is a lookup by the
  material's `name` attribute. A second-pass linker is therefore required
  before USD writing.
- **Editor positions `positions "mat_1" -683 -258`** appear on items;
  ignore them — they're for the Material Editor UI only.
- **Epsilon floats like `8.89824524846259e-43`** are Clarisse's
  uninitialized-zero sentinel. Clamp to `0.0` in translators.
- **`projection 5` on a `TextureMapFile`** is an enum, not a count.
  Document the enum mapping (5 = spherical for HDRI; verify the others on
  real files).
- **`uv_maps "parametric"`** is the default UV set name. Karma and most
  MaterialX shaders look up `st`. **Rename at translation time.**
- **Rotations are XYZ Euler in degrees**, but verify the order on a real
  spinning cube before declaring victory.
- **`field_of_view` is in degrees, vertical or horizontal — check.**
  Default Clarisse cameras display 25 here for a roughly standard look;
  worth a small fixture project to nail the convention precisely.

## Style

- Concise, typed, dataclasses over dicts where they buy clarity.
- Docstrings explain *why*, not *what*.
- Comments only where the code can't speak for itself.
- No `print` in library code. Use the `logging` module.
- Tests use real fixtures and assert *what matters semantically*, not
  byte-for-byte equality of generated USD.
- French is fine in user-facing CLI messages if needed, but the code,
  docstrings, comments, and test names stay English. The project is open
  source.

## What to NOT do

- Do not add a dependency without asking the user first.
- Do not break the parser API (`parse`, `parse_file`, `Item`, `Project`,
  `find_item`) without a deprecation note.
- Do not add new fixtures by hand. Real `.project` files only.
- Do not generate USD via string templating. Use `pxr.Usd` and
  `pxr.UsdGeom` / `pxr.UsdShade` / `pxr.UsdLux`.
- Do not commit autoformatter-only changes mixed with real changes.
