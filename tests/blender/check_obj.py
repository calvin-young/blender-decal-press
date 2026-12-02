# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Export OBJ: decals baked into a texture next to the .obj, and the scene left as it was.

blender -b --factory-startup --python tests/blender/check_obj.py

Synthetic parts in a file that was never saved: a cube with a text, an image and a Replace decal;
a cube with a texture of its own and a text decal; a linked duplicate; a part without decals.
Exports with Decal Press's Export OBJ and checks the .mtl (one map_Kd per decal part, a PNG next to
the .obj with no space in its name), that the scene is unchanged (materials, UV maps, mesh names,
no new images, materials or meshes, decals still there), Selected Only, Edit Mode, and that the
re-imported OBJ renders like the decal layers (Cycles, front, top and side). Then checks that
Blender's own OBJ export of the same parts writes no texture, which is why the button exists.
Exits with status 1 on any failure. OUT= keeps the files.
"""
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.argv = [sys.argv[0]]
# check_flatten.py's helpers (which load check_decals.py's): parts, decals, renders, compare.
exec(open(os.path.join(HERE, "check_flatten.py")).read().split(
    "\nscene = bpy.context.scene\nsetup_render()")[0])

scene = bpy.context.scene
setup_render()


def state():
    """What the export must leave as it was."""
    objs = {}
    for o in scene.objects:
        if o.type != "MESH":
            continue
        objs[o.name] = (o.data.name, [s.material.name if s.material else None
                                      for s in o.material_slots],
                        [uv.name for uv in o.data.uv_layers], o.data.uv_layers.active.name
                        if o.data.uv_layers.active else None, len(dp.object_decals(o)),
                        str(o.get(dp.META_NAME, {}).get("value")) if dp.META_NAME in o else None)
    return (objs, sorted(i.name for i in bpy.data.images), sorted(m.name for m in bpy.data.materials),
            sorted(m.name for m in bpy.data.meshes))


def select(*objs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]


def map_kd(mtl):
    return [ln.split(None, 1)[1].strip() for ln in open(mtl) if ln.startswith("map_Kd")]


# Parts, in a file that was never saved.
check_("the file has never been saved", not bpy.data.filepath)
part_a = build("cube", 20)[0]
part_a.name = "part a"  # a space: the PNG's name must not have one
part_a.data.materials.append(body_material())
new_decal(part_a, lambda f: f.normal.y < -0.9, "Obj 42")
scene.decal_press_new.image = synthetic_picture()
d2 = new_decal(part_a, lambda f: f.normal.z > 0.9, "", kind="IMAGE")
d2.decal_press.use_key = True
d2.decal_press.key_color = (1.0, 1.0, 1.0)
new_decal(part_a, lambda f: f.normal.x > 0.9, "Swap", mode="REPLACE")

part_b = build("cube", 20)[0]
part_b.name = "part-b"
part_b.location.x = 60
part_b.data.materials.append(checker_material())
new_decal(part_b, lambda f: f.normal.y < -0.9, "Base 7")

twin = part_a.copy()  # linked duplicate: same mesh
twin.name = "part a twin"
twin.location.x = -60
scene.collection.objects.link(twin)

plain = build("cube", 20)[0]
plain.name = "part-plain"
plain.location.x = 120
plain.data.materials.append(body_material())

want = {o.name: renders(o, "-layers") for o in (part_a, part_b)}
before = state()

# 1. Everything, from Object Mode.
folder = os.path.join(OUT, "all")
os.makedirs(folder, exist_ok=True)
path = os.path.join(folder, "parts.obj")
select(part_a)
res = bpy.ops.decal_press.export_obj(filepath=path)
check_("Export OBJ runs", res == {"FINISHED"}, res)
mtl = os.path.join(folder, "parts.mtl")
maps = map_kd(mtl) if os.path.exists(mtl) else []
check_("the .mtl has a texture for each mesh with decals (one shared by the twin)",
       len(set(maps)) == 2, maps)
check_("each texture is a PNG next to the .obj, without spaces in its name",
       maps and all(os.path.exists(os.path.join(folder, m)) and " " not in m
                    and m.endswith(".png") for m in maps), sorted(os.listdir(folder)))
check_("the scene is exactly as it was (materials, UV maps, meshes, images, decals)",
       state() == before)
check_("no temporary folder or image left behind",
       not any(i.filepath and "decal_press_obj_" in i.filepath for i in bpy.data.images))

# The OBJ, imported again, renders like the decal layers.
bpy.ops.wm.obj_import(filepath=path)
imported = {o.name: o for o in bpy.context.selected_objects}
for name in ("part a", "part-b"):
    src = bpy.data.objects[name]
    new = next((o for n, o in imported.items() if n.startswith(name.replace(" ", "_"))
                or n.startswith(name)), None)
    if new is None:
        check_(f"{name}: in the imported OBJ", False, list(imported))
        continue
    new.data.shade_flat()
    mats = [s.material for s in new.material_slots if s.material]
    # The importer makes its own Principled settings from Ns, Ks, ...: copy the part's so the
    # renders compare the texture.
    ref = next(n for n in bpy.data.objects[name].material_slots[0].material.node_tree.nodes
               if n.type == "BSDF_PRINCIPLED")
    for m in mats:
        dst = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        for inp in ref.inputs:
            if not inp.is_linked and hasattr(inp, "default_value") and inp.name in dst.inputs \
                    and not dst.inputs[inp.name].is_linked:
                dst.inputs[inp.name].default_value = inp.default_value
    src.hide_render = True
    compare(f"{name}: re-imported OBJ", want[name], renders(new, "-obj"))
    src.hide_render = False
for o in imported.values():
    bpy.data.objects.remove(o)

# 2. Selected Only, from Edit Mode.
for o in [o for o in scene.objects if o.type == "MESH" and o.hide_render]:
    o.hide_render = False
before = state()
folder = os.path.join(OUT, "selected")
os.makedirs(folder, exist_ok=True)
path = os.path.join(folder, "one.obj")
select(part_b)
bpy.ops.object.mode_set(mode="EDIT")
res = bpy.ops.decal_press.export_obj(filepath=path, export_selected_objects=True)
check_("Selected Only from Edit Mode runs and stays in Edit Mode",
       res == {"FINISHED"} and bpy.context.mode == "EDIT_MESH", (res, bpy.context.mode))
bpy.ops.object.mode_set(mode="OBJECT")
maps = map_kd(os.path.join(folder, "one.mtl"))
objs = [ln.split(None, 1)[1].strip() for ln in open(path) if ln.startswith("o ")]
check_("Selected Only writes the selected part and its one texture",
       len(maps) == 1 and objs == ["part-b"], (maps, objs))
check_("the scene is unchanged after the Edit Mode export", state() == before)

# 3. Blender's own OBJ export loses the decals (the reason for the button).
folder = os.path.join(OUT, "plain")
os.makedirs(folder, exist_ok=True)
path = os.path.join(folder, "plain.obj")
select(part_a)
bpy.ops.wm.obj_export(filepath=path, export_selected_objects=True, path_mode="COPY")
check_("Blender's own OBJ export writes no texture for the decal part",
       not map_kd(os.path.join(folder, "plain.mtl")))

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
print(f"Files in {OUT}")
sys.exit(1 if failed else 0)
