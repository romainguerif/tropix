#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
clarisse2usd  --  Convertit un .project Clarisse en .usda pensé pour Octane.

Approche : on lit le .project (source unique, tout y est décrit en texte),
on construit notre propre USD. L'exporteur USD de Clarisse n'est pas utilisé.

Premiere passe : geometrie (refs absolues), cameras, lights (Rect/Dome).
Materiaux : passe ulterieure.
"""

import sys
import os
import re
import math
import argparse

# ----------------------------------------------------------------------------
# REGLAGES CALIBRABLES (formule + facteur global, ajustables ici)
# ----------------------------------------------------------------------------
LIGHT_INTENSITY_GLOBAL = 1.0      # facteur global applique a TOUTES les lights
DOME_INTENSITY_GLOBAL  = 1.0      # facteur global pour les env/dome lights

def clarisse_light_to_usd_intensity(intensity, exposure):
    """Formule de depart : intensity * 2^exposure, * facteur global.
    A calibrer apres le 1er rendu Octane (un seul nombre a bouger)."""
    return intensity * (2.0 ** exposure) * LIGHT_INTENSITY_GLOBAL


# ----------------------------------------------------------------------------
# TOKENIZER / PARSER DU .project
# ----------------------------------------------------------------------------
class Node:
    """Un bloc Clarisse : Type { name "..."  attr val ...  sous-blocs }"""
    __slots__ = ("type", "attrs", "children")
    def __init__(self, ntype):
        self.type = ntype
        self.attrs = {}          # nom -> liste de tokens (str)
        self.children = []       # liste de Node

    @property
    def name(self):
        v = self.attrs.get("name")
        return v[0] if v else None

    def find_all(self, ntype, out=None):
        if out is None:
            out = []
        for c in self.children:
            if c.type == ntype:
                out.append(c)
            c.find_all(ntype, out)
        return out


_TOKEN_RE = re.compile(r'"(?:[^"\\]|\\.)*"|\{|\}|[^\s{}]+')

def tokenize(text):
    for m in _TOKEN_RE.finditer(text):
        tok = m.group(0)
        yield tok


def unquote(tok):
    if len(tok) >= 2 and tok[0] == '"' and tok[-1] == '"':
        return tok[1:-1]
    return tok


def parse_project(text):
    """Retourne un Node racine virtuel contenant les blocs top-level."""
    # On retire les lignes de commentaires #... (metadata non structurante)
    # mais on garde les # internes seulement en debut de ligne.
    lines = []
    for ln in text.splitlines():
        s = ln.lstrip()
        if s.startswith("#"):
            continue
        lines.append(ln)
    clean = "\n".join(lines)

    toks = list(tokenize(clean))
    pos = 0
    n = len(toks)
    root = Node("__root__")
    stack = [root]

    while pos < n:
        tok = toks[pos]

        if tok == "}":
            if len(stack) > 1:
                stack.pop()
            pos += 1
            continue

        # Un identifiant suivi de '{' => nouveau bloc typé
        if pos + 1 < n and toks[pos + 1] == "{":
            node = Node(tok)
            stack[-1].children.append(node)
            stack.append(node)
            pos += 2
            continue

        # Sinon : attribut  =  nom suivi de valeurs jusqu'au prochain
        # identifiant-de-bloc / '}' / nom-d'attribut.
        attr_name = tok
        pos += 1
        values = []
        while pos < n:
            t = toks[pos]
            if t == "{" or t == "}":
                break
            if pos + 1 < n and toks[pos + 1] == "{":
                break  # debut d'un sous-bloc
            # Heuristique : un token "nu" (non quote, non numerique) qui
            # suit au moins une valeur peut etre un nouvel attribut.
            if values and _looks_like_attr_name(t, toks, pos):
                break
            values.append(t)
            pos += 1
        stack[-1].attrs[attr_name] = values

    return root


_NUM_RE = re.compile(r'^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$')

def _looks_like_attr_name(tok, toks, pos):
    """Token nu, alphabetique, qui demarre une nouvelle paire attribut."""
    if tok.startswith('"'):
        return False
    if _NUM_RE.match(tok):
        return False
    if tok in ("yes", "no", "<empty>"):
        return False
    # mots-cles d'attributs connus = lettres/underscore
    return bool(re.match(r'^[A-Za-z_][A-Za-z0-9_]*$', tok))


def fnum(node, attr, default=0.0, idx=0):
    v = node.attrs.get(attr)
    if not v or idx >= len(v):
        return default
    try:
        return float(v[idx])
    except ValueError:
        return default

def fstr(node, attr, default="", idx=0):
    v = node.attrs.get(attr)
    if not v or idx >= len(v):
        return default
    return unquote(v[idx])


# ----------------------------------------------------------------------------
# GENERATEUR .usda
# ----------------------------------------------------------------------------
def sanitize(name):
    s = re.sub(r'[^A-Za-z0-9_]', '_', name or "unnamed")
    if s and s[0].isdigit():
        s = "_" + s
    return s or "unnamed"


def xform_block(translate, rotate, scale=None, indent="        "):
    """rotate Clarisse = degres XYZ. translate = m. Ordre T,R,(S)."""
    lines = []
    order = []
    tx, ty, tz = translate
    lines.append(f'{indent}double3 xformOp:translate = ({tx}, {ty}, {tz})')
    order.append("xformOp:translate")
    rx, ry, rz = rotate
    lines.append(f'{indent}float3 xformOp:rotateXYZ = ({rx}, {ry}, {rz})')
    order.append("xformOp:rotateXYZ")
    if scale is not None:
        sx, sy, sz = scale
        lines.append(f'{indent}float3 xformOp:scale = ({sx}, {sy}, {sz})')
        order.append("xformOp:scale")
    ostr = ", ".join(f'"{o}"' for o in order)
    lines.append(f'{indent}uniform token[] xformOpOrder = [{ostr}]')
    return "\n".join(lines)


def gen_usda(root, project_path):
    out = []
    out.append('#usda 1.0')
    out.append('(')
    out.append('    upAxis = "Y"')
    out.append('    metersPerUnit = 1')
    out.append('    defaultPrim = "World"')
    out.append(')')
    out.append('')
    out.append('def Xform "World"')
    out.append('{')

    # --- GEOMETRIE : GeometryBundleAlembic / GeometryPolyfile ---
    geos = root.find_all("GeometryBundleAlembic") + root.find_all("GeometryPolyfile")
    for g in geos:
        if (g.attrs.get("disabled", ["no"])[0]) == "yes":
            continue
        fn = fstr(g, "filename")
        if not fn:
            continue
        pname = sanitize(g.name or os.path.basename(fn))
        fn_usd = fn.replace("\\", "/")
        out.append(f'    def Xform "{pname}" (')
        out.append(f'        prepend references = @{fn_usd}@')
        out.append('    )')
        out.append('    {')
        out.append('    }')

    # --- CAMERAS : CameraPerspective / CameraPerspectiveAdvanced ---
    cams = root.find_all("CameraPerspective") + root.find_all("CameraPerspectiveAdvanced")
    for c in cams:
        cname = sanitize(c.name or "camera")
        tr = (fnum(c, "translate", 0, 0), fnum(c, "translate", 0, 1), fnum(c, "translate", 0, 2))
        ro = (fnum(c, "rotate", 0, 0), fnum(c, "rotate", 0, 1), fnum(c, "rotate", 0, 2))
        fov = fnum(c, "field_of_view", 35)
        fstop = fnum(c, "f_stop", 5.6)
        ap = 36.0
        focal = (ap / 2.0) / math.tan(math.radians(fov) / 2.0) if fov > 0 else 50.0
        out.append(f'    def Camera "{cname}"')
        out.append('    {')
        out.append(f'        float focalLength = {focal:.4f}')
        out.append(f'        float horizontalAperture = {ap}')
        out.append(f'        float verticalAperture = {ap}')
        out.append(f'        float fStop = {fstop}')
        out.append(xform_block(tr, ro))
        out.append('    }')

    # --- LIGHTS : LightPhysicalPlane -> RectLight ---
    planes = root.find_all("LightPhysicalPlane")
    for li, lp in enumerate(planes):
        lname = sanitize(lp.name or f"plane_{li}")
        tr = (fnum(lp, "translate", 0, 0), fnum(lp, "translate", 0, 1), fnum(lp, "translate", 0, 2))
        ro = (fnum(lp, "rotate", 0, 0), fnum(lp, "rotate", 0, 1), fnum(lp, "rotate", 0, 2))
        sc = (fnum(lp, "scale", 1, 0), fnum(lp, "scale", 1, 1), fnum(lp, "scale", 1, 2))
        inten = fnum(lp, "intensity", 1)
        expo = fnum(lp, "exposure", 0)
        usd_i = clarisse_light_to_usd_intensity(inten, expo)
        col = (1, 1, 1)
        out.append(f'    def RectLight "L_{lname}"')
        out.append('    {')
        out.append(f'        float inputs:width = {abs(sc[0]) if sc[0] else 1.0}')
        out.append(f'        float inputs:height = {abs(sc[1]) if sc[1] else 1.0}')
        out.append(f'        float inputs:intensity = {usd_i:.6f}')
        out.append(f'        color3f inputs:color = ({col[0]}, {col[1]}, {col[2]})')
        out.append('        bool inputs:normalize = 1')
        out.append(xform_block(tr, ro))
        out.append('    }')

    # --- ENV LIGHTS : LightPhysicalEnvironment -> DomeLight ---
    envs = root.find_all("LightPhysicalEnvironment")
    for ei, ev in enumerate(envs):
        ename = sanitize(ev.name or f"ibl_{ei}")
        ro = (fnum(ev, "rotate", 0, 0), fnum(ev, "rotate", 0, 1), fnum(ev, "rotate", 0, 2))
        out.append(f'    def DomeLight "ENV_{ename}"')
        out.append('    {')
        out.append(f'        float inputs:intensity = {DOME_INTENSITY_GLOBAL}')
        out.append(f'        float3 xformOp:rotateXYZ = ({ro[0]}, {ro[1]}, {ro[2]})')
        out.append('        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]')
        out.append('    }')

    out.append('}')
    out.append('')
    return "\n".join(out), {
        "geos": len(geos), "cams": len(cams),
        "planes": len(planes), "envs": len(envs),
    }


def main():
    ap = argparse.ArgumentParser(description="Clarisse .project -> .usda (pour Octane)")
    ap.add_argument("project", help="chemin du .project Clarisse")
    ap.add_argument("-o", "--output", help="chemin de sortie .usda")
    args = ap.parse_args()

    with open(args.project, "r", encoding="utf-8", errors="surrogateescape") as f:
        text = f.read()

    root = parse_project(text)
    usda, stats = gen_usda(root, args.project)

    out_path = args.output or os.path.splitext(args.project)[0] + ".usda"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(usda)

    print(f"OK -> {out_path}")
    print(f"  geometries : {stats['geos']}")
    print(f"  cameras    : {stats['cams']}")
    print(f"  rect lights: {stats['planes']}")
    print(f"  dome lights: {stats['envs']}")


if __name__ == "__main__":
    main()
