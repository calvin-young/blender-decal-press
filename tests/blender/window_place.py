# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Place Decal driven with simulated mouse and keys in a real window, with screenshots.

WINDOW_ARGS=--enable-event-simulate tests/blender/window.sh window_place.py [--out DIR] [--keep]

The panel button (hover, drag a box, release), undo and redo, Esc, and the toolbar tool on a
cylinder. Saves screenshots of the panel, the hover and drag previews and the results.
Exits with status 1 on any failure.
"""
import os
import sys

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import decal_press as dp  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[argv.index("--out") + 1] if "--out" in argv else os.path.expanduser(
    "~/decal_press_tests/place")
KEEP = "--keep" in argv
os.makedirs(OUT, exist_ok=True)
dp.register()
state = {"failures": []}


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        state["failures"].append(what)


def view3d():
    win = bpy.context.window_manager.windows[0]
    a = next(a for a in win.screen.areas if a.type == "VIEW_3D")
    return win, a, next(r for r in a.regions if r.type == "WINDOW")


def px(world):
    """Window pixel of a world point in the 3D view."""
    win, a, r = view3d()
    x, y = location_3d_to_region_2d(r, r.data, Vector(world))
    return int(r.x + x), int(r.y + y)


def ev(kind, value, at=None, **mods):
    win = bpy.context.window_manager.windows[0]
    if at is not None:
        state["mouse"] = at
    x, y = state.get("mouse", (0, 0))
    win.event_simulate(kind, value, x=x, y=y, **mods)


def move(at):
    ev("MOUSEMOVE", "NOTHING", at)


def shot(name):
    path = os.path.join(OUT, name + ".png")
    win = bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(window=win):
        bpy.ops.screen.screenshot(filepath=path)
    print("shot", path)


def decals(name):
    return dp.object_decals(bpy.data.objects[name])


def drawn(img):
    """The decal shows text on a transparent background, not a blank opaque image."""
    import numpy as np
    px = np.empty(len(img.pixels), np.float32)
    img.pixels.foreach_get(px)
    alpha = px[3::4]
    return alpha.min() < 0.1 and alpha.max() > 0.9


def setup():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    bpy.ops.mesh.primitive_cube_add(size=20, location=(-25, 0, 0))
    bpy.context.object.name = "Block"
    bpy.ops.mesh.primitive_cylinder_add(radius=12, depth=30, location=(25, 0, 0), vertices=64)
    bpy.context.object.name = "Cylinder"
    bpy.context.view_layer.objects.active = bpy.data.objects["Block"]
    win, a, r = view3d()
    space = a.spaces[0]
    space.shading.type = "SOLID"
    space.overlay.show_floor = False
    space.overlay.show_axis_x = space.overlay.show_axis_y = False
    space.clip_end = 10000
    with bpy.context.temp_override(window=win, area=a, region=r):
        bpy.ops.view3d.view_axis(type="FRONT")
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.view3d.view_selected()
        bpy.ops.object.select_all(action="DESELECT")
    bpy.data.objects["Block"].select_set(True)
    props = next(a for a in win.screen.areas if a.type == "PROPERTIES")
    props.spaces[0].context = "MATERIAL"
    bpy.context.scene.decal_press_new.text = "BATCH 07"
    with bpy.context.temp_override(window=win, area=a, region=r):
        bpy.ops.ed.undo_push(message="setup")  # timers push no undo steps of their own


def start_button():
    """Place Decal as the panel button starts it: waiting for the mouse in a 3D view."""
    win, a, r = view3d()
    with bpy.context.temp_override(window=win, area=a, region=r):
        print("place", bpy.ops.decal_press.place("INVOKE_DEFAULT"))


def undo(kind):
    win, a, r = view3d()
    with bpy.context.temp_override(window=win, area=a, region=r):
        getattr(bpy.ops.ed, kind)()


def use_tool():
    win, a, r = view3d()
    with bpy.context.temp_override(window=win, area=a, region=r):
        print("tool", bpy.ops.wm.tool_set_by_id(name="decal_press.place_tool"))


A, B = (-33, -10, 4), (-17, -10, -3)  # a box on the block's front face
C, D = (17, -12, 6), (33, -12, -2)  # a box over the cylinder's front
STEPS = [
    setup,
    lambda: shot("panel_object_mode"),
    start_button,
    lambda: move(px((-25, -10, 0))),
    lambda: move(px((-24, -10, 0))),
    lambda: shot("hover_preview"),
    lambda: ev("LEFTMOUSE", "PRESS", px(A)),
    lambda: move(px(((A[0] + B[0]) / 2, -10, 0))),
    lambda: move(px(B)),
    lambda: shot("drag_preview"),
    lambda: ev("LEFTMOUSE", "RELEASE", px(B)),
    lambda: check(len(decals("Block")) == 1 and decals("Block")[0].decal_press.placed
                  and drawn(decals("Block")[0]),
                  "button: drag and release places one decal on the block"),
    lambda: shot("result_flat"),
    lambda: undo("undo"),
    lambda: check(not decals("Block") and len(bpy.data.objects["Block"].material_slots) <= 1,
                  "undo removes the placement in one step"),
    lambda: undo("redo"),
    lambda: check(len(decals("Block")) == 1 and drawn(decals("Block")[0]),
                  "redo brings it back, with its pixels"),
    start_button,
    lambda: move(px((-25, -10, -5))),
    lambda: ev("LEFTMOUSE", "PRESS", px((-30, -10, -5))),
    lambda: move(px((-20, -10, -8))),
    lambda: ev("R", "PRESS"),
    lambda: ev("WHEELUPMOUSE", "PRESS"),
    lambda: ev("ESC", "PRESS"),
    lambda: ev("LEFTMOUSE", "RELEASE"),
    lambda: check(len(decals("Block")) == 1, "Esc cancels: no second decal"),
    start_button,
    lambda: move(px((-25, -10, -6))),
    lambda: ev("WHEELUPMOUSE", "PRESS", ctrl=True),
    lambda: check(abs(bpy.context.scene.decal_press_new.letter_height - 5.5) < 1e-6,
                  "Ctrl+Wheel while hovering sets the letter height"),
    lambda: setattr(bpy.context.scene.decal_press_new, "text", "B7"),
    lambda: ev("RET", "PRESS"),
    lambda: check(len(decals("Block")) == 2
                  and abs(decals("Block")[-1].decal_press.letter_mm - 5.5) < 0.05,
                  "Enter places at the cursor, at the letter height"),
    lambda: setattr(bpy.context.scene.decal_press_new, "text", "BATCH 07"),
    use_tool,
    lambda: move(px(C)),
    lambda: ev("LEFTMOUSE", "PRESS", px(C)),
    lambda: move(px((25, -12, 2))),
    lambda: move(px(D)),
    lambda: shot("tool_drag_cylinder"),
    lambda: ev("LEFTMOUSE", "RELEASE", px(D)),
    lambda: check(len(decals("Cylinder")) == 1 and bpy.context.active_object.name == "Cylinder",
                  "tool: a box on the unselected cylinder places a decal and makes it active"),
    lambda: shot("result_cylinder"),
    lambda: setattr(bpy.context.scene.decal_press_new, "text", "07"),
    lambda: ev("LEFTMOUSE", "PRESS", px((25, -12, -10))),
    lambda: ev("LEFTMOUSE", "RELEASE", px((25, -12, -10))),
    lambda: check(len(decals("Cylinder")) == 2
                  and decals("Cylinder")[-1].decal_press.size_mode == "HEIGHT",
                  "tool: a click places a second decal at the letter height"),
    lambda: shot("result_click"),
]


def tick():
    if not STEPS:
        state["status"] = 1 if state["failures"] else 0
        print(f"{len(state['failures'])} failure(s)")
        if not KEEP:
            bpy.ops.wm.quit_blender()
        return None
    try:
        STEPS.pop(0)()
    except Exception:
        import traceback
        traceback.print_exc()
        state["failures"].append("exception")
        STEPS.clear()
    return 0.6


bpy.app.timers.register(tick, first_interval=2.0)


def _exit_status():
    sys.stdout.flush()
    os._exit(state.get("status", 1))


import atexit  # noqa: E402

atexit.register(_exit_status)
