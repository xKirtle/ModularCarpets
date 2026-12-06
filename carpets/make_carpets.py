"""
Valheim carpet generator: meshes + per-piece textures.

Meshes (exported as FBX for Unity):
  * Carpet_Floor_2x2   flat 2 x 2 m tile (every floor kind except the reducer)
  * Carpet_Floor_4x2   flat 4 x 2 m tile (centred wide-to-narrow reducer)
  * Carpet_Stair       runner for stone / grausten / black marble stairs (2 m wide); wider
                       staircases combine the edge / fill variants, one per stair

Textures: every pattern in designs/<name>/ provides colour-role masks (encoding: see
designs/make_designs.py), which the mod paints in the player's chosen colour at runtime:
  * field.png    tileable middle pattern; its size sets the repeat (PX_PER_M px = 1 m),
                 which must divide 1 m so stairs and floors line up
  * border.png   the ribbon's cross-section: column 0 is the carpet's outer edge, the image
                 width is the border width, and the height must be PX_PER_M (repeats every 1 m)
  * noise.png    1 m fibre texture (brightness)
and gets one composed mask per piece kind: carpet_<pattern>__<kind>.png, plus
carpet_<pattern>__noise.png. Colours come from designs/palettes.txt.

Run (no separate Python install needed; Blender bundles its own):
    blender --background --factory-startup --python make_carpets.py

Coordinates: geometry is defined in *Unity piece space* (x = width, y = up, z = depth; the stair
climbs toward -z like the vanilla stair prefabs) and converted by unity_to_blender().
Texture space: u = 0 at x = -hx (west), v = 0 at z = +hz (front/south), v = 1 at z = -hz (north).
"""
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

# ---------------------------------------------------------------- parameters
GAP = 0.004          # lift above the surface underneath (prevents z-fighting)
THICK = 0.012        # carpet thickness
UV_METERS = 2.0      # V: one texture repeat per 2 m of carpet length
V_SNAP = 0.5         # piece V lengths snap to this; textures repeat every 0.5 V = 1 m
STEPS, RISE, RUN = 8, 0.125, 0.25   # vanilla stone_stair profile
NOSE_R, NOSE_SEGS = 0.02, 4         # rounded fold over each step nose
PX_PER_M = 256       # texture density of composed piece textures

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DESIGNS = os.path.join(REPO, "designs")
PREVIEW_DESIGN = "jarl"      # pattern shown in the 3D previews (falls back to the first one)
PREVIEW_PALETTE = "redjute"  # ...in this colour (palettes.txt id)
DOC_STAIRS = (32.0, 36.0, 38.0, 40.0)   # README stairs render: single stair x, then three side by side
DOC_STAIRS_SHOT = ((36.0, 7.0, 13.0), (36.0, 0.2, 0.3), 30)   # camera position, target, lens (mm)

# Each piece kind is described by the outline of the whole carpet around it, in tile space:
# the tile's own closed edges plus the edges of carpet that continues beyond it. The ribbon is
# drawn wherever a texel lies within ribbon width of that outline (L-infinity distance), which
# mitres convex corners and wraps concave ones automatically.
# V(x, z0, z1): outline edge along z at x;  H(z, x0, x1): outline edge along x at z.
# Directions: W/E = -x/+x, S = front (+z, v = 0), N = back (-z, v = 1).
INF = 50.0


def V(x, z0, z1):
    return ("V", x, z0, z1)


def H(z, x0, x1):
    return ("H", z, x0, x1)


KINDS = {
    # 2 x 2 m
    "straight": ((1, 1), [V(-1, -INF, INF), V(1, -INF, INF)]),
    "end":      ((1, 1), [V(-1, -1, INF), V(1, -1, INF), H(-1, -1, 1)]),
    "corner":   ((1, 1), [V(-1, -1, INF), H(-1, -1, INF), V(1, 1, INF), H(1, 1, INF)]),
    "tee":      ((1, 1), [V(-1, -INF, INF), V(1, -INF, -1), H(-1, 1, INF), V(1, 1, INF), H(1, 1, INF)]),
    "cross":    ((1, 1), [V(1, -INF, -1), H(-1, 1, INF), V(1, 1, INF), H(1, 1, INF),
                          V(-1, -INF, -1), H(-1, -INF, -1), V(-1, 1, INF), H(1, -INF, -1)]),
    # Modular 2 x 2 pieces for carpets several columns wide (carpet continues past open sides,
    # including diagonally, so open corners get no inner square)
    "edge":          ((1, 1), [V(-1, -INF, INF)]),
    "edge_mirror":   ((1, 1), [V(1, -INF, INF)]),        # stairs can't rotate: E-side edge
    "fill":          ((1, 1), []),
    "outer_corner":  ((1, 1), [V(-1, -1, INF), H(-1, -1, INF)]),
    # edge whose neighbouring column ends here while this column carries on (offset narrowing,
    # T-splits): inner corner at the NE / SE corner
    "edge_inner_ne": ((1, 1), [V(-1, -INF, INF), V(1, -INF, -1), H(-1, 1, INF)]),
    "edge_inner_se": ((1, 1), [V(-1, -INF, INF), V(1, 1, INF), H(1, 1, INF)]),
    # fill whose diagonal neighbour is missing (inside of an L-shaped rug): inner corner at NE only
    "fill_inner":    ((1, 1), [V(1, -INF, -1), H(-1, 1, INF)]),
    # 4 x 2 m: two columns coming from the S side narrow to a centred regular carpet leaving N
    "reducer": ((2, 1), [V(-2, -1, INF), V(2, -1, INF), H(-1, -2, -1), H(-1, 1, 2),
                         V(-1, -INF, -1), V(1, -INF, -1)]),
}


def out_dir():
    argv = sys.argv
    if "--" in argv:
        rest = argv[argv.index("--") + 1:]
        if "--out" in rest:
            return os.path.abspath(rest[rest.index("--out") + 1])
    return HERE


def unity_to_blender(x, y, z):
    # Blender FBX export with axis_forward='-Z', axis_up='Y' maps Blender +Y -> FBX -Z and
    # Blender +Z -> FBX +Y; Unity then mirrors X on import, so X is pre-mirrored here.
    # Verified in Unity: snap points and texture left/right land on the correct side.
    return Vector((-x, -z, y))


# ---------------------------------------------------------------- profiles
# A profile is a polyline of (z, y) points along the surface the carpet lies on,
# in the direction of travel. The carpet is offset along the outward normal.

def stair_profile():
    """Return (points, smooth_flags): smooth_flags[i] is True on rounded-nose points."""
    pts, smooth = [(1.0, 0.0)], [False]
    for n in range(1, STEPS + 1):
        zf, y = 1.0 - RUN * (n - 1), RISE * n          # front edge / top of step n
        cz, cy = zf - NOSE_R, y - NOSE_R
        for k in range(NOSE_SEGS + 1):
            a = (math.pi / 2) * k / NOSE_SEGS
            pts.append((cz + NOSE_R * math.cos(a), cy + NOSE_R * math.sin(a)))
            smooth.append(True)
        pts.append((zf - RUN, y))                     # back of the tread (inner corner)
        smooth.append(False)
    return pts, smooth


def floor_profile():
    return [(1.0, 0.0), (-1.0, 0.0)], [False, False]


def seg_normal(p, q):
    dz, dy = q[0] - p[0], q[1] - p[1]
    length = math.hypot(dz, dy)
    return (dy / length, -dz / length)


def offset(pts, d):
    """Offset a polyline by d along its outward normal (mitred corners)."""
    out = []
    for i, p in enumerate(pts):
        ns = []
        if i > 0:
            ns.append(seg_normal(pts[i - 1], p))
        if i < len(pts) - 1:
            ns.append(seg_normal(p, pts[i + 1]))
        nz, ny = sum(n[0] for n in ns), sum(n[1] for n in ns)
        length = math.hypot(nz, ny)
        nz, ny = nz / length, ny / length
        s = d / (nz * ns[0][0] + ny * ns[0][1])
        out.append((p[0] + nz * s, p[1] + ny * s))
    return out


# ---------------------------------------------------------------- mesh builder
def build_carpet(name, prof, smooth_flags, width, collection):
    inner, outer = offset(prof, GAP), offset(prof, GAP + THICK)
    hx = width / 2
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    def vert(x, zy):
        return bm.verts.new(unity_to_blender(x, zy[1], zy[0]))

    oL = [vert(-hx, p) for p in outer]
    oR = [vert(hx, p) for p in outer]
    iL = [vert(-hx, p) for p in inner]
    iR = [vert(hx, p) for p in inner]

    # V follows the walked length of the top surface, so the pattern flows over each fold.
    s = [0.0]
    for a, b in zip(outer, outer[1:]):
        s.append(s[-1] + math.dist(a, b))
    # Snap the total V length to a multiple of V_SNAP so the pattern lines up where
    # the next piece starts (stair -> 1.5 repeats).
    raw = s[-1] / UV_METERS
    snapped = max(V_SNAP, round(raw / V_SNAP) * V_SNAP)
    s = [x * snapped / raw for x in s]
    print(f"[carpets] {name}: V length {raw:.4f} -> {snapped} ({(snapped / raw - 1) * 100:+.2f}% stretch)")
    tu = THICK / width

    def face(verts, uvs, hint, smooth):
        f = bm.faces.new(verts)
        f.normal_update()
        if f.normal.dot(hint) < 0:
            f.normal_flip()
        lookup = dict(zip(verts, uvs))
        for loop in f.loops:
            loop[uv_layer].uv = lookup[loop.vert]
        f.smooth = smooth
        return f

    for i in range(len(outer) - 1):
        n = seg_normal(prof[i], prof[i + 1])
        hint = unity_to_blender(0, n[1], n[0])
        v0, v1 = s[i] / UV_METERS, s[i + 1] / UV_METERS
        face([oL[i], oR[i], oR[i + 1], oL[i + 1]], [(0, v0), (1, v0), (1, v1), (0, v1)], hint, True)
        face([iL[i], oL[i], oL[i + 1], iL[i + 1]], [(0, v0), (tu, v0), (tu, v1), (0, v1)], unity_to_blender(-1, 0, 0), False)
        face([oR[i], iR[i], iR[i + 1], oR[i + 1]], [(1 - tu, v0), (1, v0), (1, v1), (1 - tu, v1)], unity_to_blender(1, 0, 0), False)

    def travel(a, b):
        return unity_to_blender(0, b[1] - a[1], b[0] - a[0]).normalized()

    tv = THICK / UV_METERS
    face([iL[0], iR[0], oR[0], oL[0]], [(0, 0), (1, 0), (1, tv), (0, tv)], -travel(prof[0], prof[1]), False)
    ve = s[-1] / UV_METERS
    face([iL[-1], iR[-1], oR[-1], oL[-1]], [(0, ve), (1, ve), (1, ve - tv), (0, ve - tv)], travel(prof[-2], prof[-1]), False)

    # Hard edges everywhere except across the rounded step noses.
    for e in bm.edges:
        e.smooth = False
    for i, sm in enumerate(smooth_flags):
        edge = bm.edges.get((oL[i], oR[i]))
        if sm and edge:
            edge.smooth = True

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def add_snappoints(parent, points, collection):
    """Empties exported as child GameObjects; the Unity builder tags them 'snappoint'.

    Names use Valheim's localization tokens like vanilla pieces do ("$hud_snappoint_top 1"),
    so the in-game snap point selector shows "Top 1", "Corner 2", ...
    """
    for name, (x, y, z) in points:
        e = bpy.data.objects.new(name, None)
        if e.name != name:
            raise RuntimeError(f"snap point name clash: {name} became {e.name}")
        e.empty_display_type = "SPHERE"
        e.empty_display_size = 0.08
        e.location = unity_to_blender(x, y, z)
        e.parent = parent
        collection.objects.link(e)


def release_snap_names(obj):
    """Blender object names are file-global: rename exported snap points so the next mesh can reuse them."""
    for child in obj.children:
        child.name = f"{obj.name}|{child.name}"


def numbered(token, xs, y, z):
    return [(f"{token} {i + 1}", (x, y, z)) for i, x in enumerate(xs)]


def floor_snaps(hx):
    corners = [(f"$hud_snappoint_corner {i + 1}", p) for i, p in
               enumerate([(-hx, 0.0, 1.0), (hx, 0.0, 1.0), (-hx, 0.0, -1.0), (hx, 0.0, -1.0)])]
    if hx <= 1:
        return corners
    # wide tiles: also every metre along the long edges, so regular carpets attach centred or offset
    edge = [(-1.0, 1.0), (1.0, 1.0), (-1.0, -1.0), (1.0, -1.0)]
    return (corners
            + [(f"$hud_snappoint_edge {i + 1}", (x, 0.0, z)) for i, (x, z) in enumerate(edge)]
            + [(f"$hud_snappoint_edge $hud_snappoint_center {i + 1}", (0.0, 0.0, z)) for i, z in enumerate((1.0, -1.0))])


def stair_snaps(hx):
    # Only bottom-front and top-back. The vanilla stair also has "inner" points at the foot of
    # its back; copying them made auto-snap pair our inner point with the stair's top (+1 m).
    xs = [-hx, hx]
    return numbered("$hud_snappoint_bottom", xs, 0.0, 1.0) + numbered("$hud_snappoint_top", xs, 1.0, -1.0)


# ---------------------------------------------------------------- images
def load_rgba(path):
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    arr = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)   # row 0 = bottom
    bpy.data.images.remove(img)
    return arr


def save_rgba(arr, path):
    h, w = arr.shape[:2]
    img = bpy.data.images.new(os.path.basename(path), w, h, alpha=True)
    img.pixels.foreach_set(np.ascontiguousarray(arr, dtype=np.float32).ravel())
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    return img



def compose(field, border, kind):
    """Compose a piece texture: field everywhere, ribbon within ribbon width of the outline."""
    (hx, hz), outline = KINDS[kind]
    W, H = int(2 * hx * PX_PER_M), int(2 * hz * PX_PER_M)
    bw = border.shape[1] / PX_PER_M                  # ribbon width in metres
    u, v = np.meshgrid((np.arange(W) + 0.5) / W, (np.arange(H) + 0.5) / H)
    x, z = -hx + u * 2 * hx, hz - v * 2 * hz         # world position of each texel

    fh, fw = field.shape[:2]
    fx = np.floor(np.mod(x * PX_PER_M, fw)).astype(int)
    fz = np.floor(np.mod(z * PX_PER_M, fh)).astype(int)
    out = field[fz, fx].copy()

    cross = np.full(x.shape, np.inf)                 # distance from the outline (0 = outer edge)
    alg = np.zeros(x.shape)                          # position along the nearest outline edge
    for axis, c, a0, a1 in outline:
        perp, pos = (np.abs(x - c), z) if axis == "V" else (np.abs(z - c), x)
        d = np.maximum(perp, np.maximum(np.maximum(a0 - pos, pos - a1), 0.0))
        m = d < cross
        cross[m], alg[m] = d[m], pos[m]

    m = cross < bw
    bc = np.clip(np.floor(cross[m] * PX_PER_M).astype(int), 0, border.shape[1] - 1)
    ba = np.floor(np.mod(alg[m] * PX_PER_M, border.shape[0])).astype(int)
    out[m] = border[ba, bc]
    return out


def to_code(arr):
    """Mask image (greyscale, value = code / 255) -> int codes."""
    return np.round(arr[..., 0] * 255).astype(np.int32)


def check_symmetry(pattern, field, border):
    """Warn about patterns that show seams once pieces are rotated.

    Pieces are rotated in 90-degree steps around the tile centre, which lies on a field repeat
    boundary, so the field must look the same mirrored and turned by 90 degrees. Straight pieces
    can also be laid either way round, so the border must read the same in both directions
    along its length. Masks have no noise, so this compares codes directly.
    """
    def differs(a, b):
        return np.mean(a != b) > 0.01
    problems = []
    if differs(field, field[:, ::-1]) or differs(field, field[::-1]):
        problems.append("field.png is not mirror-symmetric")
    if field.shape[0] == field.shape[1] and differs(field, field.T):
        problems.append("field.png changes when turned 90 degrees")
    if differs(border, border[::-1]):
        problems.append("border.png is not symmetric along its length")
    for p in problems:
        print(f"[carpets] WARNING pattern '{pattern}': {p}; rotated pieces will show seams")


def load_palettes():
    """designs/palettes.txt -> [(id, item, label, [ground, deep, motif, accent] as sRGB floats)]."""
    out = []
    with open(os.path.join(DESIGNS, "palettes.txt"), encoding="utf-8") as fh:
        for line in fh:
            t = line.split("#", 1)[0].split()
            if not t:
                continue
            cols = [np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)], np.float32) for h in t[-4:]]
            out.append((t[0], t[1], " ".join(t[2:-4]), cols))
    return out


def colourise(code, noise, colours):
    """Paint a mask in a palette, exactly like the mod does at runtime (CarpetPainter.cs)."""
    role, shade = code // 64, (code % 64) / 32.0
    h, w = code.shape
    fibre = noise[np.arange(h)[:, None] % noise.shape[0], np.arange(w)[None, :] % noise.shape[1]]
    rgb = np.stack(colours)[role] * (shade * fibre)[..., None]
    out = np.ones((h, w, 4), np.float32)
    out[..., :3] = np.clip(rgb, 0.0, 1.0)
    return out


def build_textures(out):
    """Writes the mask textures; returns {kind: blender image} of a coloured preview pattern."""
    tex_dir = os.path.join(out, "export", "textures")
    prev_dir = os.path.join(out, "export", "preview")
    for d in (tex_dir, prev_dir):
        os.makedirs(d, exist_ok=True)
        for old in os.listdir(d):                    # drop kinds/patterns that no longer exist
            if old.endswith(".png"):
                os.remove(os.path.join(d, old))
    palettes = load_palettes()
    preview_colours = next((p[3] for p in palettes if p[0] == PREVIEW_PALETTE), palettes[0][3])
    preview, sheet = {}, {}
    for pattern in sorted(os.listdir(DESIGNS)):
        src = os.path.join(DESIGNS, pattern)
        if not os.path.isfile(os.path.join(src, "field.png")):   # e.g. __pycache__
            continue
        field, border = load_rgba(os.path.join(src, "field.png")), load_rgba(os.path.join(src, "border.png"))
        noise = load_rgba(os.path.join(src, "noise.png"))
        if border.shape[0] != PX_PER_M:
            raise ValueError(f"{pattern}/border.png must be {PX_PER_M} px tall (1 m repeat)")
        if (PX_PER_M % field.shape[0]) or (PX_PER_M % field.shape[1]):
            raise ValueError(f"{pattern}/field.png size must divide {PX_PER_M} px (repeat must divide 1 m)")
        if noise.shape[:2] != (PX_PER_M, PX_PER_M):
            raise ValueError(f"{pattern}/noise.png must be {PX_PER_M} x {PX_PER_M} px")
        check_symmetry(pattern, to_code(field), to_code(border))
        save_rgba(noise, os.path.join(tex_dir, f"carpet_{pattern}__noise.png"))
        fibre = noise[..., 0] + 0.5
        composed = {}
        for kind in KINDS:
            mask = compose(field, border, kind)
            save_rgba(mask, os.path.join(tex_dir, f"carpet_{pattern}__{kind}.png"))
            composed[kind] = to_code(mask)
            if pattern == PREVIEW_DESIGN or kind not in preview:
                preview[kind] = save_rgba(colourise(composed[kind], fibre, preview_colours),
                                          os.path.join(prev_dir, f"{pattern}__{kind}.png"))
        sheet[pattern] = (composed, fibre)
        print(f"[carpets] pattern '{pattern}': {len(KINDS)} masks")
    if not sheet:
        raise RuntimeError(f"no patterns in {DESIGNS}: run designs/make_designs.py or add one")
    design_sheet(sheet, palettes, os.path.join(out, "preview_designs.png"))
    docs = os.path.join(REPO, "docs", "patterns")         # the README's pattern gallery
    os.makedirs(docs, exist_ok=True)
    for old in os.listdir(docs):
        if old.endswith(".png") and old[:-4] not in sheet:
            os.remove(os.path.join(docs, old))
    for pattern in sheet:
        pattern_sheet(sheet[pattern], palettes, os.path.join(docs, f"{pattern}.png"),
                      os.path.join(label_dir(out), "patterns", f"{pattern}.txt"))
    pieces = os.path.join(REPO, "docs", "pieces")          # the README's pieces section
    os.makedirs(pieces, exist_ok=True)
    piece_docs(sheet.get(PREVIEW_DESIGN, next(iter(sheet.values()))), preview_colours, pieces,
               os.path.join(label_dir(out), "pieces"))
    return preview


def label_dir(out):
    """Label text for the docs/ images: <folder>/<image>.txt (read by carpets/label_sheets.ps1)."""
    return os.path.join(out, "export", "doc_labels")


# Swatch per pattern and palette, in 2 m tiles (gx east, gy north): a 3 x 3 room rug from the
# modular pieces. k = quarter turns clockwise.
SHEET_TILES = {
    (0, 2): ("outer_corner", 0), (1, 2): ("edge", 1), (2, 2): ("outer_corner", 1),
    (0, 1): ("edge", 0), (1, 1): ("fill", 0), (2, 1): ("edge", 2),
    (0, 0): ("outer_corner", 3), (1, 0): ("edge", 3), (2, 0): ("outer_corner", 2),
}


# Pattern sheets: colours per row, px above each rug for its label, px between rugs. Two large rugs
# per row, so a README column shows them barely scaled: shrunk much further, browsers turn fine
# repeats (twill, hail) into moire bands.
SHEET_COLS, SHEET_LABEL, SHEET_GAP = 2, 64, 48


def pattern_sheet(entry, palettes, path, labels_path, px_per_m=128):
    """One pattern as a 3 x 3 room rug in every colour, large enough to judge the motif. Colour
    names go above each rug, via labels_path (drawn by carpets/label_sheets.ps1, run by build.ps1)."""
    composed, fibre = entry
    s = PX_PER_M // px_per_m
    t, gap = 2 * px_per_m, SHEET_GAP
    cell_px = 3 * t
    rows = (len(palettes) + SHEET_COLS - 1) // SHEET_COLS
    H = rows * (cell_px + SHEET_LABEL + gap) + gap
    img = np.full((H, SHEET_COLS * (cell_px + gap) + gap, 4), 0.30, np.float32)
    img[..., 3] = 1.0
    labels = []
    for j, (_, item, label, colours) in enumerate(palettes):
        r, col = divmod(j, SHEET_COLS)
        top = gap + r * (cell_px + SHEET_LABEL + gap) + SHEET_LABEL      # from the top of the image
        y0 = H - top - cell_px                                         # row 0 is the bottom
        x0 = gap + col * (cell_px + gap)
        for (gx, gy), (kind, k) in SHEET_TILES.items():
            a = colourise(composed[kind], fibre, colours)
            small = a.reshape(a.shape[0] // s, s, a.shape[1] // s, s, 4).mean(axis=(1, 3))
            img[y0 + gy * t:y0 + (gy + 1) * t, x0 + gx * t:x0 + (gx + 1) * t] = np.rot90(small, k)
        labels.append((x0, top - SHEET_LABEL + 4, "heading", label))
        labels.append((x0, top - SHEET_LABEL + 34, "subheading", item))
    save_rgba(img, path)
    write_labels(labels_path, labels)


def design_sheet(sheet, palettes, path, px_per_m=32):
    """Top-down swatch grid: one row per pattern (alphabetical from the top), one column per
    palette (palettes.txt order from the left)."""
    s = PX_PER_M // px_per_m
    t, gap = 2 * px_per_m, px_per_m // 2
    cell_px = 3 * t
    names = sorted(sheet)
    img = np.full((len(names) * (cell_px + gap) + gap, len(palettes) * (cell_px + gap) + gap, 4), 0.35, np.float32)
    img[..., 3] = 1.0
    for i, name in enumerate(names):
        composed, fibre = sheet[name]
        y0 = gap + (len(names) - 1 - i) * (cell_px + gap)   # row 0 is the bottom of the image
        for j, (_, _, _, colours) in enumerate(palettes):
            x0 = gap + j * (cell_px + gap)
            for (gx, gy), (kind, k) in SHEET_TILES.items():
                a = colourise(composed[kind], fibre, colours)
                small = a.reshape(a.shape[0] // s, s, a.shape[1] // s, s, 4).mean(axis=(1, 3))
                img[y0 + gy * t:y0 + (gy + 1) * t, x0 + gx * t:x0 + (gx + 1) * t] = np.rot90(small, k)
    save_rgba(img, path)


# ---------------------------------------------------------------- README: pieces
# Hammer names of the floor pieces (CarpetsPlugin.Variants), for the labels.
PIECE_LABELS = {
    "straight": "carpet", "end": "carpet end", "corner": "carpet corner", "tee": "carpet T-junction",
    "cross": "carpet crossing", "edge": "carpet edge", "outer_corner": "carpet outer corner",
    "edge_inner_se": "carpet edge, inner corner left", "edge_inner_ne": "carpet edge, inner corner right",
    "fill": "carpet fill", "fill_inner": "carpet fill, inner corner", "reducer": "wide-to-narrow reducer",
}
PIECE_ROWS = [
    ("Shaped pieces", ["straight", "end", "corner", "tee", "cross"]),
    ("Modular pieces: combine them into carpets of any width", ["edge", "outer_corner", "edge_inner_se", "edge_inner_ne", "fill", "fill_inner"]),
    ("Reducer: two columns into one", ["reducer"]),
]
# Assembly examples: (caption, {(gx, gy): (kind, k)}), 2 m tiles, gx east, gy north, k = quarter
# turns clockwise (the yaw / 90 of build_preview). Same layouts as the 3D preview scene.
ASSEMBLY = [
    ("A rug of any size", {
        (0, 2): ("outer_corner", 0), (1, 2): ("edge", 1), (2, 2): ("outer_corner", 1),
        (0, 1): ("edge", 0), (1, 1): ("fill", 0), (2, 1): ("edge", 2),
        (0, 0): ("outer_corner", 3), (1, 0): ("edge", 3), (2, 0): ("outer_corner", 2)}),
    ("Turning a corner", {
        (0, 2): ("outer_corner", 0), (1, 2): ("outer_corner", 1),
        (0, 1): ("edge", 0), (1, 1): ("fill_inner", 0), (2, 1): ("outer_corner", 1),
        (0, 0): ("outer_corner", 3), (1, 0): ("edge", 3), (2, 0): ("outer_corner", 2)}),
    ("Narrowing to one column", {
        (0, 0): ("outer_corner", 3), (1, 0): ("outer_corner", 2),
        (0, 1): ("edge", 0), (1, 1): ("edge", 2),
        (0, 2): ("edge_inner_ne", 0), (1, 2): ("outer_corner", 1),
        (0, 3): ("straight", 0), (0, 4): ("end", 0)}),
    ("Narrowing, centred", {
        (0, 0): ("outer_corner", 3), (1, 0): ("outer_corner", 2),
        (0, 1): ("edge", 0), (1, 1): ("edge", 2),
        (0, 2): ("reducer", 0), (0.5, 3): ("straight", 0), (0.5, 4): ("end", 0)}),
]
ASSEMBLY_TAGS = {"straight": "carpet", "end": "end", "edge": "edge", "outer_corner": "outer corner",
                 "fill": "fill", "fill_inner": "fill inner corner", "edge_inner_ne": "inner corner right", "reducer": "reducer"}


def write_labels(path, labels):
    """Text for carpets/label_sheets.ps1: one 'x|y|style|text' line per label, y from the top."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for x, y, style, text in labels:
            fh.write(f"{int(x)}|{int(y)}|{style}|{text}\n")


def piece_docs(entry, colours, docs, label_dir, px_per_m=64):
    """README images of the floor pieces: pieces.png (every piece on its own) and assembly.png
    (modular pieces put together, seams outlined). Labels go to label_dir for label_sheets.ps1."""
    composed, fibre = entry
    s = PX_PER_M // px_per_m
    t = 2 * px_per_m

    def tile(kind, k=0):
        a = colourise(composed[kind], fibre, colours)
        return np.rot90(a.reshape(a.shape[0] // s, s, a.shape[1] // s, s, 4).mean(axis=(1, 3)), k)

    def canvas(h, w):
        img = np.full((h, w, 4), 0.30, np.float32)
        img[..., 3] = 1.0
        return img

    # pieces.png: one row per group, title above, hammer name below each piece
    gap, title, name = 40, 34, 40
    most = max(len(kinds) for _, kinds in PIECE_ROWS)
    W = most * t + (most + 1) * gap
    H = len(PIECE_ROWS) * (title + t + name) + gap
    img, labels = canvas(H, W), []
    top = gap // 2
    for heading, kinds in PIECE_ROWS:
        labels.append((gap, top + 6, "title", heading))
        x = gap
        for kind in kinds:
            a = tile(kind)
            h, w = a.shape[:2]
            y0 = H - (top + title) - h                       # row 0 is the bottom of the image
            img[y0:y0 + h, x:x + w] = a
            for i, line in enumerate(PIECE_LABELS[kind].split(", ")):
                labels.append((x, top + title + h + 6 + 16 * i, "label", line))
            x += w + gap
        top += title + t + name
    save_rgba(img, os.path.join(docs, "pieces.png"))
    write_labels(os.path.join(label_dir, "pieces.txt"), labels)

    # assembly.png: the examples side by side, bottom-aligned, caption underneath
    gap, caption = 48, 40
    rows = max(max(gy for _, gy in tiles) + 1 for _, tiles in ASSEMBLY)
    widths = [max(gx + (2 if kind == "reducer" else 1) for (gx, _), (kind, _) in tiles.items())
              for _, tiles in ASSEMBLY]
    W = int(sum(widths) * t + (len(ASSEMBLY) + 1) * gap)
    H = rows * t + caption + 2 * gap
    img, labels = canvas(H, W), []
    seam = np.array([1.0, 1.0, 1.0, 1.0], np.float32)
    x0 = gap
    for (heading, tiles), width in zip(ASSEMBLY, widths):
        base = caption + gap                                  # px from the image bottom
        rects = []
        for (gx, gy), (kind, k) in tiles.items():
            a = tile(kind, k)
            h, w = a.shape[:2]
            x, y = int(x0 + gx * t), base + gy * t
            img[y:y + h, x:x + w] = a
            rects.append((x, y, w, h))
            labels.append((x + w // 2, H - (y + h // 2), "tag", ASSEMBLY_TAGS[kind]))
        for x, y, w, h in rects:                              # seams: faint outline of each piece
            for sl in (np.s_[y:y + h, x], np.s_[y:y + h, x + w - 1], np.s_[y, x:x + w], np.s_[y + h - 1, x:x + w]):
                img[sl] = img[sl] * 0.45 + seam * 0.55
        labels.append((x0, H - base + 12, "title", heading))
        x0 += int(width * t) + gap
    save_rgba(img, os.path.join(docs, "assembly.png"))
    write_labels(os.path.join(label_dir, "assembly.txt"), labels)


def flat_image(name, rgb):
    image = bpy.data.images.new(name, 4, 4)
    image.pixels.foreach_set(np.tile(list(rgb) + [1.0], 16).astype(np.float32))
    return image


def make_material(name, image):
    mat = bpy.data.materials.new(name)
    if not mat.use_nodes:
        mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = next(nd for nd in nodes if nd.type == "BSDF_PRINCIPLED")
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


# ---------------------------------------------------------------- preview scene
def box(name, x0, x1, y0, y1, z0, z1, mat, collection):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        x = x0 + (v.co.x + 0.5) * (x1 - x0)
        y = y0 + (v.co.z + 0.5) * (y1 - y0)
        z = z0 + (-v.co.y + 0.5) * (z1 - z0)
        v.co = unity_to_blender(x, y, z)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)


def place(collection, src, kind_mats, kind, loc, yaw=0):
    dup = src.copy()
    dup.name = f"preview_{kind}_{loc}"
    dup.location = unity_to_blender(*loc)
    dup.rotation_euler = (0, 0, math.radians(yaw))
    dup.material_slots[0].link = "OBJECT"
    dup.material_slots[0].material = kind_mats[kind]
    collection.objects.link(dup)


def build_preview(scene, meshes, images, out):
    coll = bpy.data.collections.new("Preview (not exported)")
    scene.collection.children.link(coll)
    stone = make_material("ProxyStone", flat_image("stone", (0.45, 0.45, 0.47)))
    ground = make_material("ProxyGround", flat_image("ground", (0.30, 0.27, 0.22)))
    mats = {k: make_material(f"Carpet_{k}", img) for k, img in images.items()}

    for cx in (0.0, 7.0, 9.0) + DOC_STAIRS:          # proxy stone stairs: a single one, a pair, docs
        for n in range(1, STEPS + 1):
            box(f"step{cx}_{n}", cx - 1.02, cx + 1.02, 0, RISE * n, 1 - RUN * n, 1 - RUN * (n - 1), stone, coll)
    box("ground", -7, 60, -0.2, 0, 1, 16, ground, coll)
    box("landing", -7, 60, -0.2, 1, -8, -1, stone, coll)
    box("docs_pit", 12, 60, -0.2, 0, -1, 1, ground, coll)     # README stairs: no void beside the steps
    box("docs_back", 12, 60, -0.2, 1, -30, -8, stone, coll)   # ...or behind the landing

    # yaw (degrees) turns a piece's closed W side to: 0 -> W, 90 -> N, 180 -> E, -90 -> S
    f2, f4, st = meshes
    # Single-width network: stair -> straight -> cross with arms -> ends / tee / corner.
    place(coll, st, mats, "straight", (0, 0, 0))
    place(coll, f2, mats, "straight", (0, 0, 2))
    place(coll, f2, mats, "cross", (0, 0, 4))
    place(coll, f2, mats, "straight", (0, 0, 6))
    place(coll, f2, mats, "end", (0, 0, 8), 180)
    place(coll, f2, mats, "straight", (-2, 0, 4), 90)
    place(coll, f2, mats, "corner", (-4, 0, 4))
    place(coll, f2, mats, "straight", (-4, 0, 6))
    place(coll, f2, mats, "end", (-4, 0, 8), 180)
    place(coll, f2, mats, "straight", (2, 0, 4), 90)
    place(coll, f2, mats, "tee", (4, 0, 4), 180)
    place(coll, f2, mats, "end", (4, 0, 2))
    place(coll, f2, mats, "end", (4, 0, 6), 180)
    place(coll, f2, mats, "straight", (0, 1, -2))
    place(coll, f2, mats, "end", (0, 1, -4))
    # Two stairs side by side: right-edge + left-edge runners (as seen walking up, toward -z).
    place(coll, st, mats, "edge", (7, 0, 0))
    place(coll, st, mats, "edge_mirror", (9, 0, 0))
    # Below: two edge columns, then the east column stops (outer corner) and the west column
    # carries on as a regular carpet (edge with inner corner at its SE).
    place(coll, f2, mats, "edge", (7, 0, 2))
    place(coll, f2, mats, "edge", (9, 0, 2), 180)
    place(coll, f2, mats, "edge_inner_se", (7, 0, 4))
    place(coll, f2, mats, "outer_corner", (9, 0, 4), 180)
    place(coll, f2, mats, "straight", (7, 0, 6))
    place(coll, f2, mats, "end", (7, 0, 8), 180)
    # Above: two edge columns end in a T split, regular carpets leaving west and east.
    place(coll, f2, mats, "edge", (7, 1, -2))
    place(coll, f2, mats, "edge", (9, 1, -2), 180)
    place(coll, f2, mats, "edge_inner_se", (7, 1, -4), 90)
    place(coll, f2, mats, "edge_inner_ne", (9, 1, -4), 90)
    place(coll, f2, mats, "straight", (5, 1, -4), 90)
    place(coll, f2, mats, "straight", (11, 1, -4), 90)
    # A 3 x 3 room rug: outer corners, edges and fill.
    for (dx, dz), (kind, yaw) in {
        (-2, -2): ("outer_corner", 0), (2, -2): ("outer_corner", 90),
        (2, 2): ("outer_corner", 180), (-2, 2): ("outer_corner", -90),
        (0, -2): ("edge", 90), (0, 2): ("edge", -90), (-2, 0): ("edge", 0), (2, 0): ("edge", 180),
        (0, 0): ("fill", 0),
    }.items():
        place(coll, f2, mats, kind, (17 + dx, 0, 7 + dz), yaw)
    # README stairs (east of the rest, out of the other shots): a single runner, and a staircase
    # three stairs wide from the right edge, fill and left edge runners, with wide carpet around.
    sx, (a, b, c) = DOC_STAIRS[0], DOC_STAIRS[1:]
    place(coll, st, mats, "straight", (sx, 0, 0))
    place(coll, f2, mats, "straight", (sx, 0, 2))
    place(coll, f2, mats, "end", (sx, 0, 4), 180)
    place(coll, f2, mats, "end", (sx, 1, -2))
    place(coll, st, mats, "edge", (a, 0, 0))
    place(coll, st, mats, "fill", (b, 0, 0))
    place(coll, st, mats, "edge_mirror", (c, 0, 0))
    for z, y, (west, mid, east) in [
        (2, 0, (("edge", 0), ("fill", 0), ("edge", 180))),
        (4, 0, (("outer_corner", -90), ("edge", -90), ("outer_corner", 180))),
        (-2, 1, (("edge", 0), ("fill", 0), ("edge", 180))),
        (-4, 1, (("outer_corner", 0), ("edge", 90), ("outer_corner", 90))),
    ]:
        for x, (kind, yaw) in zip((a, b, c), (west, mid, east)):
            place(coll, f2, mats, kind, (x, y, z), yaw)
    # Centred reducer: a two-column carpet narrowing to a regular one.
    place(coll, f2, mats, "outer_corner", (23, 0, 3))
    place(coll, f2, mats, "outer_corner", (25, 0, 3), 90)
    place(coll, f2, mats, "edge", (23, 0, 5))
    place(coll, f2, mats, "edge", (25, 0, 5), 180)
    place(coll, f4, mats, "reducer", (24, 0, 7), 180)
    place(coll, f2, mats, "straight", (24, 0, 9))
    place(coll, f2, mats, "end", (24, 0, 11), 180)

    scene.render.engine = "BLENDER_WORKBENCH"
    shading = scene.display.shading
    shading.light = "STUDIO"
    shading.color_type = "TEXTURE"
    shading.show_backface_culling = True             # flipped normals would show as holes
    shading.show_cavity = True
    scene.render.resolution_x, scene.render.resolution_y = 1600, 1000
    scene.render.image_settings.file_format = "PNG"

    cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    coll.objects.link(cam)
    scene.camera = cam
    shots = {
        "preview_overview.png": ("PERSP", (14.0, 11.0, 16.0), (3.0, 0.3, 2.5), 30),
        "preview_topdown.png": ("ORTHO", (0.0, 20.0, 3.0), (0.0, 0.0, 3.0), 12.5),
        "preview_stairs.png": ("PERSP", (13.5, 4.5, 6.0), (8.0, 0.5, 0.0), 32),
        "preview_modular.png": ("ORTHO", (16.0, 20.0, 4.0), (16.0, 0.0, 4.0), 26.0),
    }
    for fname, (ptype, loc, target, lens) in shots.items():
        cam.data.type = ptype
        if ptype == "ORTHO":
            cam.data.ortho_scale = lens
        else:
            cam.data.lens = lens
        cam.location = unity_to_blender(*loc)
        direction = unity_to_blender(*target) - cam.location
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = os.path.join(out, fname)
        bpy.ops.render.render(write_still=True)

    # README: the stairs, with the runners named (positions projected for label_sheets.ps1)
    from bpy_extras.object_utils import world_to_camera_view
    cam.data.type, cam.data.lens = "PERSP", DOC_STAIRS_SHOT[2]
    cam.location = unity_to_blender(*DOC_STAIRS_SHOT[0])
    cam.rotation_euler = (unity_to_blender(*DOC_STAIRS_SHOT[1]) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.resolution_x, scene.render.resolution_y = 1200, 700
    scene.world = scene.world or bpy.data.worlds.new("World")
    scene.world.color = (0.073, 0.073, 0.073)         # behind the landing: the docs grey, not black
    scene.render.filepath = os.path.join(REPO, "docs", "pieces", "stairs.png")
    bpy.ops.render.render(write_still=True)
    bpy.context.view_layer.update()
    sx, (a, b, c) = DOC_STAIRS[0], DOC_STAIRS[1:]
    labels = []
    for x, text in [(sx, "stair runner"), (a, "right edge"), (b, "fill"), (c, "left edge")]:
        p = world_to_camera_view(scene, cam, unity_to_blender(x, 0.55, 0.0))
        labels.append((p.x * 1200, (1 - p.y) * 700, "tag", text))
    write_labels(os.path.join(label_dir(out), "pieces", "stairs.txt"), labels)


# ---------------------------------------------------------------- export
def export_fbx(obj, path):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    for child in obj.children:
        child.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.fbx(
        filepath=path,
        use_selection=True,
        object_types={"MESH", "EMPTY"},
        apply_scale_options="FBX_SCALE_ALL",
        axis_forward="-Z",
        axis_up="Y",
        bake_space_transform=True,
        mesh_smooth_type="OFF",
        add_leaf_bones=False,
        path_mode="STRIP",
    )


def main():
    out = out_dir()
    os.makedirs(os.path.join(out, "export"), exist_ok=True)
    for old in os.listdir(os.path.join(out, "export")):   # drop shapes that no longer exist
        if old.endswith(".fbx"):
            os.remove(os.path.join(out, "export", old))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    coll = bpy.data.collections.new("Carpets")
    scene.collection.children.link(coll)

    images = build_textures(out)
    mat = make_material("Carpet", images["straight"])

    shapes = [
        ("Carpet_Floor_2x2", floor_profile(), 2.0, floor_snaps(1.0)),
        ("Carpet_Floor_4x2", floor_profile(), 4.0, floor_snaps(2.0)),
        ("Carpet_Stair", stair_profile(), 2.0, stair_snaps(1.0)),
    ]
    meshes = []
    for name, (prof, smooth), width, snaps in shapes:
        obj = build_carpet(name, prof, smooth, width, coll)
        obj.data.materials.append(mat)
        add_snappoints(obj, snaps, coll)
        export_fbx(obj, os.path.join(out, "export", f"{name}.fbx"))
        release_snap_names(obj)
        meshes.append(obj)
        me = obj.data
        co = [v.co for v in me.vertices]
        print(f"[carpets] {name}: {len(me.vertices)} verts, {len(me.polygons)} faces, {len(snaps)} snaps, "
              f"bounds min {tuple(round(min(c[i] for c in co), 4) for i in range(3))} "
              f"max {tuple(round(max(c[i] for c in co), 4) for i in range(3))}")

    build_preview(scene, meshes, images, out)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "carpets.blend"))
    print(f"[carpets] done -> {out}")


if __name__ == "__main__":   # Blender runs --python scripts as __main__; designs/make_designs.py imports this
    main()
