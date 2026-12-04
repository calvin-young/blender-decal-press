# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Makes replace-0.9.0.blend and replace-0.9.0.3mf: Replace Material decals as Decal Press
0.9.0 wrote them, for check_legacy.py. Run with 0.9.0 (the last version with Replace):

    git worktree add /tmp/dp090 v0.9.0
    MF=<folder with io_mesh_3mf> DP=/tmp/dp090 blender -b --factory-startup \\
        --python tests/blender/fixtures/make_replace_fixture.py

Synthetic: two 20 mm cubes, one with a pink material and one with none.
"""
import os
import sys

import bmesh
import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ["DP"])
sys.path.insert(0, os.environ["MF"])
bpy.ops.wm.read_factory_settings(use_empty=True)
import decal_press as dp  # noqa: E402
import io_mesh_3mf  # noqa: E402

dp.register()
io_mesh_3mf.register()
from io_mesh_3mf import api  # noqa: E402

scene = bpy.context.scene


def cube(name, x, material):
    bpy.ops.mesh.primitive_cube_add(size=20, location=(x, 0, 0))
    obj = bpy.context.object
    obj.name = obj.data.name = name
    if material:
        m = bpy.data.materials.new("Body")
        m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.8, 0.35, 0.45, 1)
        obj.data.materials.append(m)
    return obj


def replace_decal(obj, text, normal):
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(obj.data)
    for f in bm.faces:
        f.select = f.normal.dot(normal) > 0.9
    bmesh.update_edit_mesh(obj.data)
    scene.decal_press_new.mode = "REPLACE"
    scene.decal_press_new.kind = "TEXT"
    scene.decal_press_new.text = text
    bpy.ops.decal_press.add()
    bpy.ops.object.mode_set(mode="OBJECT")


a = cube("part_pink", 0, True)
b = cube("part_plain", 40, False)
replace_decal(a, "Old 1", (0, -1, 0))
replace_decal(b, "Old 2", (0, -1, 0))
img = next(i for i in bpy.data.images if i.decal_press.text == "Old 1")
img.decal_press.background_color = (1.0, 0.9, 0.2)  # a background unlike the material
for i in bpy.data.images:
    if i.decal_press.is_decal:
        i.pack()
# Only the scene and what it uses: no window manager (recent folders, operator history).
bpy.data.libraries.write(os.path.join(HERE, "replace-0.9.0.blend"), {scene},
                         path_remap="NONE", fake_user=False, compress=True)
api.export_3mf(os.path.join(HERE, "replace-0.9.0.3mf"), objects=[a, b],
               layered_textures="KEEP", use_orca_format="STANDARD", thumbnail_mode="NONE")
