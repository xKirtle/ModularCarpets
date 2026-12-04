"""
Valheim carpet generator: meshes + per-piece textures.

Meshes (exported as FBX for Unity):
  * Carpet_Floor_2x2   flat 2 x 2 m tile (used by straight / end / corner / tee / cross)
  * Carpet_Floor_4x2   flat 4 x 2 m tile (wide straight, two stairs side by side)
  * Carpet_Stair       runner for stone / grausten / black marble stairs (2 m wide)
  * Carpet_Stair_Wide  the same runner, 4 m wide (two stairs side by side)

Textures: every design in designs/<name>/ provides
  * field.png    tileable middle pattern; its size sets the repeat (PX_PER_M px = 1 m),
                 which must divide 1 m so stairs and floors line up
  * border.png   the ribbon's cross-section: column 0 is the carpet's outer edge, the image
                 width is the border width, and the height must be PX_PER_M (repeats every 1 m)
and gets one composed texture per piece kind: carpet_<design>__<kind>.png.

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

# Which sides carry a closed border, per piece kind. W/E = -x/+x, S/N = front (+z) / back (-z).
KINDS = {
    "straight": {"closed": "WE", "half": (1.0, 1.0)},
    "end":      {"closed": "WEN", "half": (1.0, 1.0)},
    "corner":   {"closed": "WN", "half": (1.0, 1.0)},
    "tee":      {"closed": "W", "half": (1.0, 1.0)},
    "cross":    {"closed": "", "half": (1.0, 1.0)},
    "wide":     {"closed": "WE", "half": (2.0, 1.0)},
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
    """Empties exported as child GameObjects; the Unity builder tags them 'snappoint'."""
    for i, (x, y, z) in enumerate(points):
        e = bpy.data.objects.new(f"snappoint_{i:02d}", None)
        e.empty_display_type = "SPHERE"
        e.empty_display_size = 0.08
        e.location = unity_to_blender(x, y, z)
        e.parent = parent
        collection.objects.link(e)


def floor_snaps(hx):
    xs = [-hx, hx] if hx <= 1 else [-hx, 0.0, hx]
    return [(x, 0.0, z) for x in xs for z in (1.0, -1.0)]


def stair_snaps(hx):
    xs = [-hx, hx] if hx <= 1 else [-hx, 0.0, hx]
    # bottom front, top back, and the "inner" points at the foot of the back (as vanilla)
    return [(x, y, z) for x in xs for (y, z) in ((0.0, 1.0), (1.0, -1.0), (0.0, -1.0))]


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


def ensure_placeholder_design():
    """Writes designs/placeholder/{field,border}.png if missing (red field, gold ribbon)."""
    d = os.path.join(DESIGNS, "placeholder")
    if os.path.exists(os.path.join(d, "field.png")) and os.path.exists(os.path.join(d, "border.png")):
        return
    os.makedirs(d, exist_ok=True)
    n = PX_PER_M                                     # 1 m field repeat, 4 diamonds per metre
    u, v = np.meshgrid((np.arange(n) + 0.5) / n, (np.arange(n) + 0.5) / n)
    field = np.empty((n, n, 4), np.float32)
    field[:] = (0.42, 0.07, 0.05, 1)
    fu, fv = (u * 4) % 1 - 0.5, (v * 4) % 1 - 0.5
    dd = np.abs(fu) + np.abs(fv)
    field[(dd > 0.30) & (dd < 0.38)] = (0.80, 0.62, 0.28, 1)
    field[dd < 0.10] = (0.12, 0.20, 0.30, 1)
    save_rgba(field, os.path.join(d, "field.png"))

    bw = 48                                          # 48 px = 0.1875 m ribbon
    c, a = np.meshgrid(np.arange(bw) + 0.5, (np.arange(n) + 0.5) / n)   # c: px from outer edge
    border = np.empty((n, bw, 4), np.float32)
    border[:] = (0.78, 0.58, 0.22, 1)                 # gold ribbon
    border[c < 3] = (0.30, 0.20, 0.10, 1)             # outer hem
    border[(c > 8) & (c < 11)] = (0.20, 0.05, 0.04, 1)
    border[(c > 38) & (c < 42)] = (0.20, 0.05, 0.04, 1)
    border[c >= 42] = (0.42, 0.07, 0.05, 1)            # blends into the field colour
    dot = np.abs((a * 4) % 1 - 0.5) * (n / 4) + np.abs(c - 25) < 9   # small diamond every 0.25 m
    border[dot] = (0.42, 0.07, 0.05, 1)
    save_rgba(border, os.path.join(d, "border.png"))
    print("[carpets] wrote placeholder design sources")


def compose(field, border, kind):
    """Compose a piece texture: field everywhere, ribbon along closed sides and inner corners."""
    spec = KINDS[kind]
    hx, hz = spec["half"]
    closed = spec["closed"]
    W, H = int(2 * hx * PX_PER_M), int(2 * hz * PX_PER_M)
    bw = border.shape[1] / PX_PER_M                  # ribbon width in metres
    u, v = np.meshgrid((np.arange(W) + 0.5) / W, (np.arange(H) + 0.5) / H)
    x, z = -hx + u * 2 * hx, hz - v * 2 * hz         # world position of each texel
    dist = {"W": x + hx, "E": hx - x, "S": hz - z, "N": z + hz}
    along = {"W": z, "E": z, "S": x, "N": x}

    fh, fw = field.shape[:2]
    fx = np.floor(np.mod(x * PX_PER_M, fw)).astype(int)
    fz = np.floor(np.mod(z * PX_PER_M, fh)).astype(int)
    out = field[fz, fx].copy()

    cross = np.full(x.shape, np.inf)
    alg = np.zeros(x.shape)
    for s in closed:                                 # straight edges (mitred where they meet)
        m = dist[s] < cross
        cross[m], alg[m] = dist[s][m], along[s][m]
    for a, b in (("W", "N"), ("N", "E"), ("E", "S"), ("S", "W")):
        if a in closed or b in closed:
            continue                                 # inner corner where two open sides meet
        c = np.maximum(dist[a], dist[b])
        m = (dist[a] < bw) & (dist[b] < bw) & (c < cross)
        cross[m] = c[m]
        alg[m] = np.where(dist[a] > dist[b], along[a], along[b])[m]

    m = cross < bw
    bc = np.clip(np.floor(cross[m] * PX_PER_M).astype(int), 0, border.shape[1] - 1)
    ba = np.floor(np.mod(alg[m] * PX_PER_M, border.shape[0])).astype(int)
    out[m] = border[ba, bc]
    return out


def build_textures(out):
    """Returns {kind: blender image} of the first design for previews."""
    ensure_placeholder_design()
    tex_dir = os.path.join(out, "export", "textures")
    os.makedirs(tex_dir, exist_ok=True)
    preview = {}
    for design in sorted(os.listdir(DESIGNS)):
        src = os.path.join(DESIGNS, design)
        if not os.path.isdir(src):
            continue
        field, border = load_rgba(os.path.join(src, "field.png")), load_rgba(os.path.join(src, "border.png"))
        if border.shape[0] != PX_PER_M:
            raise ValueError(f"{design}/border.png must be {PX_PER_M} px tall (1 m repeat)")
        if (PX_PER_M % field.shape[0]) or (PX_PER_M % field.shape[1]):
            raise ValueError(f"{design}/field.png size must divide {PX_PER_M} px (repeat must divide 1 m)")
        for kind in KINDS:
            img = save_rgba(compose(field, border, kind), os.path.join(tex_dir, f"carpet_{design}__{kind}.png"))
            if design == "placeholder" or not preview:
                preview.setdefault(kind, img)
        print(f"[carpets] design '{design}': {len(KINDS)} textures")
    return preview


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

    for cx, w in ((0.0, 2.0), (8.0, 4.0)):            # proxy stone stairs: single and double
        for n in range(1, STEPS + 1):
            box(f"step{cx}_{n}", cx - w / 2 - 0.02, cx + w / 2 + 0.02, 0, RISE * n, 1 - RUN * n, 1 - RUN * (n - 1), stone, coll)
    box("ground", -7, 12, -0.2, 0, 1, 11, ground, coll)
    box("landing", -7, 12, -0.2, 1, -7, -1, stone, coll)

    f2, f4, st, stw = meshes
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
    # Double-width: wide stair runner with wide tiles above and below.
    place(coll, stw, mats, "wide", (8, 0, 0))
    place(coll, f4, mats, "wide", (8, 0, 2))
    place(coll, f4, mats, "wide", (8, 1, -2))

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
        "preview_wide.png": ("PERSP", (13.5, 4.5, 6.0), (8.0, 0.5, 0.0), 32),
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
        ("Carpet_Stair_Wide", stair_profile(), 4.0, stair_snaps(2.0)),
    ]
    meshes = []
    for name, (prof, smooth), width, snaps in shapes:
        obj = build_carpet(name, prof, smooth, width, coll)
        obj.data.materials.append(mat)
        add_snappoints(obj, snaps, coll)
        export_fbx(obj, os.path.join(out, "export", f"{name}.fbx"))
        meshes.append(obj)
        me = obj.data
        co = [v.co for v in me.vertices]
        print(f"[carpets] {name}: {len(me.vertices)} verts, {len(me.polygons)} faces, {len(snaps)} snaps, "
              f"bounds min {tuple(round(min(c[i] for c in co), 4) for i in range(3))} "
              f"max {tuple(round(max(c[i] for c in co), 4) for i in range(3))}")

    build_preview(scene, meshes, images, out)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "carpets.blend"))
    print(f"[carpets] done -> {out}")


main()
