# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Decal Press reel: the Blender side. Run through make.sh capture [segment ...].

Every frame is a screenshot of a live Blender session driving the real add-on: Place Decal
through simulated mouse events, Add Decal, Flatten Decals, a real 3MF export and import with
blender-3mf-io. Grayscale only. A pointer, file icon and captions are drawn later in edit.py
from overlay.json, written next to each segment's frames.
"""
import json
import math
import os
import random
import sys

import addon_utils
import bmesh
import bpy
import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "lib"))
import capture as C  # noqa: E402
from capture import Pose, frames, lerp, orbit, smooth, smoother  # noqa: E402

CACHE = os.path.join(ROOT, "cache", "reel")
OUT = os.path.join(CACHE, "frames")
STICKERS = os.path.join(ROOT, "stickers")
MODULE = "bl_ext.user_default.decal_press"
C.DRAWS = 8                     # EEVEE viewport samples settle over redraws
S = {}                          # state carried across segments
dp = None
REEL = None
H = 1080

GRAY = 0.95                     # Suzanne: a white part
BRACKET_GRAY = 0.55


# ------------------------------------------------------------------ overlay log

class Log:
    """Per captured frame: where the pointer is, a click ring, the 3MF file icon."""

    def __init__(self):
        self.rows = []
        self.cur = None          # [from, to, t]; from/to: ["ui", name] or [x, y] in image px
        self.click = 0
        self.icon = None

    def frame(self):
        self.rows.append({"cur": self.cur, "click": self.click, "icon": self.icon})
        self.click = max(0, self.click - 1)
        return None

    def save(self, name):
        if REEL is not None and REEL.capture:
            with open(os.path.join(OUT, name, "overlay.json"), "w") as f:
                json.dump(self.rows, f)


def img_px(win_xy):
    return [round(win_xy[0]), round(H - win_xy[1])]


def win_px(world):
    a, r = C.view3d()
    p = location_3d_to_region_2d(r, r.data, Vector(world))
    return (r.x + p.x, r.y + p.y)


def region_px(world):
    a, r = C.view3d()
    p = location_3d_to_region_2d(r, r.data, Vector(world))
    return p.x, p.y


def ev(kind, value, at=None, **mods):
    if at is not None:
        S["mouse"] = (int(at[0]), int(at[1]))
    x, y = S.get("mouse", (0, 0))
    C.win().event_simulate(kind, value, x=x, y=y, **mods)


def glide(log, to, n, start=None, sim=False, pose=None):
    """Move the pointer to `to` over n frames. sim: send MOUSEMOVE events along the way
    (to and start are then window pixels)."""
    frm = start
    frm_c = conv(start) if start is not None else (log.cur[1] if log.cur else conv(to))
    for k in range(n):
        t = smoother((k + 1) / n)
        if pose:
            pose(t)
        if sim:
            x = lerp(frm[0], to[0], t)
            y = lerp(frm[1], to[1], t)
            ev("MOUSEMOVE", "NOTHING", (x, y))
            yield 0.02
            log.cur = [img_px((x, y))] * 2 + [1.0]
        else:
            log.cur = [frm_c, conv(to), t]
        yield log.frame()


def conv(p):
    return list(p) if isinstance(p, (list, tuple)) and isinstance(p[0], str) else img_px(p)


def ui(name):
    return ["ui", name]


def point(log, to):
    log.cur = [conv(to), conv(to), 1.0]


def hold(log, n, pose=None):
    for k in range(n):
        if pose:
            pose((k + 1) / n)
        yield log.frame()


def click(log, n=6):
    log.click = n


def wait_shaders():
    for _ in range(300):
        if not bpy.app.is_job_running("SHADER_COMPILATION"):
            break
        yield 0.1
    yield 0.2


def new():
    return bpy.context.scene.decal_press_new


def ov3d():
    return C.override()


def newest(obj, before):
    return [i for i in dp.object_decals(obj) if i.name not in before][0]


def names(obj):
    return {i.name for i in dp.object_decals(obj)}


def typed(log, setter, words, per=4):
    """Type out each string in words (a list of successive field contents)."""
    for w in words:
        setter(w)
        yield 0.05
        yield from hold(log, per)


def load_image(name):
    path = os.path.join(STICKERS, name + ".png")
    img = bpy.data.images.load(path, check_existing=True)
    img.pack()
    return img


def lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(c):
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


# ------------------------------------------------------------------ scene

def material(name, gray, rough=0.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (gray, gray, gray, 1)
    b.inputs["Roughness"].default_value = rough
    m.diffuse_color = (gray, gray, gray, 1)
    return m


def link(name, me, mat=None):
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    if mat:
        me.materials.append(mat)
    return ob


def make_suzanne():
    bpy.ops.mesh.primitive_monkey_add(size=60, location=(0, 0, 0))
    ob = bpy.context.active_object
    ob.name = "Suzanne"
    mod = ob.modifiers.new("Subdivision", "SUBSURF")
    mod.levels = 2
    with C.override(active_object=ob, object=ob, selected_objects=[ob]):
        bpy.ops.object.modifier_apply(modifier=mod.name)
    ob.data.polygons.foreach_set("use_smooth", [True] * len(ob.data.polygons))
    ob.data.materials.append(material("Suzanne", GRAY, 0.45))
    ob.data.update()
    return ob


def bracket_mesh():
    """An L bracket: 70 mm wide, base 40 x 8, upright 45 tall; the front face of the upright
    is split at 18 mm so its lower part is one clean quad (the label face)."""
    prof = [(0, 0), (40, 0), (40, 8)]
    r = 5.0
    for k in range(7):  # inner fillet
        a = math.radians(270 - 90 * k / 6)
        prof.append((8 + r + r * math.cos(a), 8 + r + r * math.sin(a)))
    prof += [(8, 45), (0, 45), (0, 18)]
    bm = bmesh.new()
    left = [bm.verts.new((-35, y, z)) for y, z in prof]
    right = [bm.verts.new((35, y, z)) for y, z in prof]
    n = len(prof)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((left[i], left[j], right[j], right[i]))
    bm.faces.new(list(reversed(left)))
    bm.faces.new(right)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("bracket")
    bm.to_mesh(me)
    bm.free()
    ob = link("bracket-tmp", me)
    bev = ob.modifiers.new("Bevel", "BEVEL")
    bev.width, bev.segments, bev.limit_method = 1.2, 3, "ANGLE"
    cutters = []
    for loc, rot, rad in (((-20, 28, 4), (0, 0, 0), 4.5), ((20, 28, 4), (0, 0, 0), 4.5),
                          ((0, 4, 32), (math.pi / 2, 0, 0), 7.0)):
        cm = bpy.data.meshes.new("cut")
        b = bmesh.new()
        bmesh.ops.create_cone(b, cap_ends=True, segments=48, radius1=rad, radius2=rad, depth=30)
        b.to_mesh(cm)
        b.free()
        co = link("cut", cm)
        co.location, co.rotation_euler = loc, rot
        co.hide_render = True
        co.display_type = "WIRE"
        cutters.append(co)
        m = ob.modifiers.new("Hole", "BOOLEAN")
        m.operation, m.solver, m.object = "DIFFERENCE", "EXACT", co
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    final = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    final.name = "bracket"
    for o in [ob] + cutters:
        bpy.data.objects.remove(o)
    final.polygons.foreach_set("use_smooth", [True] * len(final.polygons))
    final.set_sharp_from_angle(angle=math.radians(35))
    # translate so the origin sits mid-part
    final.transform(Matrix.Translation((0, -20, -22)))
    final.uv_layers.new(name="UVMap")
    return final


def label_face(me):
    best, area = None, 0
    for p in me.polygons:
        if p.normal.y < -0.99 and p.center.z < -4 and p.area > area:
            best, area = p.index, p.area
    return best


_NOISE = np.random.default_rng(7).random(4096).astype(np.float32)
CAMO_TONES = (62, 104, 140, 178)
CAMO_STEPS = (0.43, 0.514, 0.603)  # noise levels between the tones (30/55/80 % at scale 1)


def vnoise(p):
    """Smooth 3D value noise in [0, 1] at points p (n, 3)."""
    i = np.floor(p).astype(np.int64)
    f = p - i
    f = f * f * (3 - 2 * f)
    out = 0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                h = ((i[:, 0] + dx) * 73856093 ^ (i[:, 1] + dy) * 19349663
                     ^ (i[:, 2] + dz) * 83492791) & 4095
                w = ((f[:, 0] if dx else 1 - f[:, 0]) * (f[:, 1] if dy else 1 - f[:, 1])
                     * (f[:, 2] if dz else 1 - f[:, 2]))
                out = out + _NOISE[h] * w
    return out


def bake_positions(ob, size=1024):
    """Each texel's point on ob (object space, mm) through its UV map, from a Cycles bake;
    (positions (n, 3), texel mask) so the camo can be recomputed in numpy on every frame."""
    sc = bpy.context.scene
    engine = sc.render.engine
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 1
    sc.cycles.device = "CPU"
    img = bpy.data.images.new("_positions", size, size, alpha=True, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    m = bpy.data.materials.new("positions-bake")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")  # mm -> 0..1 so nothing is clipped
    mp.inputs["Location"].default_value = (0.5, 0.5, 0.5)
    mp.inputs["Scale"].default_value = (1 / 200,) * 3
    em = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs[0])
    nt.nodes.active = tex
    old = list(ob.data.materials)
    ob.data.materials.clear()
    ob.data.materials.append(m)
    with C.override(active_object=ob, object=ob, selected_objects=[ob],
                    selected_editable_objects=[ob]):
        bpy.ops.object.bake(type="EMIT", margin=24, use_clear=True)
    ob.data.materials.clear()
    for mm in old:
        ob.data.materials.append(mm)
    bpy.data.materials.remove(m)
    sc.render.engine = engine
    px = np.empty(size * size * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    px = px.reshape(-1, 4)
    mask = px[:, :3].max(axis=1) > 1e-4
    return (px[mask, :3] - 0.5) * 200, mask


def camo_pixels(scale=1.0):
    """The four-tone camo as RGBA pixels for the camo image, Mapping-style scale (bigger:
    smaller blobs). Texels no face reads are a camo tone."""
    pos, mask = S["camo_pos"]
    p = pos.astype(np.float32) * (scale / 28.0)
    warp = np.stack([vnoise(p * 0.7 + o) for o in (11.3, 27.1, 41.7)], 1) - 0.5
    p = p + warp * 1.2
    v = vnoise(p) * 0.6 + vnoise(p * 2.1 + 5.0) * 0.3 + vnoise(p * 4.3 + 9.0) * 0.1
    tone = np.array(CAMO_TONES, dtype=np.float32) / 255  # stored sRGB values
    g = tone[np.searchsorted(np.array(CAMO_STEPS, dtype=np.float32), v)]
    out = np.ones((len(mask), 4), dtype=np.float32)
    out[:, :3] = tone[1]
    out[mask, :3] = g[:, None]
    return out.ravel()


def set_camo(scale):
    img = bpy.data.images["camo"]
    img.pixels.foreach_set(camo_pixels(scale))
    img.update()


def make_housing():
    bpy.ops.mesh.primitive_cube_add(size=1, location=(-400, 0, 0))
    ob = bpy.context.active_object
    ob.name = "housing"
    ob.scale = (90, 40, 60)
    with C.override(active_object=ob, object=ob, selected_objects=[ob]):
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bev = ob.modifiers.new("Bevel", "BEVEL")
    bev.width, bev.segments = 5, 4
    with C.override(active_object=ob, object=ob, selected_objects=[ob]):
        bpy.ops.object.modifier_apply(modifier=bev.name)
    me = ob.data
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.set_sharp_from_angle(angle=math.radians(35))
    # Any unwrap will do: the camo is 3D noise baked through it, so it runs on across the
    # box's edges with no seams.
    with C.override(active_object=ob, object=ob, selected_objects=[ob]):
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.01)
        bpy.ops.object.mode_set(mode="OBJECT")
    S["camo_pos"] = bake_positions(ob)
    camo = bpy.data.images.new("camo", 1024, 1024, alpha=False)
    camo.pixels.foreach_set(camo_pixels(1.0))
    camo.pack()
    m = bpy.data.materials.new("camo")
    m.use_nodes = True
    nt = m.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = camo
    tex.location = (-400, 300)
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = 0.6
    nt.links.new(tex.outputs["Color"], b.inputs["Base Color"])
    me.materials.clear()
    me.materials.append(m)
    return ob


def world_and_lights():
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE"
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.eevee.taa_samples = 8
    w = sc.world or bpy.data.worlds.new("World")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    lp = nt.nodes.new("ShaderNodeLightPath")
    seen = nt.nodes.new("ShaderNodeBackground")
    seen.inputs["Color"].default_value = (0.0509, 0.0509, 0.0509, 1)  # Blender's default world
    light = nt.nodes.new("ShaderNodeBackground")
    light.inputs["Color"].default_value = (0.36, 0.36, 0.36, 1)
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    nt.links.new(light.outputs[0], mix.inputs[1])
    nt.links.new(seen.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    for name, energy, rot in (("key", 1.7, (50, 0, -35)), ("rim", 0.7, (60, 0, 150))):
        ld = bpy.data.lights.new(name, "SUN")
        ld.energy = energy
        ld.angle = math.radians(8)
        ld.color = (1, 1, 1)
        lo = bpy.data.objects.new(name, ld)
        lo.rotation_euler = [math.radians(a) for a in rot]
        sc.collection.objects.link(lo)


def gray_theme():
    """Desaturate Blender's widget accents and icons: the reel is grayscale."""
    th = bpy.context.preferences.themes[0]
    uiw = th.user_interface
    uiw.icon_saturation = 0.0
    for pname in uiw.bl_rna.properties.keys():
        if not pname.startswith("wcol_"):
            continue
        w = getattr(uiw, pname)
        for cname in w.bl_rna.properties.keys():
            v = getattr(w, cname, None)
            if hasattr(v, "__len__") and len(v) in (3, 4) and cname not in ("rna_type",):
                try:
                    vals = list(v)
                    g = 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]
                    setattr(w, cname, [g, g, g] + vals[3:])
                except (TypeError, AttributeError):
                    pass


# ------------------------------------------------------------------ setup

def setup():
    addon_utils.enable(MODULE, default_set=True)
    global dp
    dp = sys.modules[MODULE]
    prefs = bpy.context.preferences.addons[MODULE].preferences
    prefs.panel_location = "SIDEBAR"
    gray_theme()
    C.single_viewport(ui_scale=1.2)
    return 0.5


def setup_scene():
    C.configure_viewport()
    # only the Decal tab in the sidebar: the active tab can't be set from Python
    for c in list(bpy.types.Panel.__subclasses__()):
        if (getattr(c, "bl_space_type", "") == "VIEW_3D" and getattr(c, "bl_region_type", "") == "UI"
                and getattr(c, "bl_category", "") != "Decal" and c.is_registered):
            try:
                bpy.utils.unregister_class(c)
            except RuntimeError:
                pass
    sp = C.space()
    sp.show_region_ui = True
    sp.show_region_toolbar = False
    sp.overlay.show_floor = False
    sp.overlay.show_axis_x = sp.overlay.show_axis_y = sp.overlay.show_axis_z = False
    sp.overlay.show_object_origins = False
    sp.overlay.show_text = False
    sp.overlay.show_stats = False
    sp.lens = 60
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    world_and_lights()
    S["suzanne"] = make_suzanne()
    me = bracket_mesh()
    S["bracket_template"] = me.copy()
    S["bracket_mat"] = material("bracket", BRACKET_GRAY, 0.55)
    br = link("bracket-01", me, S["bracket_mat"])
    br.location = (400, 0, 0)
    br.rotation_euler = (0, 0, 0)
    S["bracket"] = br
    S["label_face"] = label_face(me)
    S["housing"] = make_housing()
    for ob in bpy.data.objects:
        ob.select_set(False)
    bpy.context.view_layer.objects.active = S["suzanne"]
    S["suzanne"].select_set(True)
    sp.shading.type = "RENDERED"
    sp.overlay.show_edge_sharp = False
    sp.overlay.show_edge_seams = False
    sp.overlay.show_edge_crease = False
    sp.overlay.show_edge_bevel_weight = False
    S["bracket"].hide_set(True)
    S["housing"].hide_set(True)
    return 0.5


def decal_tab():
    """Open the sidebar's Decal tab in every 3D view."""
    for a in C.win().screen.areas:
        if a.type == "VIEW_3D":
            for r in a.regions:
                if r.type == "UI":
                    try:
                        r.active_panel_category = "Decal"
                    except TypeError as e:
                        C.log("tab:", e)


def setup_view():
    C.space().shading.type = "RENDERED"
    SUZ_A.apply()
    decal_tab()
    with ov3d():
        bpy.ops.ed.undo_push(message="setup")
    return 2.0


# ------------------------------------------------------------------ poses

SUZ_A = orbit((20, 0, 4), 185, 72, -14)
SUZ_B = orbit((18, 0, 6), 165, 70, -6)
BR_A = orbit((424, 0, 2), 215, 62, -42)
BR_ROW = orbit((680, 0, -6), 660, 62, -30)
BR_RT = orbit((436, 0, 2), 250, 62, -36)
HO_A = orbit((-372, 0, 4), 250, 80, -24)


def pose_between(a, b):
    return lambda t: a.lerp(b, smooth(t)).apply()


# ------------------------------------------------------------------ segments

def seg_label():
    log = Log()
    decal_tab()
    suz = S["suzanne"]
    nw = new()
    nw.kind, nw.text, nw.letter_height = "TEXT", "S", 5.0
    nw.text = "S"
    yield from wait_shaders()
    yield from hold(log, frames(1.2), pose_between(SUZ_A, SUZ_B))
    point(log, ui("new_text"))
    yield from glide(log, ui("new_text"), frames(0.6), start=(1500, 300))
    click(log)
    yield from typed(log, lambda w: setattr(nw, "text", w), ["S", "Su", "Suz", "Suza", "Suzan", "Suzane"], 5)
    yield from hold(log, frames(0.3))
    yield from glide(log, ui("place_btn"), frames(0.5))
    click(log)
    with ov3d():
        bpy.ops.decal_press.place("INVOKE_DEFAULT")
    yield 0.05
    yield from hold(log, frames(0.3))
    # forehead: a ray from the front
    dg = bpy.context.evaluated_depsgraph_get()
    d = Vector((0, math.cos(math.radians(22)), -math.sin(math.radians(22))))
    ok, fore, *_ = bpy.context.scene.ray_cast(dg, Vector((0, -12, 25)) - d * 300, d)
    S["fore"] = fore
    mid = win_px(fore + Vector((70, 0, 40)))      # off the part, so no preview yet
    yield from glide(log, mid, frames(0.6))
    yield from glide(log, win_px(fore), frames(1.0), start=mid, sim=True)
    yield from hold(log, frames(0.6))
    # click: placed with the footprint of the corrected text at a roomier size
    before = names(suz)
    nw.text, nw.letter_height = "Suzanne", 7.4
    ev("LEFTMOUSE", "PRESS", win_px(fore))
    ev("LEFTMOUSE", "RELEASE", win_px(fore))
    yield 0.1
    yield 0.1
    img = newest(suz, before)
    s = img.decal_press
    s.text = "Suzane"
    s.letter_height = 5.0
    nw.text, nw.letter_height = "Suzane", 5.0
    S["label"] = img
    click(log)
    yield from wait_shaders()
    yield from hold(log, frames(1.0))
    yield from glide(log, ui("decal_text"), frames(0.6))
    click(log)
    yield from hold(log, frames(0.3))
    yield from typed(log, lambda w: setattr(s, "text", w), ["Suzan"], 9)
    yield from typed(log, lambda w: setattr(s, "text", w), ["Suzann", "Suzanne"], 5)
    yield from hold(log, frames(0.8))
    # rotate: drag the Rotation field
    yield from glide(log, ui("rotation"), frames(0.6))
    click(log, 30)
    n = frames(1.2)
    for k in range(n):
        t = smooth((k + 1) / n)
        s.angle = math.radians(-9 * t)
        log.cur = [ui("rotation"), ui("rotation+"), -t]
        yield 0.02
        yield log.frame()
    log.click = 0
    yield from hold(log, frames(0.4))
    yield from glide(log, ui("letter_height"), frames(0.5))
    click(log, 30)
    n = frames(1.2)
    for k in range(n):
        t = smooth((k + 1) / n)
        s.letter_height = round(lerp(5.0, 6.4, t), 2)
        log.cur = [ui("letter_height"), ui("letter_height+"), t]
        yield 0.02
        yield log.frame()
    log.click = 0
    yield from hold(log, frames(1.0))
    S["label_center"] = suz.matrix_world @ Vector(s.place_center)
    log.save("a_label")


def seg_kiss():
    log = Log()
    decal_tab()
    suz = S["suzanne"]
    nw = new()
    S["kiss_img"] = load_image("kiss")
    point(log, ui("letter_height"))
    yield from glide(log, ui("kind_image"), frames(0.4))
    click(log)
    nw.kind = "IMAGE"
    yield from hold(log, frames(0.2))
    yield from glide(log, ui("image_field"), frames(0.35))
    click(log)
    nw.image = S["kiss_img"]
    yield from hold(log, frames(0.3))
    yield from glide(log, ui("place_btn_img"), frames(0.35))
    click(log)
    with ov3d():
        bpy.ops.decal_press.place("INVOKE_DEFAULT")
    yield 0.05
    dg = bpy.context.evaluated_depsgraph_get()
    d = Vector((0, math.cos(math.radians(20)), -math.sin(math.radians(20))))
    ok, cheek, *_ = bpy.context.scene.ray_cast(dg, Vector((0, -20, -15)) - d * 300, d)
    S["kiss_center"] = cheek
    mid = win_px(cheek + Vector((-60, 0, -40)))
    yield from glide(log, mid, frames(0.3))
    yield from glide(log, win_px(cheek), frames(0.5), start=mid, sim=True)
    ev("R", "PRESS")
    yield 0.05
    ev("R", "RELEASE")
    yield 0.05
    yield from hold(log, frames(0.25))
    before = names(suz)
    ev("LEFTMOUSE", "PRESS", win_px(cheek))
    ev("LEFTMOUSE", "RELEASE", win_px(cheek))
    yield 0.1
    yield 0.1
    click(log)
    # a little small, so the suitcase shot can make it bigger without leaving its box
    kiss_decal(suz, S["kiss_img"]).decal_press.scale = 0.8
    yield from wait_shaders()
    yield from hold(log, frames(1.2))
    log.save("b_kiss")


TEXTS = ["BON VOYAGE", "No. 42", "LOST & FOUND", "THIS WAY UP", "AIR MAIL"]
IMAGES = ["stamp_inspected", "travel_mountain", "barcode", "fragile", "badge_best", "shield_express",
          "tag_priority", "globe_tour", "stamp_passed", "this_side_up", "stamp_approved"]


def seg_suitcase():
    log = Log()
    suz = S["suzanne"]
    nw = new()
    for img in dp.object_decals(suz):
        img.decal_press.show_expanded = False
    rnd = random.Random(5)
    items = []
    imgs = [load_image(n) for n in IMAGES]
    seq = imgs * 3
    for k, im in enumerate(seq):
        items.append(("IMAGE", im))
        if k % 3 == 1:
            items.append(("TEXT", TEXTS[(k // 3) % len(TEXTS)]))
    start = Pose.current()
    turn = 360.0
    total = len(items) * 5 + frames(1.5)
    placed = []
    keep = [(S["label_center"], 22.0), (S["kiss_center"], 14.0)]

    def pose_at(f):
        t = f / total
        Pose(Vector((lerp(18, 8, smooth(min(1, t * 4))), 0, 4)), lerp(165, 185, smooth(t)),
             (84 - 12 * math.sin(math.pi * t), 0, -8 + turn * smoother(t))).apply()

    f = 0
    for kind, what in items:
        pose_at(f)
        yield 0.02
        a, r = C.view3d()
        rv = r.data
        sc = bpy.context.scene
        dg = bpy.context.evaluated_depsgraph_get()
        cx, cy = region_px(suz.matrix_world.translation)
        view_dir = (rv.view_rotation @ Vector((0, 0, -1))).normalized()
        right = (rv.view_rotation @ Vector((1, 0, 0))).normalized()
        size = rnd.uniform(16, 24) if kind == "IMAGE" else rnd.uniform(20, 27)
        aspect = what.size[0] / what.size[1] if kind == "IMAGE" else 3.2
        nw.kind = kind
        if kind == "IMAGE":
            nw.image = what
        else:
            nw.text = what
        best = None
        turn_r = math.radians(rnd.uniform(-28, 28))
        for _ in range(60):
            x, y = cx + rnd.uniform(-230, 230), cy + rnd.uniform(-190, 190)
            hit = dp.place.cast(sc, dg, r, rv, (x, y))
            if hit is None or hit.obj != suz or hit.normal.dot(-view_dir) < 0.6:
                continue
            if any((hit.location - c).length < d + size * 0.6 for c, d in keep):
                continue
            score = min([(hit.location - q).length for q in placed] or [99])
            if best is not None and score <= best[0]:
                continue
            loc = hit.location
            p0, p1 = region_px(loc), region_px(loc + right * size)
            ppm = (Vector(p1) - Vector(p0)).length / size
            w = size * ppm
            h = w / aspect
            rect = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
            with ov3d():
                p = dp.place.place(sc, dg, r, rv, rect, turn_r)
            if p is None or p.obj != suz or p.steep > 4 or p.missed > 3:
                continue
            best = (score, p, loc)
            if score > 20:
                break
        if best is not None:
            try:
                with ov3d():
                    img, _notes = dp.place_decal(bpy.context, best[1], nw)
                img.decal_press.show_expanded = False
                placed.append(best[2])
                # Faked for the film: flatten right away, so no stack of live layers is
                # ever shown (deep stacks drew wrongly, and Blender allows 8 UV maps).
                bpy.context.view_layer.objects.active = suz
                suz.select_set(True)
                flatten_keeping(suz, S["kiss_img"])
            except Exception as e:  # a sticker that doesn't fit is skipped
                C.log("sticker skipped:", e)
        yield from wait_shaders()
        for _ in range(5):
            pose_at(f)
            f += 1
            yield log.frame()
    while f < total:
        pose_at(f)
        f += 1
        yield log.frame()
    # Back at the front: the kiss is still a decal, so make it a little bigger.
    kiss = kiss_decal(suz, S["kiss_img"])
    point(log, (1500, 300))
    yield from glide(log, ui("kiss_row"), frames(0.6))
    click(log)
    kiss.decal_press.show_expanded = True
    yield 0.05
    yield from hold(log, frames(0.4))
    yield from glide(log, ui("kiss_scale"), frames(0.5))
    click(log, 30)
    n = frames(1.0)
    for k in range(n):
        t = smooth((k + 1) / n)
        kiss.decal_press.scale = round(lerp(0.8, 1.0, t), 2)
        log.cur = [ui("kiss_scale"), ui("kiss_scale+"), t]
        yield 0.02
        yield log.frame()
    log.click = 0
    yield from hold(log, frames(1.2))
    kiss.decal_press.show_expanded = False
    log.save("c_suitcase")


def kiss_decal(obj, source):
    return next(i for i in dp.object_decals(obj) if i.decal_press.source == source)


KEEP = ("placed", "place_center", "place_normal", "place_u", "place_size", "scale", "angle",
        "offset", "size_mode", "letter_height", "margin", "rotation", "fit", "use_key",
        "key_color", "key_tolerance", "key_softness")


def flatten_keeping(obj, source):
    """Faked for the film: Flatten everything but the kiss, which stays a live decal (so it
    can be edited at the end). Its layer is switched off for the flatten and added again
    with the same settings on the same faces."""
    old = kiss_decal(obj, source)
    settings = {k: (tuple(getattr(old.decal_press, k)) if hasattr(getattr(old.decal_press, k), "__len__")
                    and not isinstance(getattr(old.decal_press, k), str) else getattr(old.decal_press, k))
                for k in KEEP}
    me = obj.data
    slots = {i for i, sl in enumerate(obj.material_slots) if sl.material
             and any(n.type == "TEX_IMAGE" and n.image == old for n in sl.material.node_tree.nodes)}
    faces = [p.index for p in me.polygons if p.material_index in slots]
    for i in slots:
        nt = obj.material_slots[i].material.node_tree
        for n in nt.nodes:
            if n.type == "MIX" and n.inputs[7].is_linked and n.inputs[7].links[0].from_node.type == "TEX_IMAGE" \
                    and n.inputs[7].links[0].from_node.image == old:
                for l in list(n.inputs[0].links):
                    nt.links.remove(l)
                n.inputs[0].default_value = 0.0
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    with ov3d():
        bpy.ops.decal_press.flatten()
    if old.users == 0:
        bpy.data.images.remove(old)
    nw = new()
    kind, image = nw.kind, nw.image
    nw.kind, nw.image = "IMAGE", source
    dp._prepare_slots(obj)
    img = dp.new_decal(obj, nw, faces, **settings)
    img.decal_press.show_expanded = False
    nw.kind, nw.image = kind, image
    return img


def seg_hero():
    log = Log()
    sp = C.space()
    sp.show_region_ui = False
    sp.show_region_header = False
    yield 0.3
    Pose(Vector((0, 0, 2)), 205, (78, 0, -26)).apply()
    yield 0.3
    yield from hold(log, 2)
    sp.show_region_ui = True
    sp.show_region_header = True
    log.save("z_hero")


def seg_bracket():
    log = Log()
    decal_tab()
    br = S["bracket"]
    br.hide_set(False)
    S["suzanne"].hide_set(True)
    nw = new()
    nw.kind, nw.text = "TEXT", ""
    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = br
    br.select_set(True)
    BR_A.apply()
    yield from wait_shaders()
    yield from hold(log, frames(0.8))
    with C.override(active_object=br, object=br, selected_objects=[br]):
        bpy.ops.object.mode_set(mode="EDIT")
    bpy.context.tool_settings.mesh_select_mode = (False, False, True)
    bm = bmesh.from_edit_mesh(br.data)
    for f in bm.faces:
        f.select_set(False)
    bmesh.update_edit_mesh(br.data)
    yield 0.2
    yield from hold(log, frames(0.4))
    bm.faces.ensure_lookup_table()
    face = bm.faces[S["label_face"]]
    target = win_px(br.matrix_world @ face.calc_center_median())
    yield from glide(log, target, frames(0.7), start=(1500, 250))
    click(log)
    face.select_set(True)
    bm.select_history.add(face)
    bmesh.update_edit_mesh(br.data)
    yield 0.1
    yield from hold(log, frames(0.8))
    yield from glide(log, ui("edit_new_text"), frames(0.6))
    click(log)
    yield from typed(log, lambda w: setattr(nw, "text", w),
                     ["S", "SN", "SN-", "SN-0", "SN-00", "SN-000", "SN-0001"], 4)
    yield from hold(log, frames(0.3))
    yield from glide(log, ui("add_btn"), frames(0.5))
    click(log)
    with ov3d():
        bpy.ops.decal_press.add()
    yield from wait_shaders()
    yield from hold(log, frames(1.0))
    # A QR code above it: select the faces around the hole, pick the image, Add.
    bm = bmesh.from_edit_mesh(br.data)
    bm.faces.ensure_lookup_table()
    for f in bm.faces:
        f.select_set(False)
    bmesh.update_edit_mesh(br.data)
    spot = win_px(br.matrix_world @ Vector((-20, -20, 14)))
    yield from glide(log, spot, frames(0.7))
    click(log)
    for i in qr_faces(br.data):
        bm.faces[i].select_set(True)
    bmesh.update_edit_mesh(br.data)
    yield 0.1
    yield from hold(log, frames(0.6))
    yield from glide(log, ui("br_kind_image"), frames(0.6))
    click(log)
    nw.kind = "IMAGE"
    yield from hold(log, frames(0.3))
    yield from glide(log, ui("br_image_field"), frames(0.4))
    click(log)
    nw.image = load_image("qr_sn-0001")
    yield from hold(log, frames(0.4))
    yield from glide(log, ui("br_add_btn"), frames(0.5))
    click(log)
    C.log("QR added at frame", len(log.rows))
    with ov3d():
        bpy.ops.decal_press.add()
    yield from wait_shaders()
    yield from hold(log, frames(1.6))
    with ov3d():
        bpy.ops.object.mode_set(mode="OBJECT")
    nw.kind = "TEXT"
    yield 0.2
    yield from hold(log, frames(2.0))
    log.save("d_bracket")


def qr_faces(me):
    """The upright's front above the label face (around the hole)."""
    return [p.index for p in me.polygons if p.normal.y < -0.99 and p.center.z > -4]


def add_qr(ob, k):
    """Faked for the film (the real per-copy QR feature is still being designed): an image
    decal of a QR code for SN-000k above the label."""
    nw = new()
    kind = nw.kind
    nw.kind = "IMAGE"
    nw.image = load_image(f"qr_sn-{k:04d}")
    dp._prepare_slots(ob)
    img = dp.new_decal(ob, nw, qr_faces(ob.data))
    img.decal_press.show_expanded = False
    nw.kind = kind
    return img


def seg_serial():
    log = Log()
    br = S["bracket"]
    nw = new()
    nw.kind = "TEXT"
    log.cur = None
    copies = [br]
    pose = pose_between(BR_A, BR_ROW)
    n_total = frames(6.0)
    f = 0
    gap = 92.0
    for k in range(2, 7):
        me = S["bracket_template"].copy()
        ob = link(f"bracket-{k:02d}", me, None)
        ob.location = br.location
        ob.data.materials.clear()
        ob.data.materials.append(S["bracket_mat"])
        dest = br.location + Vector((gap * (k - 1), 0, 0))
        src = copies[-1].location.copy()
        for o in bpy.context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        ob.location = dest
        ob.scale = (0.01,) * 3
        yield from wait_shaders()
        m = 10
        for j in range(m):
            ob.scale = [max(0.01, smoother((j + 1) / m))] * 3
            pose(min(1.0, f / (n_total * 0.75)))
            f += 1
            yield log.frame()
        nw.text = f"SN-{k:04d}"
        dp._prepare_slots(ob)
        dp.new_decal(ob, nw, [S["label_face"]])
        add_qr(ob, k)
        yield from wait_shaders()
        for j in range(8):
            pose(min(1.0, f / (n_total * 0.75)))
            f += 1
            yield log.frame()
        copies.append(ob)
    S["copies"] = copies
    yield from hold(log, frames(2.6))
    log.save("e_serial")


def seg_roundtrip():
    log = Log()
    decal_tab()
    br = S["bracket"]
    for o in bpy.context.selected_objects:
        o.select_set(False)
    br.select_set(True)
    bpy.context.view_layer.objects.active = br
    yield from glide_pose(BR_ROW, BR_RT, frames(1.0), log)
    yield from hold(log, frames(0.4))
    center = br.matrix_world @ Vector((0, 0, 0))
    c_img = img_px(win_px(center))
    M = br.matrix_world.copy()
    n = frames(0.5)
    for k in range(n):
        t = smooth((k + 1) / n)
        br.scale = [1 - t] * 3
        log.icon = [c_img[0], c_img[1], t, t]
        yield 0.01
        yield log.frame()
    br.hide_set(True)
    n = frames(0.55)
    for k in range(n):
        t = smooth((k + 1) / n)
        log.icon = [lerp(c_img[0], 2100, t), c_img[1] - 90 * math.sin(math.pi * t), 1.0, 1.0]
        yield log.frame()
    log.icon = None
    yield from hold(log, frames(0.25))
    # the real round trip: export with layers kept, remove the part, import it again
    sys.path.insert(0, os.path.join(CACHE, "mf"))
    import io_mesh_3mf
    try:
        io_mesh_3mf.register()
    except Exception:
        pass
    from io_mesh_3mf import api
    import inspect
    keep = ({"layered_textures": "KEEP"}
            if "layered_textures" in inspect.signature(api.export_3mf).parameters else {})
    path = os.path.join(CACHE, "bracket-01.3mf")
    br.hide_set(False)
    br.scale = (1, 1, 1)
    api.export_3mf(path, objects=[br], **keep)
    # The import is real, but an edit to the imported decal doesn't redraw yet (#22), so the
    # film carries on with the original part, which looks the same (faked at the owner's OK).
    br.hide_set(True)
    before = set(bpy.data.objects)
    api.import_3mf(path)
    dp.adopt_imported()
    for o in [o for o in bpy.data.objects if o not in before]:
        bpy.data.objects.remove(o)
    bpy.data.orphans_purge(do_recursive=True)
    ob = br
    ob.hide_set(False)
    ob.matrix_world = M
    S["bracket"] = ob
    for o in bpy.context.selected_objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    decals = dp.object_decals(ob)
    C.log("round trip:", ob.name, [i.name for i in decals])
    ob.scale = (0.001,) * 3
    yield from wait_shaders()
    n = frames(0.55)
    for k in range(n):
        t = smooth((k + 1) / n)
        log.icon = [lerp(-180, c_img[0], t), c_img[1] - 90 * math.sin(math.pi * t), 1.0, 1.0]
        yield log.frame()
    n = frames(0.5)
    for k in range(n):
        t = smooth((k + 1) / n)
        ob.scale = [max(0.001, t)] * 3
        log.icon = [c_img[0], c_img[1], 1 - t, 1 - t]
        yield 0.01
        yield log.frame()
    log.icon = None
    yield from hold(log, frames(0.6))
    decals = dp.object_decals(ob)
    used = [n.image.name for sl in ob.material_slots if sl.material
            for n in sl.material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image]
    C.log("round trip edit:", [i.name for i in decals], "materials use", used,
          [(i.name, i.source, bool(i.packed_file)) for i in bpy.data.images])
    s = decals[0].decal_press
    s.show_expanded = True
    point(log, (1500, 300))
    yield from glide(log, ui("rt_scale"), frames(0.6))
    click(log, 30)
    n = frames(1.0)
    for k in range(n):
        t = smooth((k + 1) / n)
        s.scale = lerp(1.0, 0.62, t)
        log.cur = [ui("rt_scale"), ui("rt_scale+"), -t]
        yield 0.02
        yield log.frame()
    log.click = 0
    yield from glide(log, ui("rt_offset"), frames(0.5))
    click(log, 30)
    n = frames(1.0)
    for k in range(n):
        t = smooth((k + 1) / n)
        s.offset = (lerp(0, -15, t), 0)
        log.cur = [ui("rt_offset"), ui("rt_offset+"), -t]
        yield 0.02
        yield log.frame()
    log.click = 0
    yield from hold(log, frames(1.4))
    log.save("f_roundtrip")


def refresh(img):
    """Show an edited decal image that came in packed from the 3MF (#22): the viewport
    keeps drawing the old pixels, so the material shows a fresh copy each frame."""
    img.update()
    show = bpy.data.images.new("_shown", *img.size, alpha=True)
    show.colorspace_settings.name = img.colorspace_settings.name
    show.alpha_mode = img.alpha_mode
    px = np.empty(len(img.pixels), dtype=np.float32)
    img.pixels.foreach_get(px)
    show.pixels.foreach_set(px)
    for sl in S["bracket"].material_slots:
        if not sl.material:
            continue
        for n in sl.material.node_tree.nodes:
            if n.type == "TEX_IMAGE" and n.image and (n.image == img or n.image.name.startswith("_shown")):
                old = n.image
                n.image = show
                if old != img and old.users == 0:
                    bpy.data.images.remove(old)


def glide_pose(a, b, n, log):
    for k in range(n):
        a.lerp(b, smoother((k + 1) / n)).apply()
        yield log.frame()


def seg_camo():
    log = Log()
    decal_tab()
    ho = S["housing"]
    ho.hide_set(False)
    for o in bpy.data.objects:
        if o.name.startswith("bracket"):
            o.hide_set(True)
    nw = new()
    nw.kind, nw.text = "TEXT", "FIELD KIT 07"
    for o in bpy.context.selected_objects:
        o.select_set(False)
    ho.select_set(True)
    bpy.context.view_layer.objects.active = ho
    HO_A.apply()
    yield from wait_shaders()
    yield from hold(log, frames(1.0))
    point(log, (1500, 250))
    yield from glide(log, ui("ho_place_btn"), frames(0.6))
    click(log)
    with ov3d():
        bpy.ops.decal_press.place("INVOKE_DEFAULT")
    yield 0.05
    A = ho.matrix_world @ Vector((-34, -20, -4))
    B = ho.matrix_world @ Vector((34, -20, -22))
    mid = win_px(A + Vector((-40, 0, 30)))
    yield from glide(log, mid, frames(0.5))
    yield from glide(log, win_px(A), frames(0.4), start=mid, sim=True)
    ev("LEFTMOUSE", "PRESS", win_px(A))
    log.click = 99
    yield 0.05
    yield from glide(log, win_px(B), frames(1.0), start=win_px(A), sim=True)
    yield from hold(log, frames(0.3))
    before = names(ho)
    ev("LEFTMOUSE", "RELEASE", win_px(B))
    log.click = 0
    yield 0.1
    yield 0.1
    img = newest(ho, before)
    S["camo_text"] = img
    yield from wait_shaders()
    yield from hold(log, frames(0.8))
    yield from glide(log, ui("ho_color"), frames(0.6))
    click(log)
    yield from hold(log, frames(0.3))
    img.decal_press.text_color = (1, 1, 1)
    yield 0.05
    yield from hold(log, frames(1.0))
    # a badge above it
    img.decal_press.show_expanded = False
    badge = load_image("badge_star")
    yield from glide(log, ui("ho_kind_image"), frames(0.5))
    click(log)
    nw.kind = "IMAGE"
    nw.image = badge
    yield from hold(log, frames(0.3))
    yield from glide(log, ui("ho_place_btn2"), frames(0.4))
    click(log)
    with ov3d():
        bpy.ops.decal_press.place("INVOKE_DEFAULT")
    yield 0.05
    P = ho.matrix_world @ Vector((0, -20, 16))
    mid = win_px(P + Vector((50, 0, 40)))
    yield from glide(log, mid, frames(0.3))
    yield from glide(log, win_px(P), frames(0.5), start=mid, sim=True)
    before = names(ho)
    ev("LEFTMOUSE", "PRESS", win_px(P))
    ev("LEFTMOUSE", "RELEASE", win_px(P))
    yield 0.1
    yield 0.1
    click(log)
    S["camo_badge"] = newest(ho, before)
    S["camo_badge"].decal_press.show_expanded = False
    yield from wait_shaders()
    yield from hold(log, frames(1.4))
    log.save("g_camo")


class REEL_PT_mapping(bpy.types.Panel):
    """Faked for the film: a Mapping Scale for the part's texture, in a Texture tab."""
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Texture"
    bl_label = "Mapping"

    def draw(self, context):
        col = self.layout.column()
        col.label(text="camo", icon="TEXTURE")
        col.prop(context.scene, "reel_tex_scale", text="Scale")


def side_tab(name):
    for a in C.win().screen.areas:
        if a.type == "VIEW_3D":
            for r in a.regions:
                if r.type == "UI":
                    try:
                        r.active_panel_category = name
                    except TypeError as e:
                        C.log("tab:", e)


def seg_retexture():
    """Drag the part texture's Mapping Scale: the camo changes live under the decals."""
    log = Log()
    bpy.types.Scene.reel_tex_scale = bpy.props.FloatProperty(default=1.0, min=0.1, max=10.0)
    bpy.utils.register_class(REEL_PT_mapping)
    sc = bpy.context.scene
    sc.reel_tex_scale = 1.0
    yield 0.2
    side_tab("Texture")
    yield 0.3
    start = Pose.current()
    end = orbit((-372, 0, 4), 240, 78, -14)
    n_total = frames(6.0)
    f = 0

    def pose():
        start.lerp(end, smooth(min(1.0, f / n_total))).apply()

    point(log, (1500, 300))
    for _ in range(frames(0.4)):
        pose()
        f += 1
        yield log.frame()
    for k in range(frames(0.6)):
        t = smoother((k + 1) / frames(0.6))
        log.cur = [img_px((1500, 300)), ui("tex_scale"), t]
        pose()
        f += 1
        yield log.frame()
    click(log, 99)
    # (pointer offset, scale): drag right to 1.8, left to 0.7, settle at 1.25
    keys = [(0.0, 1.0), (1.0, 1.8), (-1.2, 0.7), (0.5, 1.25)]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        n = frames(1.1)
        for k in range(n):
            u = smooth((k + 1) / n)
            sc.reel_tex_scale = round(lerp(v0, v1, u), 2)
            set_camo(sc.reel_tex_scale)
            log.cur = [ui("tex_scale"), ui("tex_scale+"), lerp(t0, t1, u)]
            pose()
            f += 1
            yield 0.02
            yield log.frame()
    log.click = 0
    while f < n_total:
        pose()
        f += 1
        yield log.frame()
    bpy.utils.unregister_class(REEL_PT_mapping)
    side_tab("Decal")
    log.save("g2_retexture")


def image_areas():
    return sorted([a for a in C.win().screen.areas if a.type == "IMAGE_EDITOR"], key=lambda a: -a.y)


def fit_image(area, img):
    area.spaces.active.image = img
    r = next(r for r in area.regions if r.type == "WINDOW")
    with bpy.context.temp_override(window=C.win(), screen=C.win().screen, area=area, region=r):
        bpy.ops.image.view_all(fit_view=True)


def seg_flatten():
    log = Log()
    ho = S["housing"]
    a, r = C.view3d()
    with bpy.context.temp_override(window=C.win(), screen=C.win().screen, area=a, region=r):
        bpy.ops.screen.area_split(direction="VERTICAL", factor=0.5)
    yield 0.4
    views = sorted([x for x in C.win().screen.areas if x.type == "VIEW_3D"], key=lambda x: x.x)
    views[1].ui_type = "IMAGE_EDITOR"
    sp0 = views[0].spaces.active
    sp0.shading.type = "RENDERED"
    yield 0.4
    decal_tab()
    for fac in (0.333, 0.5):
        big = max(image_areas(), key=lambda x: x.height)
        with bpy.context.temp_override(window=C.win(), screen=C.win().screen, area=big):
            bpy.ops.screen.area_split(direction="HORIZONTAL", factor=fac)
        yield 0.4
    areas = image_areas()
    for ar in areas:
        sp = ar.spaces.active
        sp.show_region_toolbar = False
        sp.show_region_ui = False
        sp.show_region_tool_header = False
    yield 0.3
    for ar, img in zip(areas, [bpy.data.images["camo"], S["camo_text"], S["camo_badge"]]):
        fit_image(ar, img)
    yield 0.3
    Pose(Vector((-378, 0, 2)), 235, (78, 0, -24)).apply()
    yield 0.5
    yield from hold(log, frames(2.2))
    point(log, (700, 250))
    yield from glide(log, ui("flatten_btn"), frames(0.7))
    click(log)
    yield from hold(log, frames(0.2))
    with ov3d():
        bpy.ops.decal_press.flatten()
    yield from wait_shaders()
    flat = [m for m in bpy.data.images if m.name.endswith("Flattened")][0]
    yield from hold(log, frames(0.4))
    for ar in image_areas()[1:]:
        with bpy.context.temp_override(window=C.win(), screen=C.win().screen, area=ar):
            bpy.ops.screen.area_close()
        yield 0.4
    ar = image_areas()[0]
    fit_image(ar, flat)
    yield 0.4
    log.cur = None
    yield from hold(log, frames(4.0))
    log.save("h_flatten")


def logged(name, fn):
    def run():
        yield from fn()
    return (name, run)


SEGMENTS = [
    ("a_label", seg_label),
    ("b_kiss", seg_kiss),
    ("c_suitcase", seg_suitcase),
    ("z_hero", seg_hero),
    ("d_bracket", seg_bracket),
    ("e_serial", seg_serial),
    ("f_roundtrip", seg_roundtrip),
    ("g_camo", seg_camo),
    ("g2_retexture", seg_retexture),
    ("h_flatten", seg_flatten),
]

if __name__ == "__main__":
    only = set(C.args()) or None
    REEL = C.Reel(OUT, SEGMENTS, setup=[setup, setup_scene, setup_view])
    REEL.start(only)
