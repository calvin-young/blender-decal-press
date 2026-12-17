# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Checks Blender's limit of 8 UV maps per mesh, one per decal (#23).

blender -b --factory-startup --python tests/blender/check_uv_limit.py

Fills a cube with decals until the limit: the count of decals left, the refusal of Add Decal
and Place Decal with a message pointing at Flatten Decals (not a silent failure), the part's own
UV maps counting too, Flatten Decals freeing the maps, a leftover map reused at the limit, and a
decal whose map went missing at the limit refusing to refit instead of drawing through another.
Prints one line per check; exits with status 1 if anything fails. About 10 s.
"""
import os
import sys
from types import SimpleNamespace

import bmesh
import bpy

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
bpy.ops.wm.read_factory_settings(use_empty=True)
import decal_press as dp  # noqa: E402

dp.register()
FAILS = []


def ok(name, cond):
    print(f"{'ok  ' if cond else 'FAIL'} {name}")
    if not cond:
        FAILS.append(name)


def clear():
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.images):
        for item in list(coll):
            coll.remove(item)


def cube():
    """A 20 mm cube with one UV map (as made) and a material."""
    bpy.ops.mesh.primitive_cube_add(size=20)
    obj = bpy.context.object
    obj.data.materials.append(bpy.data.materials.new("Body"))
    return obj


def add(obj, text):
    """Add Decal on the cube's top face, as a user would. Returns (result, messages)."""
    for o in bpy.context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(obj.data)
    for f in bm.faces:
        f.select = f.normal.z > 0.9
    bmesh.update_edit_mesh(obj.data)
    new = bpy.context.scene.decal_press_new
    new.kind, new.text = "TEXT", text
    try:
        result = bpy.ops.decal_press.add()
    except RuntimeError as err:  # a WARNING report doesn't raise; an ERROR would
        result = {"ERROR", str(err)}
    bpy.ops.object.mode_set(mode="OBJECT")
    return result


clear()
obj = cube()
ok("a fresh part with one UV map has room for 7 decals", dp.uv_maps_left(obj) == 7)
results = [add(obj, f"D{k}") for k in range(1, 8)]
ok("7 decals go on a part that has its own UV map",
   all(r == {"FINISHED"} for r in results) and len(dp.object_decals(obj)) == 7)
ok("the 8 UV maps are full and none is left", len(obj.data.uv_layers) == 8
   and dp.uv_maps_left(obj) == 0)
ok("each decal reads a UV map that exists",
   all(i.decal_press.uv_map in obj.data.uv_layers for i in dp.object_decals(obj)))

problem = dp.uv_limit_problem(obj)
ok("the limit message names the limit and Flatten Decals",
   problem is not None and "8" in problem and "Flatten Decals" in problem)
before = len(bpy.data.images)
r = add(obj, "D8")
ok("Add Decal at the limit stops cleanly (CANCELLED), adding nothing",
   r == {"CANCELLED"} and len(bpy.data.images) == before and len(obj.data.uv_layers) == 8)
ok("Place Decal at the limit stops with the same message",
   dp.placement_problem(obj, bpy.context.scene.decal_press_new) == problem)

# One left: the panel's note, drawn into a stand-in layout.
clear()
obj = cube()
for k in range(1, 7):
    add(obj, f"D{k}")
ok("6 decals and the part's own map leave 1 decal", dp.uv_maps_left(obj) == 1)


class Layout:
    def __init__(self, out):
        self.out = out

    def box(self):
        return self

    def column(self, align=False):
        return self

    def label(self, text="", icon="NONE"):
        self.out.append(text)

    def operator(self, idname, **kw):
        self.out.append(idname)
        return SimpleNamespace()


lines = []
dp._draw_uv_room(Layout(lines), obj)
ok("the panel says 1 decal is left and Flatten Decals frees the maps",
   any("1 decal left before Blender's limit of 8 UV maps" in t for t in lines)
   and any("Flatten Decals frees them" in t for t in lines))
add(obj, "D7")
lines = []
dp._draw_uv_room(Layout(lines), obj)
ok("at the limit the panel offers the Flatten Decals button",
   dp.DECALPRESS_OT_flatten.bl_idname in lines)
lines = []
clear()
obj = cube()
dp._draw_uv_room(Layout(lines), obj)
ok("with plenty of room the panel says nothing", lines == [])

# The part's own UV maps count too.
clear()
obj = cube()
for k in range(3):
    obj.data.uv_layers.new(name=f"Own {k}")
ok("a part with 4 UV maps of its own has room for 4 decals", dp.uv_maps_left(obj) == 4)
results = [add(obj, f"D{k}") for k in range(1, 6)]
ok("the 5th decal on it is refused, the first 4 go on",
   results[:4] == [{"FINISHED"}] * 4 and results[4] == {"CANCELLED"}
   and len(dp.object_decals(obj)) == 4)
for k in range(1, 8):
    obj.data.uv_layers.new(name=f"More {k}")
ok("a part whose own maps fill all 8 has no room and still gets a message",
   len(obj.data.uv_layers) == 8 and dp.uv_maps_left(obj) == 0
   and dp.uv_limit_problem(obj) is not None)

# Flatten Decals (only that part) frees the maps, and adding works again.
clear()
obj = cube()
other = cube()
other.location.x = 40
for k in range(1, 8):
    add(obj, f"D{k}")
add(other, "Other")
bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.objects.active = obj
r = bpy.ops.decal_press.flatten(only=obj.name)
ok("Flatten Decals (offered at the limit) flattens only the full part",
   r == {"FINISHED"} and not dp.object_decals(obj) and len(dp.object_decals(other)) == 1)
ok("after flattening there is room again", dp.uv_maps_left(obj) >= 6)
ok("and a new decal goes on", add(obj, "After") == {"FINISHED"}
   and len(dp.object_decals(obj)) == 1)

# A decal map nothing reads any more is reused at the limit.
clear()
obj = cube()
for k in range(1, 8):
    add(obj, f"D{k}")
obj.data.uv_layers.remove(obj.data.uv_layers["UVMap Layer 7"])
obj.data.uv_layers.new(name="UVMap Layer 9")  # a leftover, e.g. from an import
img7 = next(i for i in dp.object_decals(obj) if i.decal_press.uv_map == "UVMap Layer 7")
bpy.context.view_layer.objects.active = obj
bpy.ops.decal_press.remove(image=img7.name)
ok("a leftover decal map counts as room", dp.uv_maps_left(obj) >= 1)
ok("and the next decal reuses it", add(obj, "Reuse") == {"FINISHED"}
   and len(obj.data.uv_layers) <= 8
   and all(i.decal_press.uv_map in obj.data.uv_layers for i in dp.object_decals(obj)))

# A decal whose map went missing at the limit: Refit reports it, no silent map, no crash.
clear()
obj = cube()
for k in range(1, 8):
    add(obj, f"D{k}")
img = dp.object_decals(obj)[0]
obj.data.uv_layers.remove(obj.data.uv_layers[img.decal_press.uv_map])
obj.data.uv_layers.new(name="Someone else's")
bpy.context.view_layer.objects.active = obj
r = bpy.ops.decal_press.refit(image=img.name)
ok("Refit of a decal whose map is gone at the limit reports it instead of failing",
   r == {"FINISHED"} and len(dp.refit_problems) == 1
   and "Flatten Decals" in dp.refit_problems[0] and len(obj.data.uv_layers) == 8)
bpy.ops.object.mode_set(mode="EDIT")
r = bpy.ops.decal_press.refit(image=img.name)
bpy.ops.object.mode_set(mode="OBJECT")
ok("the same in Edit Mode, without a 9th map slipping in through bmesh",
   r == {"FINISHED"} and len(dp.refit_problems) == 1 and len(obj.data.uv_layers) == 8)

print(f"\n{len(FAILS)} failing checks")
sys.exit(1 if FAILS else 0)
