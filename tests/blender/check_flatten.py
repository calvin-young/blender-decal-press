# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Flatten Decals: one image, UV map and material per part that renders like the layers.

[MF=<folder containing io_mesh_3mf>] blender -b --factory-startup --python tests/blender/check_flatten.py

Synthetic parts: a cube with a text, an image and a Replace decal; a cube with a texture of its own
and a text decal; a plate with two overlapping decals. Each is rendered (EEVEE, front, top and side)
with its layers, flattened, and rendered again: the renders must match within a small tolerance.
Then checks that one image, one material and one UV map are left, no decal, no dp:decals entry and
no leftover decal materials or UV maps. With MF set, the flattened parts are exported with
blender-3mf-io and imported again: a plain texture, no layers or decal metadata in the file, the
same pixels and the same render. Exits with status 1 on any failure.
"""
import math
import os
import sys
import tempfile
import zipfile

import bpy
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.argv = [sys.argv[0]]
exec(open(os.path.join(HERE, "check_decals.py")).read().split("SHAPES = [")[0])  # helpers
from decal_press import flatten  # noqa: E402

MF = os.environ.get("MF")
OUT = os.environ.get("OUT") or tempfile.mkdtemp(prefix="decal_press_flatten_")
os.makedirs(OUT, exist_ok=True)
results = []
VIEWS = {"front": (Vector((0, -1, 0)), 0.0), "top": (Vector((0, 0, 1)), 0.0),
         "side": (Vector((1, 0, 0)), 0.0)}


def check_(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(f"{'ok  ' if ok else 'FAIL'} {name}{'' if ok or not detail else ': ' + str(detail)}")


def new_decal(obj, pick, text, kind="TEXT", mode="LAYER"):
    before = {i.name for i in bpy.data.images if i.decal_press.is_decal}
    scene.decal_press_new.mode = mode
    try:
        res = add_decal(obj, pick, text, kind)[0]
    finally:
        scene.decal_press_new.mode = "LAYER"
    assert res == {"FINISHED"}, res
    return next(i for i in bpy.data.images if i.decal_press.is_decal and i.name not in before)


def synthetic_picture(name="logo"):
    img = bpy.data.images.new(name, 64, 32, alpha=True)
    px = np.ones((32, 64, 4), dtype=np.float32)
    px[8:24, 6:30, :3] = (0.9, 0.1, 0.1)
    px[4:28, 36:60, :3] = (0.1, 0.2, 0.9)
    img.pixels.foreach_set(px.ravel())
    img.pack()
    return img


def checker_material():
    img = bpy.data.images.new("checker", 64, 64, alpha=False)
    y, x = np.mgrid[0:64, 0:64]
    on = ((x // 8 + y // 8) % 2).astype(np.float32)
    px = np.ones((64, 64, 4), dtype=np.float32)
    px[..., 0] = 0.2 + 0.7 * on
    px[..., 1] = 0.6 - 0.3 * on
    px[..., 2] = 0.3
    img.pixels.foreach_set(px.ravel())
    img.pack()
    m = bpy.data.materials.new("Checker")
    if not m.node_tree:
        m.use_nodes = True
    nt = m.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.links.new(tex.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
    return m


def setup_render():
    # Cycles samples textures without mipmaps, as a printer would; EEVEE's mipmaps blur
    # straight-alpha edges and neighbouring UV islands differently in the two setups.
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = False
    scene.cycles.device = "CPU"
    scene.render.resolution_x = scene.render.resolution_y = 360
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("flat") if scene.world is None else scene.world
    scene.world = world
    if not world.node_tree:
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (1, 1, 1, 1)
    cam = bpy.data.cameras.new("cam")
    cam.type = "ORTHO"
    cam.clip_end = 10000
    ob = bpy.data.objects.new("cam", cam)
    scene.collection.objects.link(ob)
    scene.camera = ob
    return ob


def render(obj, view, tag=""):
    """An (h, w, 3) render of obj alone, seen from view."""
    cam = scene.camera
    for o in scene.objects:
        if o.type == "MESH":
            o.hide_render = o != obj
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    centre = sum(corners, Vector()) / 8
    size = max((max(c[i] for c in corners) - min(c[i] for c in corners)) for i in range(3))
    direction, _ = VIEWS[view]
    cam.location = centre + direction * size * 3
    cam.rotation_euler = (-direction).to_track_quat("-Z", "Y" if view != "top" else "Y").to_euler()
    cam.data.ortho_scale = size * 1.2
    path = os.path.join(OUT, f"{obj.name}-{view}{tag}.png")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path, check_existing=False)
    px = np.empty(img.size[0] * img.size[1] * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    w, h = img.size
    bpy.data.images.remove(img)
    return px.reshape(h, w, 4)[..., :3]


def renders(obj, tag=""):
    return {v: render(obj, v, tag) for v in VIEWS}


def compare(label, a, b):
    for view in VIEWS:
        d = np.abs(a[view] - b[view]).max(axis=2)
        mean, bad = float(d.mean()), float((d > 0.1).mean())
        check_(f"{label}: {view} render matches (mean {mean * 255:.2f}/255, "
               f"{bad:.2%} of pixels off by more than 10%)", mean < 2.0 / 255 and bad < 0.015)


def corner_uvs(obj):
    """{(face normal, corner position from the part's low corner): uv} on the render UV map."""
    me = obj.data
    uv = next(u for u in me.uv_layers if u.active_render)
    mw = obj.matrix_world
    world = [mw @ v.co for v in me.vertices]
    lo = np.min(np.array(world), axis=0)
    out = {}
    for p in me.polygons:
        n = tuple(np.round(np.array((mw.to_3x3() @ p.normal).normalized()), 2))
        for li in p.loop_indices:
            key = (n, tuple(np.round(np.array(world[me.loops[li].vertex_index]) - lo, 2)))
            out[key] = tuple(np.round(np.array(uv.data[li].uv), 4))
    return out


def flatten_op(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    return bpy.ops.decal_press.flatten()


def structure(label, obj, decal_images):
    me = obj.data
    mats = [s.material for s in obj.material_slots]
    texs = [n for n in mats[0].node_tree.nodes if n.type == "TEX_IMAGE"] if mats[0] else []
    check_(f"{label}: one material with one image", len(mats) == 1 and len(texs) == 1,
           [m and m.name for m in mats])
    check_(f"{label}: no decal left, no dp:decals entry",
           not dp.object_decals(obj) and dp.META_NAME not in obj)
    check_(f"{label}: no decal UV maps left, Flattened active for render",
           not any(uv.name.startswith("UVMap Layer") for uv in me.uv_layers)
           and me.uv_layers.get("Flattened") and me.uv_layers["Flattened"].active_render,
           [uv.name for uv in me.uv_layers])
    check_(f"{label}: Decal Press's own materials removed",
           not any(dp.MADE_KEY in m for m in bpy.data.materials))
    img = texs[0].image if texs else None
    if img is not None:
        decal_px = sum(i.size[0] * i.size[1] for i in decal_images)
        check_(f"{label}: image packed, not much bigger than its decals "
               f"({img.size[0]} x {img.size[1]})", img.packed_file is not None
               and img.size[0] * img.size[1] < decal_px * 2 + 300_000)
    return img


scene = bpy.context.scene
setup_render()

# 1. Text, image and Replace decals on one part.
part = build("cube", 20)[0]
part.name = "part-a"
part.data.materials.append(body_material())
d1 = new_decal(part, lambda f: f.normal.y < -0.9, "Flat 42")
scene.decal_press_new.image = synthetic_picture()
d2 = new_decal(part, lambda f: f.normal.z > 0.9, "", kind="IMAGE")
d2.decal_press.use_key = True
d2.decal_press.key_color = (1.0, 1.0, 1.0)
d3 = new_decal(part, lambda f: f.normal.x > 0.9, "Swap", mode="REPLACE")
check_("part-a: has dp:decals before", dp.META_NAME in part)
check_("part-a: has_layers sees the layers", flatten.has_layers(part)
       and dp.layered_parts([part]) == [part])
before = renders(part, "-layers")
check_("part-a: Flatten Decals runs", flatten_op(part) == {"FINISHED"})
after = renders(part, "-flat")
compare("part-a", before, after)
flat_a = structure("part-a", part, [d1, d2, d3])
check_("part-a: has_layers is False after", not flatten.has_layers(part)
       and not dp.layered_parts([part]))

# 2. A part with a texture of its own (a checker through its UV map) and a text decal.
part = build("cube", 20)[0]
part.name = "part-b"
part.location.x = 60
part.data.materials.append(checker_material())
d4 = new_decal(part, lambda f: f.normal.y < -0.9, "Base 7")
before = renders(part, "-layers")
check_("part-b: Flatten Decals runs", flatten_op(part) == {"FINISHED"})
after = renders(part, "-flat")
compare("part-b (textured base)", before, after)
flat_b = structure("part-b", part, [d4, bpy.data.images["checker"]])
check_("part-b: the part's own UV map is kept", "UVMap" in part.data.uv_layers)

# 3. Two overlapping decals on a subdivided plate.
bpy.ops.mesh.primitive_grid_add(x_subdivisions=8, y_subdivisions=4, size=40)
part = bpy.context.object
part.name = "part-c"
part.location.x = 120
part.data.materials.append(body_material())
d5 = new_decal(part, lambda f: True, "Under")
d6 = new_decal(part, lambda f: f.calc_center_median().x < 0, "Over")
before = renders(part, "-layers")
check_("part-c: Flatten Decals runs", flatten_op(part) == {"FINISHED"})
after = renders(part, "-flat")
compare("part-c (overlap)", before, after)
flat_c = structure("part-c", part, [d5, d6])

# 4. Flatten again after more decals (the reel flattens after every sticker): faces that were a
# plain-color swatch in the first flattened image, under a coarse decal laid out in that image,
# came out black; the image's unused space was black too.
part = build("cube", 20)[0]
part.name = "part-f"
part.location.x = 240
part.data.materials.append(body_material())
d7 = new_decal(part, lambda f: f.normal.y < -0.9, "First")
d7.decal_press.text_color = (0.1, 0.1, 0.1)
check_("part-f: first Flatten runs", flatten_op(part) == {"FINISHED"})
scene.decal_press_new.image = synthetic_picture("coarse")
new_decal(part, lambda f: f.normal.y < -0.9 or f.normal.z > 0.9, "", kind="IMAGE")
d8 = new_decal(part, lambda f: f.normal.x > 0.9, "Third")
d8.decal_press.text_color = (0.1, 0.1, 0.1)
before = renders(part, "-layers")
check_("part-f: second Flatten runs", flatten_op(part) == {"FINISHED"})
after = renders(part, "-flat")
compare("part-f (flattened twice)", before, after)
img_f = part.material_slots[0].material.node_tree.nodes["Image Texture"].image
px_f = np.empty(img_f.size[0] * img_f.size[1] * 4, dtype=np.float32)
img_f.pixels.foreach_get(px_f)
black = float((px_f.reshape(-1, 4)[:, :3].max(axis=1) < 0.02).mean())
check_(f"part-f: no black texels in the flattened image ({black:.2%})", black == 0.0)

# Flatten refuses node setups it can't read, and changes nothing then.
part = build("cube", 20)[0]
part.name = "part-d"
part.location.x = 180
m = body_material()
noise = m.node_tree.nodes.new("ShaderNodeTexNoise")
m.node_tree.links.new(noise.outputs["Color"],
                      m.node_tree.nodes["Principled BSDF"].inputs["Base Color"])
part.data.materials.append(m)
new_decal(part, lambda f: f.normal.y < -0.9, "Noise")
slots = [s.material.name for s in part.material_slots]
check_("part-d: an unreadable material cancels with a message",
       flatten_op(part) == {"CANCELLED"} and [s.material.name for s in part.material_slots]
       == slots and dp.object_decals(part))

flat_materials = {n: bpy.data.objects[n].material_slots[0].material
                  for n in ("part-a", "part-b", "part-c")}

# Export the flattened parts and import them again.
if MF:
    sys.path.insert(0, MF)
    import io_mesh_3mf  # noqa: E402

    io_mesh_3mf.register()
    from io_mesh_3mf import api  # noqa: E402

    for name, flat in (("part-a", flat_a), ("part-b", flat_b), ("part-c", flat_c)):
        obj = bpy.data.objects[name]
        want = renders(obj)
        path = os.path.join(OUT, name + ".3mf")
        api.export_3mf(path, objects=[obj])
        model = zipfile.ZipFile(path).read("3D/3dmodel.model").decode()
        check_(f"{name}: the 3MF has one plain texture, no layers, no dp:decals",
               model.count("<m:texture2d ") == 1 and "multiproperties" not in model
               and "dp:decals" not in model, (model.count("<m:texture2d "),
                                              "multiproperties" in model))
        res = api.import_3mf(path)
        new = next(o for o in res.objects if o.type == "MESH")
        new.location = obj.location
        new.matrix_world = obj.matrix_world.copy()
        mats = [s.material for s in new.material_slots if s.material]
        imgs = {n.image for m in mats for n in m.node_tree.nodes
                if n.type == "TEX_IMAGE" and n.image}
        img = next(iter(imgs)) if len(imgs) == 1 else None
        check_(f"{name}: imports with one texture, same pixels",
               img is not None and tuple(img.size) == tuple(flat.size)
               and dp.pixel_hash(img) == dp.pixel_hash(flat), [i.name for i in imgs])
        # The importer builds its own Principled settings (shading only, the printer
        # ignores them): copy the flattened material's so the renders compare the texture.
        src = flat_materials[name].node_tree.nodes["Principled BSDF"]
        dst = next(n for n in mats[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        for inp in src.inputs:
            if not inp.is_linked and hasattr(inp, "default_value") and inp.name in dst.inputs \
                    and not dst.inputs[inp.name].is_linked:
                dst.inputs[inp.name].default_value = inp.default_value
        new.data.shade_flat()  # the importer may smooth normals; the original is flat
        check_(f"{name}: same UVs at every corner", corner_uvs(new) == corner_uvs(obj))
        obj.hide_render = True
        got = renders(new, "-imported")
        compare(f"{name}: re-imported", want, got)
        new.hide_render = True

    # The main path: the exporter flattens a part that still has its decal layers, and the
    # scene keeps them.
    import inspect  # noqa: E402

    if "layered_textures" in inspect.signature(api.export_3mf).parameters:
        part = build("cube", 20)[0]
        part.name = "part-e"
        part.location.x = 240
        part.data.materials.append(body_material())
        new_decal(part, lambda f: f.normal.y < -0.9, "Export 9")
        scene.decal_press_new.image = synthetic_picture("logo-e")
        d = new_decal(part, lambda f: f.normal.z > 0.9, "", kind="IMAGE")
        d.decal_press.use_key = True
        d.decal_press.key_color = (1.0, 1.0, 1.0)
        want = renders(part, "-layers")
        slots = [s.material.name for s in part.material_slots]
        uvs = [uv.name for uv in part.data.uv_layers]
        meta = part[dp.META_NAME]["value"]
        mesh_name = part.data.name
        path = os.path.join(OUT, "part-e.3mf")
        api.export_3mf(path, objects=[part], use_orca_format="STANDARD", thumbnail_mode="NONE")
        model = zipfile.ZipFile(path).read("3D/3dmodel.model").decode()
        check_("part-e: the exporter flattened it (no layers in the file)",
               "multiproperties" not in model and "<m:texture2dgroup" in model)
        check_("part-e: the scene keeps its decals, materials, UV maps and metadata",
               len(dp.object_decals(part)) == 2 and [s.material.name for s in part.material_slots]
               == slots and [uv.name for uv in part.data.uv_layers] == uvs
               and part[dp.META_NAME]["value"] == meta and part.data.name == mesh_name)
        check_("part-e: no flattened copies left behind",
               not [m for m in bpy.data.meshes if "(layers)" in m.name]
               and not [i for i in bpy.data.images if i.name.endswith("_flattened")])
        res = api.import_3mf(path)
        new = next(o for o in res.objects if o.type == "MESH")
        dp.adopt_imported([new])  # runs from a timer after an import in a real session
        new.matrix_world = part.matrix_world.copy()
        new.data.shade_flat()
        mats = [s.material for s in new.material_slots if s.material]
        check_("part-e: imports as one texture, no decal (flattened on export)",
               len(mats) == 1 and not dp.object_decals(new) and dp.META_NAME not in new)
        src = part.material_slots[0].material.node_tree.nodes["Principled BSDF"]
        dst = next(n for n in mats[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        for inp in src.inputs:
            if not inp.is_linked and hasattr(inp, "default_value") and inp.name in dst.inputs \
                    and not dst.inputs[inp.name].is_linked:
                dst.inputs[inp.name].default_value = inp.default_value
        part.hide_render = True
        compare("part-e: exported flat, re-imported", want, renders(new, "-imported"))
else:
    print("skip 3MF export and import: set MF to a folder containing io_mesh_3mf")

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} passed (renders in {OUT})")
sys.exit(1 if failed else 0)
