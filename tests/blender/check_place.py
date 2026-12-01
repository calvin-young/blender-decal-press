# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Place Decal (Object Mode): ray casts, the decal's frame, the faces it picks, and the fit.

blender -b --factory-startup --python tests/blender/check_place.py

Views are built by hand (an orthographic or perspective RegionView3D stand-in), so this runs
in the background. The modal operator itself is driven in a real window by window_place.py.
Prints one line per check and a timing table; exit status 1 on any failure.
"""
import math
import os
import sys
import time

import bmesh
import bpy
import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import decal_press as dp  # noqa: E402
from decal_press import place  # noqa: E402

failures = []
timings = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


class Region:
    def __init__(self, w=1000, h=800):
        self.width, self.height, self.x, self.y = w, h, 0, 0


class View:
    """Enough of RegionView3D for view3d_utils: looking along look at target."""

    def __init__(self, look, target, scale=60.0, region=None, perspective=False, up=(0, 0, 1)):
        region = region or Region()
        f = Vector(look).normalized()
        up = Vector(up)
        if abs(f.dot(up)) > 0.999:
            up = Vector((0, 1, 0))
        r = f.cross(up).normalized()
        u = r.cross(f)
        rot = Matrix((r, u, -f)).transposed()
        self.view_rotation = rot.to_quaternion()
        eye = Vector(target) - f * 400
        self.view_matrix = (Matrix.Translation(eye) @ rot.to_4x4()).inverted()
        aspect = region.height / region.width
        near, far = 1.0, 2000.0
        if perspective:
            t = math.tan(math.radians(20))
            proj = Matrix(((1 / t, 0, 0, 0), (0, 1 / (t * aspect), 0, 0),
                           (0, 0, -(far + near) / (far - near), -2 * far * near / (far - near)),
                           (0, 0, -1, 0)))
        else:
            sx, sy = 2 / scale, 2 / (scale * aspect)
            proj = Matrix(((sx, 0, 0, 0), (0, sy, 0, 0),
                           (0, 0, -2 / (far - near), -(far + near) / (far - near)), (0, 0, 0, 1)))
        self.perspective_matrix = proj @ self.view_matrix
        self.is_perspective = perspective
        self.view_perspective = "PERSP" if perspective else "ORTHO"
        self.region = region

    def px(self, world):
        return tuple(location_3d_to_region_2d(self.region, self, Vector(world)))


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


dp.register()


def new_settings(text="LABEL", kind="TEXT"):
    new = bpy.context.scene.decal_press_new
    new.kind, new.text = kind, text
    return new


def depsgraph():
    return bpy.context.evaluated_depsgraph_get()


def drag(view, a, b, turn=0.0):
    """Placement for a box dragged from world point a to b (screen corners)."""
    (x0, y0), (x1, y1) = view.px(a), view.px(b)
    rect = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    return place.place(bpy.context.scene, depsgraph(), view.region, view, rect, turn)


def click(view, at, size=(20.0, 6.0), turn=0.0):
    x, y = view.px(at)
    return place.place(bpy.context.scene, depsgraph(), view.region, view, (x, y, x, y), turn,
                       size=size)


def put(p, text="LABEL"):
    new = new_settings(text)
    problem = dp.placement_problem(p.obj, new)
    if problem:
        return None, [problem]
    return dp.place_decal(bpy.context, p, new)


def decal_faces(obj, img):
    slots = {i for i, s in enumerate(obj.material_slots)
             if s.material and any(n.image == img for n in dp.decal_nodes(s.material))}
    idx = np.empty(len(obj.data.polygons), np.int32)
    obj.data.polygons.foreach_get("material_index", idx)
    return np.flatnonzero(np.isin(idx, list(slots)))


def uv_at(obj, img, world_point):
    """The decal UV at a world point on one of its faces (nearest face, planar)."""
    me = obj.data
    inv = obj.matrix_world.inverted()
    local = inv @ Vector(world_point)
    faces = decal_faces(obj, img)
    best = min(faces, key=lambda f: (me.polygons[f].center - local).length)
    poly = me.polygons[best]
    layer = me.uv_layers[img.decal_press.uv_map]
    li = list(poly.loop_indices)[:3]
    P = [obj.matrix_world @ me.vertices[me.loops[i].vertex_index].co for i in li]
    T = [Vector(layer.data[i].uv) for i in li]
    e1, e2 = P[1] - P[0], P[2] - P[0]
    q = Vector(world_point) - P[0]
    # Solve q = a e1 + b e2 in the face plane (least squares).
    m = np.array([e1[:], e2[:]]).T
    a, b = np.linalg.lstsq(m, np.array(q[:]), rcond=None)[0]
    return T[0] + (T[1] - T[0]) * a + (T[2] - T[0]) * b


def centre_uv(img):
    x0, y0, x1, y1 = img.decal_press.canvas
    return Vector((-x0 / (x1 - x0), -y0 / (y1 - y0)))


def add_cube(size=20.0, name="Cube", loc=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=size, location=loc)
    o = bpy.context.object
    o.name = name
    return o


def grid_mesh(name, n, size, tris=True):
    """A flat n x n grid of size mm at z = 0, triangulated: 2 n^2 faces, built with numpy."""
    xs = np.linspace(-size / 2, size / 2, n + 1)
    gx, gy = np.meshgrid(xs, xs)
    co = np.stack([gx.ravel(), gy.ravel(), np.zeros(gx.size)], 1).astype(np.float32)
    i = np.arange(n)
    a = (i[None, :] + (n + 1) * i[:, None]).ravel()
    b, c, d = a + 1, a + n + 2, a + n + 1
    if tris:
        faces = np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])
    else:
        faces = np.stack([a, b, c, d], 1)
    k = faces.shape[1]
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(co))
    me.vertices.foreach_set("co", co.ravel())
    me.loops.add(faces.size)
    me.loops.foreach_set("vertex_index", faces.ravel().astype(np.int32))
    me.polygons.add(len(faces))
    me.polygons.foreach_set("loop_start", (np.arange(len(faces)) * k).astype(np.int32))
    me.update(calc_edges=True)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o


def timed(label, fn):
    t = time.perf_counter()
    out = fn()
    timings.append((label, time.perf_counter() - t))
    return out


TOP = View((0, 0, -1), (0, 0, 0))
FRONT = View((0, 1, 0), (0, 0, 0))


# --- 1. Flat face on a low-poly cube: click and drag -----------------------------------------
reset()
cube = add_cube()
p = click(TOP, (2, 3, 10))
check(p is not None and p.obj == cube, "cube: a click finds the cube")
check((p.normal - Vector((0, 0, 1))).length < 1e-4, "cube: normal is the top face's")
check((p.u - Vector((1, 0, 0))).length < 1e-4 and (p.v - Vector((0, 1, 0))).length < 1e-4,
      "cube top seen from above: text runs along +X, up is +Y (the view's)")
img, notes = put(p, "AB")
faces = decal_faces(cube, img)
s = img.decal_press
check(len(faces) == 1 and s.placed and not s.off_faces and not notes,
      f"cube: click puts the decal on the top face only ({len(faces)} faces, notes {notes})")
check(s.size_mode == "HEIGHT" and abs(s.letter_mm - 5.0) < 0.05,
      f"cube: a click places text at the letter height ({s.letter_mm:.2f} mm)")
check((uv_at(cube, img, (2, 3, 10)) - centre_uv(img)).length < 1e-3,
      "cube: the decal is centred on the click")
p = drag(TOP, (-8, -3, 10), (8, 3, 10))
check(p is not None and abs(p.width - 16) < 0.05 and abs(p.height - 6) < 0.05,
      f"cube: a dragged box measures 16 x 6 mm ({p.width:.2f} x {p.height:.2f})")
img2, notes = put(p, "BOX")
s2 = img2.decal_press
check(s2.size_mode == "FILL" and s2.width_mm <= 16.01 and s2.height_mm <= 6.01
      and (abs(s2.width_mm - 16) < 0.05 or abs(s2.height_mm - 6) < 0.05),
      f"cube: dragged text fills the box ({s2.width_mm:.2f} x {s2.height_mm:.2f} mm)")
# The existing panel settings still move it.
s2.offset = (3.0, 0.0)
check((uv_at(cube, img2, (3, 0, 10)) - centre_uv(img2)).length < 1e-3, "cube: Offset still moves a placed decal along its axes")
s2.offset = (0.0, 0.0)
p = drag(TOP, (-8, -3, 10), (8, 3, 10), turn=math.radians(90))
check((p.u - Vector((0, 1, 0))).length < 1e-4 and abs(p.width - 16) < 0.05,
      "cube: turning while dragging turns the frame and keeps the box's size")

persp = View((0, 0, -1), (0, 0, 0), perspective=True)
p = drag(persp, (-8, -3, 10), (8, 3, 10))
check(p is not None and abs(p.width - 16) < 0.05 and abs(p.height - 6) < 0.05,
      f"cube, perspective view: the box measures 16 x 6 mm ({p.width:.2f} x {p.height:.2f})")
slant = View((0, 1, -2), (0, 0, 10), perspective=True)
p = drag(slant, (-8, -3, 10), (8, 3, 10))
check(p is not None and abs(p.width - 16) < 1.6 and abs(p.height - 6) < 0.9
      and (p.v - Vector((0, 1, 0))).length < 1e-3,
      f"cube, slanted perspective: about 16 x 6 mm, upright as seen ({p.width:.2f} x {p.height:.2f})")

# Image decal, click.
src = bpy.data.images.new("logo", 200, 100)
new = new_settings()
new.kind, new.image = "IMAGE", src
w, h = dp._click_size(new)
check(abs(w - 20) < 1e-6 and abs(h - 10) < 1e-6, f"image click size is 20 mm long ({w} x {h})")
new.kind = "TEXT"

# --- 2. Dense flat region: about 1M triangles ------------------------------------------------
reset()
dense = grid_mesh("Dense", 708, 100.0)  # 1,002,528 triangles
nf = len(dense.data.polygons)
view = View((0, 0, -1), (0, 0, 0), scale=120)
p = timed("dense: first ray cast (builds the BVH)", lambda: click(view, (5, 5, 0)))
p = timed("dense: hover preview, next move (1 ray)", lambda: click(view, (6, 5, 0)))
timed("dense: outline only", lambda: place.footprint_outline(dense, depsgraph(), p))
p = timed("dense: drag preview (50 rays)", lambda: drag(view, (-15, -5, 0), (15, 5, 0)))
seed = place.seed_face(dense, depsgraph(), p.seed)
faces = timed("dense: pick faces", lambda: place.pick_faces(dense, p, seed))
cell = 100.0 / 708
expected = 2 * (30 / cell + 2) * (10 / cell + 2)
check(0.9 * 2 * (30 / cell) * (10 / cell) < len(faces) < 1.1 * expected,
      f"dense ({nf} faces): picks the faces under a 30 x 10 box ({len(faces)})")
img, notes = timed("dense: whole placement (pick, slots, fit, draw)", lambda: put(p))
check(img is not None and not img.decal_press.off_faces,
      f"dense: decal placed ({img.decal_press.width_mm:.1f} x {img.decal_press.height_mm:.1f} mm)")
p2 = drag(view, (-15, 20, 0), (15, 30, 0))
img2, notes = timed("dense: second decal on the same part", lambda: put(p2, "TWO"))
f1, f2 = decal_faces(dense, img), decal_faces(dense, img2)
check(len(np.intersect1d(f1, f2)) == 0 and len(f1) > 0 and len(f2) > 0,
      "dense: a second decal elsewhere leaves the first one's faces alone")

# --- 3. Cylinder (curved), from the front ---------------------------------------------------
reset()
bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=15, depth=40)
cyl = bpy.context.object
p = drag(FRONT, (-12, -15, 5), (12, -15, -5))
check(p is not None and (p.normal - Vector((0, -1, 0))).length < 0.05,
      f"cylinder: normal faces the viewer ({tuple(round(c, 3) for c in p.normal)})")
check(abs(p.v.z - 1) < 1e-3, "cylinder: up is up")
img, notes = put(p)
faces = decal_faces(cyl, img)
fn = [cyl.data.polygons[i].normal for i in faces]
check(all(n.dot(Vector((0, -1, 0))) >= math.cos(math.radians(45)) - 1e-6 for n in fn)
      and len(faces) >= 10,
      f"cylinder: {len(faces)} side faces, all within 45° of the decal's normal")
check(any("bend over 45" in n for n in notes),
      f"cylinder: a box wider than ±45° says the decal stops there ({notes})")
p = click(FRONT, (0, -15, 0))
img, notes = put(p, "AB")
check(not notes and len(decal_faces(cyl, img)) >= 1, "cylinder: a click places a small label")

# --- 4. Sphere ---------------------------------------------------------------------------------
reset()
bpy.ops.mesh.primitive_uv_sphere_add(radius=20, segments=48, ring_count=24)
sph = bpy.context.object
look = Vector((1, 1, -0.5)).normalized()
view = View(look, (0, 0, 0))
c = -look * 20
p = drag(view, c - Vector((6, -6, 0)) * 0.7, c + Vector((6, -6, 0)) * 0.7)
check(p is not None and p.normal.dot(-look) > 0.95,
      f"sphere: normal points back at the viewer ({p.normal.dot(-look):.3f})")
img, notes = put(p)
check(img is not None and len(decal_faces(sph, img)) > 4 and not img.decal_press.off_faces,
      f"sphere: decal on {len(decal_faces(sph, img))} faces")

# --- 5. Box straddling an edge or corner ------------------------------------------------------
reset()
cube = add_cube()
view = View((0, 1, -1), (0, 0, 0))  # looking down at the front top edge at 45°
p = drag(view, (-8, -2, 10), (8, -10, 6))  # more of it on the top
img, notes = put(p)
faces = decal_faces(cube, img)
normals = {tuple(round(c) for c in cube.data.polygons[i].normal) for i in faces}
check(normals in ({(0, 0, 1)}, {(0, -1, 0)}),
      f"edge: the decal stays on one side of the edge ({normals})")
check((p.normal - Vector((0, 0, 1))).length < 1e-3 or (p.normal - Vector((0, -1, 0))).length < 1e-3,
      "edge: the frame is the side's, not the average across the edge")
corner = drag(View((1, 1, -1), (0, 0, 0)), (-6, -6, 14), (6, 6, 6))
img, notes = put(corner, "CORNER")
check(img is not None and len({tuple(round(c) for c in cube.data.polygons[i].normal)
                               for i in decal_faces(cube, img)}) == 1,
      "corner: a box over a corner picks one face")

# --- 6. Box partly off the part -----------------------------------------------------------------
reset()
cube = add_cube()
p = drag(TOP, (2, -4, 10), (18, 4, 10))
img, notes = put(p)
check(img is not None and any("off the part" in n for n in notes),
      f"off the part: placed, with a note ({notes})")
p = drag(TOP, (30, 30, 10), (40, 35, 10))
check(p is None, "entirely off the part: nothing to place")

# --- 7. Box over a hole -------------------------------------------------------------------------
reset()
plate = grid_mesh("Plate", 20, 40.0, tris=False)
bm = bmesh.new()
bm.from_mesh(plate.data)
bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.calc_center_median().length < 6], context="FACES")
bm.to_mesh(plate.data)
bm.free()
p = drag(View((0, 0, -1), (0, 0, 0)), (-9, -4, 0), (9, 4, 0))
check(p is not None and (p.normal - Vector((0, 0, 1))).length < 1e-4,
      "hole: the centre ray misses, the box still finds the plate")
img, notes = put(p)
check(img is not None and any("hole" in n for n in notes) and len(decal_faces(plate, img)) > 4,
      f"hole: placed around the hole, with a note ({notes})")

# --- 8. Several objects, a non-mesh, a linked duplicate ----------------------------------------
reset()
a = add_cube(name="A", loc=(-30, 0, 0))
b = add_cube(name="B", loc=(30, 0, 0))
a.select_set(True)
b.select_set(False)
bpy.context.view_layer.objects.active = a
view = View((0, 0, -1), (0, 0, 0), scale=120)
p = click(view, (30, 0, 10))
check(p is not None and p.obj == b, "several objects: a click on an unselected object picks it")
bpy.ops.object.text_add(location=(0, 40, 0))
txt = bpy.context.object
txt.data.body, txt.data.size = "I", 30
bpy.context.view_layer.update()
mid = txt.matrix_world @ ((Vector(txt.bound_box[0]) + Vector(txt.bound_box[6])) / 2)
p = click(view, mid)
msg = dp.placement_problem(p.obj, new_settings()) if p else None
check(p is not None and p.obj == txt and msg and "convert" in msg,
      f"a text object: one-line message ({msg})")
link = bpy.data.objects.new("B.linked", b.data)
bpy.context.collection.objects.link(link)
link.location = (0, -40, 0)
bpy.context.view_layer.update()
p = click(view, (2, -38, 10))
img, notes = put(p, "AB")
check(p.obj == link and any("shared" in n for n in notes), f"linked duplicate: note ({notes})")
check((uv_at(b, img, (32, 2, 10)) - centre_uv(img)).length < 1e-3,
      "linked duplicate: the decal shows at the same spot on the other copy")

# --- 9. Scaled, rotated and mirrored objects (unapplied transforms) ----------------------------
for label, scale, rot in (("scaled + rotated", (2.0, 1.0, 0.5), (0.3, 0.2, 0.7)),
                          ("mirrored", (-1.0, 1.0, 1.0), (0.0, 0.0, 0.4))):
    reset()
    o = add_cube(size=20)
    o.scale, o.rotation_euler = scale, rot
    bpy.context.view_layer.update()
    top = o.matrix_world.to_3x3().inverted().transposed() @ Vector((0, 0, 1))
    top.normalize()
    point = o.matrix_world @ Vector((1, 2, 10))
    view = View(-top, point)
    p = click(view, point)
    img, notes = put(p)
    s = img.decal_press
    n, u, v = dp._placed_axes(o, s)
    check((n - top).length < 1e-3 and u.cross(v).dot(n) > 0.99,
          f"{label}: normal is the face's, the decal isn't mirrored")
    check((uv_at(o, img, point) - centre_uv(img)).length < 1e-3 and not s.off_faces
          and abs(s.letter_mm - 5) < 0.05,
          f"{label}: centred on the click, letters 5 mm ({s.letter_mm:.2f})")
    # Moving the object moves the decal with it.
    o.location.x += 50
    bpy.context.view_layer.update()
    dp.refit(img)
    check((uv_at(o, img, o.matrix_world @ Vector((1, 2, 10))) - centre_uv(img)).length < 1e-3,
          f"{label}: the decal moves with the object (stored in its own space)")

# --- 10. Fit to Faces forgets the placement; Remove cleans up ---------------------------------
reset()
cube = add_cube()
img, _ = put(click(TOP, (5, 5, 10)))
s = img.decal_press
bpy.ops.decal_press.refit(image=img.name, release=True)
check(not s.placed and (uv_at(cube, img, (0, 0, 10)) - centre_uv(img)).length < 1e-3,
      "Fit to Faces: back to the clear-area fit, centred on the face")
bpy.ops.decal_press.remove(image=img.name)
check(len(cube.material_slots) == 1 and len(cube.data.uv_layers) == 1,
      "Remove after placement leaves no slots or UV maps")

print("\nTimings (workstation; the owner's laptop is about 3x slower):")
for label, t in timings:
    print(f"  {label:52s} {t * 1000:8.0f} ms")
print(f"\n{len(failures)} failure(s)")
sys.stdout.flush()
os._exit(1 if failures else 0)
