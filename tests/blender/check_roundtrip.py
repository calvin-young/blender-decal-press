# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Decals stay editable through a 3MF round trip with blender-3mf-io (needs its object metadata).

MF=<folder containing io_mesh_3mf> blender -b --factory-startup --python tests/blender/check_roundtrip.py

Each case adds decals on synthetic parts, exports them, imports the file into an empty scene and
checks that the decals come back as editable decals (same settings, same pixels, nothing redrawn),
and that the same edit made before export and after import gives the same pixels and UVs. Also:
several parts in one build, Strip Names & Metadata, and a file whose metadata another program
dropped (the decal stays a plain texture layer). Exits with status 1 on any failure.
"""
import os
import re
import sys
import tempfile
import zipfile

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ["MF"])
sys.argv = [sys.argv[0]]
exec(open(os.path.join(HERE, "check_decals.py")).read().split("SHAPES = [")[0])  # helpers
import io_mesh_3mf  # noqa: E402

io_mesh_3mf.register()
from io_mesh_3mf import api  # noqa: E402

import inspect  # noqa: E402

# blender-3mf-io 2.7.7-fork.20 flattens layers by default; these checks are about the layers.
KEEP = ({"layered_textures": "KEEP"}
        if "layered_textures" in inspect.signature(api.export_3mf).parameters else {})

OUT = os.environ.get("OUT") or tempfile.mkdtemp(prefix="decal_press_roundtrip_")
os.makedirs(OUT, exist_ok=True)
front = lambda f: f.normal.y < -0.9  # noqa: E731
results = []


def check_(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(f"{'ok  ' if ok else 'FAIL'} {name}{'' if ok or not detail else ': ' + str(detail)}")


def export(name, **kw):
    path = os.path.join(OUT, name + ".3mf")
    api.export_3mf(path, objects=[o for o in bpy.data.objects if o.type == "MESH"], **{**KEEP, **kw})
    return path


def model_xml(path):
    return zipfile.ZipFile(path).read("3D/3dmodel.model").decode()


def reimport(path):
    clear()
    res = api.import_3mf(path)
    return res, dp.adopt_imported()


def pixels(img):
    px = np.empty(img.size[0] * img.size[1] * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    return px.reshape(img.size[1], img.size[0], 4)


def decal_uvs(obj, img):
    """{position relative to the part's corner: uv} for the corners of the decal's faces."""
    me = obj.data
    s = img.decal_press
    slots = {i for i, slot in enumerate(obj.material_slots)
             if slot.material and any(n.image == img for n in dp.decal_nodes(slot.material))}
    world = [obj.matrix_world @ v.co for v in me.vertices]
    lo = np.min(np.array(world), axis=0)
    uv = me.uv_layers[s.uv_map]
    out = {}
    for p in me.polygons:
        if p.material_index in slots:
            for li in p.loop_indices:
                key = tuple(np.round(np.array(world[me.loops[li].vertex_index]) - lo, 3))
                out[key] = tuple(uv.data[li].uv)
    return out


def same_uvs(a, b):
    return a.keys() == b.keys() and all(
        abs(a[k][0] - b[k][0]) < 1e-4 and abs(a[k][1] - b[k][1]) < 1e-4 for k in a)


def only_decal(obj):
    decals = dp.object_decals(obj)
    return decals[0] if len(decals) == 1 else None


def edit(img, changes):
    s = img.decal_press
    for k, v in changes:
        setattr(s, k, v)


def synthetic_picture():
    """A 64 x 32 picture: a red bar and a blue square on white, for keying."""
    img = bpy.data.images.new("logo", 64, 32, alpha=True)
    px = np.ones((32, 64, 4), dtype=np.float32)
    px[8:24, 6:30, :3] = (0.9, 0.1, 0.1)
    px[4:28, 36:60, :3] = (0.1, 0.2, 0.9)
    img.pixels.foreach_set(px.ravel())
    img.pack()
    return img


def roundtrip_case(label, make, changes):
    """make() builds the scene and returns its decal; changes are applied before and after."""
    clear()
    img = make()
    obj = dp.decal_objects(img)[0]
    meta = dp._metadata(obj)
    check_(f"{label}: the object carries one dp:decals entry",
           meta and len(meta["decals"]) == 1 and meta["decals"][0]["settings"]["kind"]
           == img.decal_press.kind)
    path = export(label.replace(" ", "_"))
    model = model_xml(path)
    check_(f"{label}: the 3MF has it in the object's metadata, namespace declared",
           'xmlns:dp="urn:decal-press"' in model and re.search(
               r'<(?:\w+:)?metadatagroup>\s*<(?:\w+:)?metadata name="dp:decals" preserve="1"', model))
    exported_hash = dp.pixel_hash(img)
    settings = dp._settings_dict(img.decal_press)
    edit(img, changes)
    want_px, want_uv = pixels(img).copy(), decal_uvs(obj, img)

    res, adopted = reimport(path)
    obj = next(o for o in res.objects if o.type == "MESH")
    img = only_decal(obj)
    check_(f"{label}: imported decal is editable", img is not None and adopted == [img],
           [i.name for i in adopted])
    if img is None:
        return None
    s = img.decal_press
    got = dp._settings_dict(s)
    skip = ("font_path", "use_key") if img.decal_press.kind == "IMAGE" else ("font_path",)
    diff = {k for k in settings if k not in skip and settings[k] != got[k]
            and not (isinstance(got[k], list) and np.allclose(settings[k], got[k], atol=1e-5))
            and not (isinstance(got[k], float) and abs(settings[k] - got[k]) < 1e-5)}
    check_(f"{label}: settings come back", not diff, diff)
    check_(f"{label}: pixels unchanged and nothing redrawn on import",
           dp.pixel_hash(img) == exported_hash and img.session_uid in dp._drawn
           and dp._drawn[img.session_uid] == dp._drawn_with(s))
    check_(f"{label}: UV map is the imported layer's", s.uv_map in obj.data.uv_layers, s.uv_map)
    edit(img, changes)
    got_px = pixels(img)
    if s.kind == "TEXT":
        same = got_px.shape == want_px.shape and np.abs(got_px - want_px).max() < 0.02
    else:  # the picture is cut from the decal image: allow a pixel or two of difference
        same = (abs(got_px.shape[0] - want_px.shape[0]) <= 3
                and abs(got_px.shape[1] - want_px.shape[1]) <= 3
                and abs(got_px[..., 3].mean() - want_px[..., 3].mean()) < 0.02)
    check_(f"{label}: the same edit gives the same pixels", same,
           (got_px.shape, want_px.shape))
    check_(f"{label}: the same edit gives the same UVs", same_uvs(decal_uvs(obj, img), want_uv))
    check_(f"{label}: metadata follows the edit", np.allclose(
        dp._metadata(obj)["decals"][0]["settings"][changes[0][0]], changes[0][1], atol=1e-5)
        if not isinstance(changes[0][1], str)
        else dp._metadata(obj)["decals"][0]["settings"][changes[0][0]] == changes[0][1])
    return obj, img, path


def make_text():
    obj, _ = build("cube", 20)
    obj.data.materials.append(body_material())
    return add_decal(obj, front, "Layer 42")[1]


def make_image():
    obj, _ = build("plate", 40)
    obj.data.materials.append(body_material())
    scene.decal_press_new.image = synthetic_picture()
    img = add_decal(obj, lambda f: f.normal.z > 0.9, "", kind="IMAGE")[1]
    img.decal_press.use_key = True
    img.decal_press.key_color = (1.0, 1.0, 1.0)
    return img


def make_replace():
    scene.decal_press_new.mode = "REPLACE"
    try:
        obj, _ = build("cube", 20)
        obj.data.materials.append(body_material())
        return add_decal(obj, front, "Swap")[1]
    finally:
        scene.decal_press_new.mode = "LAYER"


# Text decal: content, placement and look edits.
r = roundtrip_case("text decal", make_text,
                   [("text", "Hello 7"), ("offset", (1.5, -0.5)), ("text_color", (0.1, 0.4, 0.9))])
if r:
    obj, img, text_path = r
    mat = next(sl.material for sl in obj.material_slots if sl.material and dp.decal_nodes(sl.material))
    base = mat.get(dp.BASE_KEY)
    check_("text decal: its material knows the base material it was layered over",
           isinstance(base, bpy.types.Material) and base.name.startswith("Body"), base)
    bpy.ops.decal_press.remove(image=img.name)
    names = {sl.material.name for sl in obj.material_slots if sl.material}
    check_("text decal: Remove gives the faces back the base material, no decal left",
           not dp.object_decals(obj) and all(n.startswith("Body") for n in names)
           and dp.META_NAME not in obj, names)

# Image decal, keyed: its picture is cut back out of the decal image.
r = roundtrip_case("image decal", make_image, [("scale", 0.7), ("angle", 0.3)])
if r:
    obj, img, _ = r
    src = img.decal_press.source
    check_("image decal: the picture is back, already keyed (Remove Color off)",
           src is not None and not src.decal_press.is_decal and src.name.startswith("logo")
           and not img.decal_press.use_key and abs(src.size[0] / src.size[1] - 2.0) < 0.1,
           src and tuple(src.size))

# Replace Material decal.
r = roundtrip_case("replace decal", make_replace, [("text", "Swap 2"), ("background_color",
                                                                          (1.0, 0.9, 0.2))])
if r:
    obj, img, _ = r
    check_("replace decal: still Replace, opaque", img.decal_press.mode == "REPLACE"
           and pixels(img)[..., 3].min() > 0.99)

def make_placed():
    """A decal placed in Object Mode (Place Decal) on a turned, moved, scaled part."""
    from decal_press import place
    from mathutils import Vector
    obj, _ = build("cube", 20)
    obj.data.materials.append(body_material())
    obj.location, obj.rotation_euler, obj.scale = (5, -3, 2), (0.2, 0.1, 0.6), (1.5, 1, 1)
    bpy.context.view_layer.update()
    mw = obj.matrix_world
    n = (mw.to_3x3().inverted().transposed() @ Vector((0, -1, 0))).normalized()
    u = (mw.to_3x3() @ Vector((1, 0, 0)))
    u = (u - n * u.dot(n)).normalized()
    centre = mw @ Vector((2, -10, 1))
    face = next(p.index for p in obj.data.polygons if p.normal.y < -0.9)
    hit = place.Hit(obj, centre, n, face, Vector((0, 0)), None)
    p = place.Placement(obj=obj, center=centre, normal=n, u=u, v=n.cross(u), width=14,
                        height=6, seed=hit, missed=0, steep=0, clicked=False)
    scene.decal_press_new.kind, scene.decal_press_new.text = "TEXT", "Placed 3"
    return dp.place_decal(bpy.context, p, scene.decal_press_new)[0]


# Placed decal: its frame is stored in the part's own space and comes back with it.
r = roundtrip_case("placed decal", make_placed, [("offset", (1.0, 0.5)), ("text", "Placed 4")])
if r:
    check_("placed decal: still placed after import", r[1].decal_press.placed)

# Several parts in one build (as Bucket Builder exports them): each keeps its own decals,
# and a linked copy keeps the decals of the part it copies.
clear()
a, _ = build("cube", 20)
a.name = "part-a"
a.data.materials.append(body_material())
add_decal(a, front, "Part A")
b, _ = build("plate", 40)
b.name = "part-b"
b.location.x = 60
b.data.materials.append(body_material())
add_decal(b, lambda f: f.normal.z > 0.9, "Part B")
scene.decal_press_new.image = synthetic_picture()
add_decal(b, lambda f: f.normal.z < -0.9, "", kind="IMAGE")
copy = a.copy()
copy.name = "part-a-copy"
copy.location.x = -60
scene.collection.objects.link(copy)
path = export("build")
model = model_xml(path)
entries = re.findall(r'<(?:\w+:)?metadata name="dp:decals"', model)
check_("build: one dp:decals entry per part object in the XML", len(entries) >= 2, len(entries))
res, adopted = reimport(path)
parts = [o for o in res.objects if o.type == "MESH"]
texts = sorted(sorted((i.decal_press.kind, i.decal_press.text) for i in dp.object_decals(o))
               for o in parts)
want = sorted([[("TEXT", "Part A")], [("TEXT", "Part A")],
               sorted([("TEXT", "Part B"), ("IMAGE", "")])])
check_("build: every part's decals come back editable on the right part", texts == want, texts)
check_("build: no decal reported missing", not any(dp.unmatched.values()), dp.unmatched)
tb = next((i for o in parts for i in dp.object_decals(o) if i.decal_press.text == "Part B"), None)
if tb:
    tb.decal_press.text = "Part B2"
    check_("build: an edit redraws that decal", dp.pixel_hash(tb) != "" and tb.name ==
           "Decal_Part_B2" and tb.decal_press.letter_mm > 0)

# Strip Names & Metadata leaves the entry out.
clear()
make_text()
model = model_xml(export("stripped", strip_identifying_data=True))
check_("Strip Names & Metadata leaves dp:decals out", "dp:decals" not in model)

# Another program dropped the metadata: the decal is a plain texture layer, not editable.
src = os.path.join(OUT, "text_decal.3mf")
dropped = os.path.join(OUT, "metadata_dropped.3mf")
with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dropped, "w", zipfile.ZIP_DEFLATED) as zout:
    for item in zin.infolist():
        data = zin.read(item.filename)
        if item.filename == "3D/3dmodel.model":
            data = re.sub(rb"<(\w+:)?metadatagroup>.*?</(\w+:)?metadatagroup>", b"", data, flags=re.S)
        zout.writestr(item, data)
check_("metadata dropped: the test file really has none", "dp:decals" not in model_xml(dropped))
res, adopted = reimport(dropped)
obj = next(o for o in res.objects if o.type == "MESH")
layered = [sl.material for sl in obj.material_slots if sl.material and any(
    n.type == "TEX_IMAGE" for n in sl.material.node_tree.nodes)]
check_("metadata dropped: imports as a texture layer, not a decal, nothing reported",
       not adopted and not dp.object_decals(obj) and layered and not dp.unmatched)

# Exported with Layered Textures: Flatten (the 3MF add-on's default since fork.20): the decals are
# one plain texture, so the entry is dropped quietly and the panel says why.
if KEEP:
    clear()
    make_text()
    path = export("flattened_on_export", layered_textures="FLATTEN")
    check_("flattened on export: no layers in the file", "multiproperties" not in model_xml(path))
    res, adopted = reimport(path)
    obj = next(o for o in res.objects if o.type == "MESH")
    check_("flattened on export: imports as one texture, entry dropped, not reported missing",
           not adopted and not dp.object_decals(obj) and dp.META_NAME not in obj
           and not dp.unmatched.get(obj.session_uid)
           and dp.flattened_on_export.get(obj.session_uid) == 1)

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
