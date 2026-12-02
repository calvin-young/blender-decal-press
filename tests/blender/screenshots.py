# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Screenshots of decals in a real Blender window, for looking at, not judging.

tests/blender/window.sh screenshots.py [--out DIR] [--keep]

A fresh user config opens on Blender's Quick Setup splash. Point BLENDER_USER_CONFIG at a folder
whose userpref.blend has the splash turned off (tests/blender/window.sh does this).

Sets up synthetic parts (the default 2 mm cube, a 100 mm block with its scale
not applied, a cylinder and Suzanne without materials), adds text decals with
the real operator, and saves window screenshots: front and back in Material
Preview, front in Solid shading, the Material tab's panel (Edit and Object Mode), the Export
OBJ dialog and Blender's OBJ dialog with Decal Press's note; with MF set to a
folder containing io_mesh_3mf, also its export dialog with Decal Press's note.
"""
import os
import sys

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import decal_press as dp  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[argv.index("--out") + 1] if "--out" in argv else os.path.expanduser("~/decal_press_tests/window")
KEEP = "--keep" in argv
os.makedirs(OUT, exist_ok=True)
dp.register()


def area(kind):
    win = bpy.context.window_manager.windows[0]
    a = next(a for a in win.screen.areas if a.type == kind)
    return win, a, next(r for r in a.regions if r.type == "WINDOW")


def view(axis, shading="MATERIAL"):
    win, a, r = area("VIEW_3D")
    a.spaces[0].shading.type = shading
    a.spaces[0].overlay.show_floor = False
    with bpy.context.temp_override(window=win, area=a, region=r):
        bpy.ops.view3d.view_axis(type=axis)
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.view3d.view_selected()
        bpy.ops.object.select_all(action="DESELECT")


def add_text(obj, pick, text):
    bpy.context.view_layer.objects.active = obj
    for o in bpy.context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(obj.data)
    for f in bm.faces:
        f.select = pick(f)
    bmesh.update_edit_mesh(obj.data)
    new = bpy.context.scene.decal_press_new
    new.kind, new.text = "TEXT", text
    print("add", text, bpy.ops.decal_press.add())
    bpy.ops.object.mode_set(mode="OBJECT")


def setup():
    scene = bpy.context.scene
    for name in ("Camera", "Light"):
        bpy.data.objects.remove(bpy.data.objects[name])
    cube = bpy.data.objects["Cube"]  # 2 mm, with its default material
    add_text(cube, lambda f: f.normal.y < -0.9, "Cube 2mm")

    bpy.ops.mesh.primitive_cube_add(size=1, location=(6, 0, 0))
    block = bpy.context.object
    block.scale = (4, 1.5, 2)  # 4 x 1.5 x 2 mm, scale not applied
    add_text(block, lambda f: f.normal.y < -0.9, "Unapplied")

    bpy.ops.mesh.primitive_cylinder_add(radius=1.5, depth=3, location=(-6, 0, 0), vertices=48)
    add_text(bpy.context.object, lambda f: f.normal.z > 0.9, "Cap")

    bpy.ops.mesh.primitive_monkey_add(size=3, location=(0, 0, 4))
    add_text(bpy.context.object, lambda f: f.normal.y < -0.5, "Suzanne")
    bpy.context.view_layer.objects.active = cube
    scene.render.engine = "BLENDER_EEVEE"


def shot(name, window=0):
    path = os.path.join(OUT, name + ".png")
    win = bpy.context.window_manager.windows[window]
    with bpy.context.temp_override(window=win):
        bpy.ops.screen.screenshot(filepath=path)
    print("shot", path)


def edit_mode(name):
    obj = bpy.data.objects[name]
    for o in bpy.context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")


STEPS = [
    lambda: setup(),
    lambda: view("FRONT"),
    lambda: shot("front_material"),
    lambda: view("BACK"),
    lambda: shot("back_material"),
    lambda: view("FRONT", "SOLID"),
    lambda: shot("front_solid"),
    lambda: setattr(area("PROPERTIES")[1].spaces[0], "context", "MATERIAL"),
    lambda: shot("material_tab"),
    lambda: edit_mode("Cube.001"),
    lambda: shot("material_tab_edit"),
]


def object_mode():
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.objects.active = bpy.data.objects["Cube"]
    bpy.data.objects["Cube"].select_set(True)


def invoke(op):
    """Open an export dialog (op: a bpy.ops operator) from the 3D Viewport."""
    win, a, r = area("VIEW_3D")
    with bpy.context.temp_override(window=win, area=a, region=r):
        op("INVOKE_DEFAULT")


def close_dialog():
    win = bpy.context.window_manager.windows[-1]
    a = next(a for a in win.screen.areas if a.type == "FILE_BROWSER")
    with bpy.context.temp_override(window=win, area=a):
        bpy.ops.file.cancel()


STEPS += [
    object_mode,
    lambda: shot("material_tab_object"),
    lambda: invoke(bpy.ops.decal_press.export_obj),
    lambda: None,
    lambda: shot("export_obj_dialog", -1),
    close_dialog,
    lambda: invoke(bpy.ops.wm.obj_export),
    lambda: None,
    lambda: scroll_options(),
    lambda: shot("obj_dialog_note", -1),
    close_dialog,
]


def export_dialog():
    """Open blender-3mf-io's export dialog (MF=<folder with io_mesh_3mf>) to show the decal note."""
    sys.path.insert(0, os.environ["MF"])
    import io_mesh_3mf
    io_mesh_3mf.register()
    bpy.ops.object.mode_set(mode="OBJECT")
    win, a, r = area("VIEW_3D")
    with bpy.context.temp_override(window=win, area=a, region=r):
        bpy.ops.export_mesh.threemf("INVOKE_DEFAULT")


def scroll_options():
    """Scroll the export options to the bottom, where add-on notes are drawn."""
    win = bpy.context.window_manager.windows[-1]
    a = next(a for a in win.screen.areas if a.type == "FILE_BROWSER")
    r = next(r for r in a.regions if r.type == "TOOL_PROPS")
    with bpy.context.temp_override(window=win, area=a, region=r):
        for _ in range(40):
            bpy.ops.view2d.scroll_down()


if os.environ.get("MF"):
    STEPS += [export_dialog, lambda: None, lambda: shot("export_dialog", -1), scroll_options,
              lambda: shot("export_dialog_note", -1)]


def tick():
    if not STEPS:
        if not KEEP:
            bpy.ops.wm.quit_blender()
        return None
    try:
        STEPS.pop(0)()
    except Exception:
        import traceback
        traceback.print_exc()
        STEPS.clear()
    return 1.0


bpy.app.timers.register(tick, first_interval=2.0)
