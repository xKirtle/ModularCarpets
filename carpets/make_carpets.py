"""
Valheim carpet mesh generator.

Builds two meshes and exports them as FBX for Unity:
  * Carpet_Floor_2x2   flat 2 x 2 m tile
  * Carpet_Stair       zig-zag runner for stone / grausten / black marble stairs
                       (8 steps, 0.125 m rise, 0.25 m run, 2 m wide)

It also writes a placeholder texture, preview renders and a .blend file to inspect.

Run (no separate Python install needed; Blender bundles its own):
    blender --background --python make_carpets.py
    blender --background --python make_carpets.py -- --out <folder>

Coordinates: all geometry is defined in *Unity piece space* (x = width, y = up,
z = depth; the stair climbs toward -z, matching the vanilla stair prefabs) and
converted to Blender space by unity_to_blender(). The FBX export settings convert
it back, so the pivot and orientation match the vanilla stair in Unity.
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
WIDTH = 2.0          # matches the 2 m stairs and 2x2 floor pieces
UV_METERS = 2.0      # one texture repeat per 2 m, identical on floor and stairs
V_SNAP = 0.5         # piece V lengths snap to this; seamless textures must repeat every 0.5 V
STEPS, RISE, RUN = 8, 0.125, 0.25   # vanilla stone_stair profile
NOSE_R, NOSE_SEGS = 0.02, 4         # rounded fold over each step nose
TEX_SIZE = 512


def out_dir():
    argv = sys.argv
    if "--" in argv:
        rest = argv[argv.index("--") + 1:]
        if "--out" in rest:
            return os.path.abspath(rest[rest.index("--out") + 1])
    return os.path.dirname(os.path.abspath(__file__))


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
def build_carpet(name, prof, smooth_flags, collection):
    inner, outer = offset(prof, GAP), offset(prof, GAP + THICK)
    hx = WIDTH / 2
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
    # the next piece starts (stair -> 1.5 repeats; textures must repeat every 0.5 V = 1 m).
    raw = s[-1] / UV_METERS
    snapped = max(V_SNAP, round(raw / V_SNAP) * V_SNAP)
    s = [x * snapped / raw for x in s]
    print(f"[carpets] {name}: V length {raw:.4f} -> {snapped} ({(snapped / raw - 1) * 100:+.2f}% stretch)")
    tu = THICK / UV_METERS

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

    face([iL[0], iR[0], oR[0], oL[0]], [(0, 0), (1, 0), (1, tu), (0, tu)], -travel(prof[0], prof[1]), False)
    ve = s[-1] / UV_METERS
    face([iL[-1], iR[-1], oR[-1], oL[-1]], [(0, ve), (1, ve), (1, ve - tu), (0, ve - tu)], travel(prof[-2], prof[-1]), False)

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
    """Empties exported as child GameObjects; tag them 'snappoint' in Unity."""
    for name, (x, y, z) in points:
        e = bpy.data.objects.new(name, None)
        e.empty_display_type = "SPHERE"
        e.empty_display_size = 0.08
        e.location = unity_to_blender(x, y, z)
        e.parent = parent
        collection.objects.link(e)


# ---------------------------------------------------------------- textures / materials
def placeholder_texture(path):
    """Red field, gold side borders, diamond lattice. Tiles seamlessly in V."""
    n = TEX_SIZE
    u, v = np.meshgrid((np.arange(n) + 0.5) / n, (np.arange(n) + 0.5) / n)
    img = np.empty((n, n, 3))
    img[:] = (0.42, 0.07, 0.05)
    du = np.minimum(u, 1 - u)
    k = 8                                             # 8 diamonds per repeat (every 0.25 m)
    fu, fv = (u * k) % 1 - 0.5, (v * k) % 1 - 0.5
    d = np.abs(fu) + np.abs(fv)
    center = du > 0.12
    img[center & (d > 0.30) & (d < 0.38)] = (0.80, 0.62, 0.28)
    img[center & (d < 0.10)] = (0.12, 0.20, 0.30)
    img[du < 0.10] = (0.78, 0.58, 0.22)
    img[(du > 0.035) & (du < 0.05)] = (0.20, 0.05, 0.04)
    img[du < 0.012] = (0.30, 0.20, 0.10)
    rgba = np.concatenate([img, np.ones((n, n, 1))], axis=2).astype(np.float32)
    image = bpy.data.images.new(os.path.basename(path), n, n)
    image.pixels.foreach_set(rgba.ravel())
    image.filepath_raw = path
    image.file_format = "PNG"
    image.save()
    return image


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


def build_preview(scene, floor_obj, stair_obj, out):
    coll = bpy.data.collections.new("Preview (not exported)")
    scene.collection.children.link(coll)
    stone = make_material("ProxyStone", flat_image("stone", (0.45, 0.45, 0.47)))
    ground = make_material("ProxyGround", flat_image("ground", (0.30, 0.27, 0.22)))
    for n in range(1, STEPS + 1):                     # proxy of the vanilla stone stair
        box(f"step{n}", -1.02, 1.02, 0, RISE * n, 1 - RUN * n, 1 - RUN * (n - 1), stone, coll)
    box("ground", -3, 3, -0.2, 0, 1, 5, ground, coll)
    box("landing", -3, 3, -0.2, 1, -4, -1, stone, coll)
    for name, loc in (("floorA", (0, 0, 2)), ("floorB", (0, 0, 4)), ("top", (0, 1, -2))):
        dup = floor_obj.copy()
        dup.name = f"preview_{name}"
        dup.location = unity_to_blender(*loc)
        coll.objects.link(dup)

    scene.render.engine = "BLENDER_WORKBENCH"
    shading = scene.display.shading
    shading.light = "STUDIO"
    shading.color_type = "TEXTURE"
    shading.show_backface_culling = True             # flipped normals would show as holes
    shading.show_cavity = True
    scene.render.resolution_x, scene.render.resolution_y = 1400, 900
    scene.render.image_settings.file_format = "PNG"

    cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    coll.objects.link(cam)
    scene.camera = cam
    shots = {
        "preview_overview.png": ((4.2, 3.4, 6.0), (0, 0.5, 0.3), 35),
        "preview_side.png": ((4.5, 0.75, 0.2), (0, 0.5, 0.2), 50),
        "preview_top_seam.png": ((1.6, 1.9, -0.2), (0, 1.0, -1.2), 40),
    }
    for fname, (loc, target, lens) in shots.items():
        cam.location = unity_to_blender(*loc)
        direction = unity_to_blender(*target) - cam.location
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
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
    os.makedirs(os.path.join(out, "textures"), exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    coll = bpy.data.collections.new("Carpets")
    scene.collection.children.link(coll)

    tex = placeholder_texture(os.path.join(out, "textures", "carpet_placeholder.png"))
    mat = make_material("Carpet", tex)

    floor = build_carpet("Carpet_Floor_2x2", *floor_profile(), coll)
    stair = build_carpet("Carpet_Stair", *stair_profile(), coll)
    for obj in (floor, stair):
        obj.data.materials.append(mat)

    add_snappoints(floor, [(f"snappoint_{a}{b}", (x, 0, z))
                           for a, x in (("L", -1), ("R", 1)) for b, z in (("front", 1), ("back", -1))], coll)
    add_snappoints(stair, [
        ("snappoint_bottom_L", (-1, 0, 1)), ("snappoint_bottom_R", (1, 0, 1)),
        ("snappoint_top_L", (-1, 1, -1)), ("snappoint_top_R", (1, 1, -1)),
        ("snappoint_inner_L", (-1, 0, -1)), ("snappoint_inner_R", (1, 0, -1)),
    ], coll)

    export_fbx(floor, os.path.join(out, "export", "Carpet_Floor_2x2.fbx"))
    export_fbx(stair, os.path.join(out, "export", "Carpet_Stair.fbx"))

    build_preview(scene, floor, stair, out)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "carpets.blend"))

    for obj in (floor, stair):
        me = obj.data
        xs = [v.co for v in me.vertices]
        print(f"[carpets] {obj.name}: {len(me.vertices)} verts, {len(me.polygons)} faces, "
              f"bounds min {tuple(round(min(c[i] for c in xs), 4) for i in range(3))} "
              f"max {tuple(round(max(c[i] for c in xs), 4) for i in range(3))}")
    print(f"[carpets] done -> {out}")


main()
