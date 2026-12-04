# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Replace Material decals from 0.9.0 and earlier become layered decals (DECISIONS D-021).

[MF=<folder with io_mesh_3mf>] blender -b --factory-startup --python tests/blender/check_legacy.py

Opens fixtures/replace-0.9.0.blend (made by 0.9.0, see fixtures/make_replace_fixture.py):
both Replace decals are layered decals now, over the material their faces had (White
where they had none), on a UV map of their own, without the old background; they can be
edited, removed (faces back as before, nothing left over), saved and opened again. With
MF, fixtures/replace-0.9.0.3mf imported comes back as layered decals too.
Exits with status 1 on any failure.
"""
import os
import sys
import tempfile

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
sys.path.insert(0, os.path.join(HERE, "..", ".."))
bpy.ops.wm.read_factory_settings(use_empty=True)
import decal_press as dp  # noqa: E402

dp.register()
results = []


def check(name, ok):
    results.append((name, ok))
    print(f"{'ok  ' if ok else 'FAIL'} {name}")


def decal(text):
    return next((i for i in bpy.data.images if i.decal_press.is_decal
                 and i.decal_press.text == text), None)


def layered(img):
    """(material, base) for each material showing img, and whether each blends it."""
    out = []
    for mat in dp.decal_materials(img):
        mix = any(n.type == "MIX" and n.data_type == "RGBA" for n in mat.node_tree.nodes)
        out.append((mat, mat.get(dp.BASE_KEY), mix))
    return out


def alpha(img):
    px = np.empty(img.size[0] * img.size[1] * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    return px[3::4]


def check_converted(label):
    pink, plain = bpy.data.objects["part_pink"], bpy.data.objects["part_plain"]
    check(f"{label}: no Replace decal left", not dp.legacy_replace_decals())
    for text, obj, base in (("Old 1", pink, "Body"), ("Old 2", plain, "White")):
        img = decal(text)
        check(f"{label}: {text} is still a decal", img is not None)
        if img is None:
            continue
        mats = layered(img)
        check(f"{label}: {text} blends over its faces' material ({base})",
              len(mats) == 1 and mats[0][2] and isinstance(mats[0][1], bpy.types.Material)
              and mats[0][1].name == base)
        check(f"{label}: {text} reads a UV map of its own",
              img.decal_press.uv_map.startswith("UVMap Layer")
              and img.decal_press.uv_map in obj.data.uv_layers)
        check(f"{label}: {text} has no background now (transparent pixels)",
              (alpha(img) < 0.01).mean() > 0.3)
        check(f"{label}: {text} has no old settings left",
              "mode" not in img.decal_press and "background_color" not in img.decal_press)
        check(f"{label}: {text} on {obj.name}'s 3MF metadata",
              text in str(obj.get(dp.META_NAME, {}).get("value", "")))
    check(f"{label}: no Replace material left",
          not [m for m in bpy.data.materials if m.users and m.name.startswith("Decal_Old")])


# 1. Opening a file made by 0.9.0.
bpy.ops.wm.open_mainfile(filepath=os.path.join(FIXTURES, "replace-0.9.0.blend"))
check_converted("opened")

img = decal("Old 1")
img.decal_press.text = "New 1"
check("edited: the text redraws", img.decal_press.text == "New 1" and (alpha(img) < 0.01).any())
img.decal_press.text = "Old 1"

# 2. Saved and opened again: nothing to convert, nothing changes.
path = os.path.join(tempfile.mkdtemp(prefix="decal_press_legacy_"), "saved.blend")
bpy.ops.wm.save_as_mainfile(filepath=path)
bpy.ops.wm.open_mainfile(filepath=path)
check_converted("reopened")

# 3. Remove gives the faces back their material, the empty slot back, nothing left over.
for text, obj_name in (("Old 1", "part_pink"), ("Old 2", "part_plain")):
    obj = bpy.data.objects[obj_name]
    bpy.context.view_layer.objects.active = obj
    img = decal(text)
    bpy.ops.decal_press.remove(image=img.name)
pink, plain = bpy.data.objects["part_pink"], bpy.data.objects["part_plain"]
check("removed: the pink part has its material back",
      [s.material.name if s.material else None for s in pink.material_slots] == ["Body"])
check("removed: the plain part has its empty slot back",
      [s.material for s in plain.material_slots] == [None])
check("removed: no decal materials or White left",
      sorted(m.name for m in bpy.data.materials if m.users) == ["Body"])
check("removed: no decal UV maps left",
      not [u for o in (pink, plain) for u in o.data.uv_layers if u.name.startswith("UVMap Layer")])

# 4. A 3MF exported by 0.9.0 (Keep Layers) imports as layered decals.
if os.environ.get("MF"):
    sys.path.insert(0, os.environ["MF"])
    import io_mesh_3mf  # noqa: E402
    io_mesh_3mf.register()
    from io_mesh_3mf import api  # noqa: E402
    bpy.ops.wm.read_factory_settings(use_empty=True)
    api.import_3mf(os.path.join(FIXTURES, "replace-0.9.0.3mf"))
    dp.adopt_imported()
    check("3MF: no Replace decal left", not dp.legacy_replace_decals())
    for text in ("Old 1", "Old 2"):
        img = decal(text)
        mats = layered(img) if img else []
        check(f"3MF: {text} is a layered decal",
              img is not None and len(mats) == 1 and mats[0][2]
              and (alpha(img) < 0.01).mean() > 0.3)
else:
    print("(MF not set: 3MF import skipped)")

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
