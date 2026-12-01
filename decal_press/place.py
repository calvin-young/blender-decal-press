# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young

"""Where a decal goes when it's placed in Object Mode (Place Decal).

The user clicks on a part, or drags a rectangle over it. Rays through the
rectangle find the surface; the decal's frame is the average normal of the
surface under it, turned to read upright in the view; the faces it goes on are
the ones under the decal's footprint that face about the same way and connect
to the face under the cursor.

Only bpy, mathutils and numpy: no Decal Press imports, so tests can call it.
"""

import math

import numpy as np
from bpy_extras import view3d_utils
from mathutils import Matrix, Vector

FACE_ANGLE = math.radians(45.0)  # faces turned further from the decal's normal are left out
GROUP_ANGLE = math.radians(60.0)  # hits averaged into the decal's normal (wider, so it's stable)
SNAP_ANGLE = math.radians(10.0)  # a view-aligned frame within this of a straight axis snaps to it
GRID = 7  # rays per side of a dragged rectangle


class Hit:
    __slots__ = ("obj", "location", "normal", "face", "screen", "ray")

    def __init__(self, obj, location, normal, face, screen, ray):
        self.obj, self.location, self.normal = obj, location, normal
        self.face, self.screen, self.ray = face, screen, ray


class Placement:
    """A decal's place: object, frame (world), box size in mm, seed face."""
    __slots__ = ("obj", "center", "normal", "u", "v", "width", "height", "seed",
                 "hits", "missed", "steep", "clicked")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))

    def corners(self, width=None, height=None):
        w = (self.width if width is None else width) / 2
        h = (self.height if height is None else height) / 2
        c, u, v = self.center, self.u, self.v
        return [c - u * w - v * h, c + u * w - v * h, c + u * w + v * h, c - u * w + v * h]


def ray(region, rv3d, xy):
    """World (origin, direction) of the view ray through region pixel xy."""
    xy = Vector(xy)
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, xy)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, xy).normalized()
    return origin, direction


def cast(scene, depsgraph, region, rv3d, xy):
    """The first object surface under region pixel xy, as a Hit, or None."""
    origin, direction = ray(region, rv3d, xy)
    ok, loc, normal, face, obj, _ = scene.ray_cast(depsgraph, origin, direction)
    if not ok or obj is None:
        return None
    normal = Vector(normal).normalized()
    if normal.dot(direction) > 0:  # mirrored objects or back faces: face the viewer
        normal = -normal
    return Hit(obj.original, Vector(loc), normal, face, Vector(xy), (origin, direction))


def grid(rect, n=GRID):
    """n x n pixel positions spread over rect (x0, y0, x1, y1), the centre first."""
    x0, y0, x1, y1 = rect
    pts = [((x0 + x1) / 2, (y0 + y1) / 2)]
    for j in range(n):
        for i in range(n):
            pts.append((x0 + (x1 - x0) * (i + 0.5) / n, y0 + (y1 - y0) * (j + 0.5) / n))
    return pts


def dominant(hits, center):
    """(object, hits on it facing about the same way, mean normal, seed hit) or None.

    The object is the one under the hit nearest the centre. Among its hits, the
    normal shared by most of them wins, so a box over an edge takes the side it
    covers most; the seed is the hit of that group nearest the centre.
    """
    if not hits:
        return None
    center = Vector(center)
    first = min(hits, key=lambda h: (h.screen - center).length)
    mine = [h for h in hits if h.obj == first.obj]
    cos = math.cos(GROUP_ANGLE)
    counts = [sum(1 for o in mine if o.normal.dot(h.normal) >= cos) for h in mine]
    # Of the normals most hits share (within 20% of the most), the one nearest the centre.
    top = max(counts)
    best = min((i for i in range(len(mine)) if counts[i] >= 0.8 * top),
               key=lambda i: (mine[i].screen - center).length)
    group = [h for h in mine if h.normal.dot(mine[best].normal) >= cos]
    normal = sum((h.normal for h in group), Vector()).normalized()
    seed = min(group, key=lambda h: (h.screen - center).length)
    return first.obj, group, normal, seed


def straight_axes(obj, normal):
    """Directions on the plane of normal a decal snaps to: world and object axes."""
    if abs(normal.z) < 0.9:
        world = Vector((0, 0, 1)).cross(normal)
    else:
        world = Vector((1, 0, 0)) - normal * normal.x
    out = []
    axes = [world] + [obj.matrix_world.col[i].xyz for i in range(3)] if obj else [world]
    for a in axes:
        a = a - normal * a.dot(normal)
        if a.length > 1e-6:
            a.normalize()
            out += [a, normal.cross(a)]
    return out


def view_frame(rv3d, normal, obj=None, turn=0.0):
    """(u, v): u along the view's right on the plane of normal, v = normal x u.

    The decal reads left to right and upright as seen. It snaps to a world or
    object axis within SNAP_ANGLE, then turns by turn radians.
    """
    right = rv3d.view_rotation @ Vector((1, 0, 0))
    u = right - normal * right.dot(normal)
    axes = straight_axes(obj, normal)
    if u.length < 0.2:  # looking along the surface: no meaningful "right"
        u = axes[0].copy()
    u.normalize()
    best = None
    for a in axes:
        for s in (a, -a):
            ang = u.angle(s, math.pi)
            if ang < SNAP_ANGLE and (best is None or ang < best[0]):
                best = (ang, s)
    if best:
        u = best[1].copy()
    if turn:
        u = Matrix.Rotation(turn, 3, normal) @ u
    return u, normal.cross(u)


def _on_plane(origin, direction, point, normal):
    d = direction.dot(normal)
    if abs(d) < 1e-6:
        return None
    t = (point - origin).dot(normal) / d
    return origin + direction * t if t > 0 else None


def box_on_plane(region, rv3d, rect, point, normal, u, v):
    """(centre, width, height) of screen rectangle rect on the plane, along u and v.

    Measured between the midpoints of opposite edges, so a slanted view gives
    the size the user sees in the middle of the box.
    """
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    pts = {}
    for key, xy in (("c", (cx, cy)), ("l", (x0, cy)), ("r", (x1, cy)),
                    ("b", (cx, y0)), ("t", (cx, y1))):
        pts[key] = _on_plane(*ray(region, rv3d, xy), point, normal)
    center = pts["c"] or point
    span = [pts[b] - pts[a] if pts[a] is not None and pts[b] is not None else None
            for a, b in (("l", "r"), ("b", "t"))]
    # u may be snapped a little off the screen axes: take the extents along u and v.
    width = max((abs(d.dot(u)) for d in span if d), default=0.0)
    height = max((abs(d.dot(v)) for d in span if d), default=0.0)
    return center, width, height


def place(scene, depsgraph, region, rv3d, rect, turn=0.0, size=None):
    """A Placement for screen rectangle rect, or for a click when size is (w, h) in mm.

    For a click rect is (x, y, x, y). Returns None when nothing is under it.
    """
    clicked = size is not None
    pts = [rect[:2]] if clicked else grid(rect)
    hits = [h for h in (cast(scene, depsgraph, region, rv3d, p) for p in pts) if h]
    found = dominant(hits, ((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2))
    if found is None:
        return None
    obj, group, normal, seed = found
    u, v = view_frame(rv3d, normal, obj)
    if clicked:
        center, width, height = seed.location, size[0], size[1]
    else:
        # Sized as drawn on screen, then turned about its centre.
        center, width, height = box_on_plane(region, rv3d, rect, seed.location, normal, u, v)
        diag = max(obj.dimensions.length, 1e-3) * 4
        width, height = min(max(width, 0.05), diag), min(max(height, 0.05), diag)
    if turn:
        u = Matrix.Rotation(turn, 3, normal) @ u
        v = normal.cross(u)
    return Placement(obj=obj, center=center, normal=normal, u=u, v=v, width=width,
                     height=height, seed=seed, hits=len(hits), missed=len(pts) - len(hits),
                     steep=sum(1 for h in hits if h.obj == obj
                               and h.normal.dot(normal) < math.cos(FACE_ANGLE)), clicked=clicked)


# ---------------------------------------------------------------------------
# Faces under the decal

def _mesh_arrays(me):
    """(positions N x 3, loop_start, loop_total, corner_vert, corner_edge) of an Object Mode mesh."""
    nv, nf, nl = len(me.vertices), len(me.polygons), len(me.loops)
    co = np.empty(nv * 3, dtype=np.float32)
    me.attributes["position"].data.foreach_get("vector", co)
    start = np.empty(nf, dtype=np.int32)
    me.polygons.foreach_get("loop_start", start)
    total = np.diff(np.append(start, nl)).astype(np.int32)
    cv = np.empty(nl, dtype=np.int32)
    me.attributes[".corner_vert"].data.foreach_get("value", cv)
    ce = np.empty(nl, dtype=np.int32)
    me.attributes[".corner_edge"].data.foreach_get("value", ce)
    return co.reshape(-1, 3).astype(np.float64), start, total, cv, ce


def _components(n, a, b, seed):
    """Mask of the nodes connected to seed through the edges (a[i], b[i]) among n nodes."""
    lab = np.arange(n)
    if len(a):
        while True:
            old = lab
            m = np.minimum(lab[a], lab[b])
            lab = lab.copy()
            np.minimum.at(lab, a, m)
            np.minimum.at(lab, b, m)
            np.minimum.at(lab, old[a], m)  # hook the roots too, so it converges fast
            np.minimum.at(lab, old[b], m)
            while True:  # pointer jumping
                nxt = lab[lab]
                if np.array_equal(nxt, lab):
                    break
                lab = nxt
            if np.array_equal(lab, old):
                break
    return lab == lab[seed]


def seed_face(obj, depsgraph, hit):
    """Index of the face of obj's own mesh under hit (its evaluated face index maps through
    when modifiers keep the face count; otherwise the nearest face facing the same way)."""
    me = obj.data
    ev = obj.evaluated_get(depsgraph)
    if ev.data is not None and len(ev.data.polygons) == len(me.polygons) \
            and 0 <= hit.face < len(me.polygons):
        return hit.face
    local = obj.matrix_world.inverted_safe() @ hit.location
    nf = len(me.polygons)
    cen = np.empty(nf * 3, dtype=np.float32)
    me.polygons.foreach_get("center", cen)
    d = np.linalg.norm(cen.reshape(-1, 3) - np.array(local[:]), axis=1)
    return int(np.argmin(d))


def pick_faces(obj, p, seed, angle=FACE_ANGLE, margin=0.0):
    """Indices of obj's faces the decal at placement p goes on.

    Faces whose projection along p.normal overlaps the decal's rectangle (plus
    margin mm), turned at most angle from p.normal, connected to face seed
    through such faces. Never faces on the far side of the part.
    """
    me = obj.data
    if not len(me.polygons):
        return np.zeros(0, dtype=np.int64)
    co, start, total, cv, ce = _mesh_arrays(me)
    mw = np.array(obj.matrix_world, dtype=np.float64)
    world = co @ mw[:3, :3].T + mw[:3, 3]
    nf = len(start)
    fn = np.empty(nf * 3, dtype=np.float32)
    me.polygon_normals.foreach_get("vector", fn)
    nmat = np.linalg.inv(mw[:3, :3]).T  # normals transform by the inverse transpose
    fn = fn.reshape(-1, 3).astype(np.float64) @ nmat.T
    fn /= np.maximum(np.linalg.norm(fn, axis=1), 1e-12)[:, None]
    n = np.array(p.normal[:])
    facing = fn @ n >= math.cos(angle)

    u, v = np.array(p.u[:]), np.array(p.v[:])
    c = np.array(p.center[:])
    pu = (world - c) @ u
    pv = (world - c) @ v
    lu, lv = pu[cv], pv[cv]
    hw, hh = p.width / 2 + margin, p.height / 2 + margin
    over = ((np.maximum.reduceat(lu, start) >= -hw) & (np.minimum.reduceat(lu, start) <= hw)
            & (np.maximum.reduceat(lv, start) >= -hh) & (np.minimum.reduceat(lv, start) <= hh))
    cand = facing & over
    cand[seed] = True
    faces = np.flatnonzero(cand)

    # Connect the candidates through shared edges.
    index = np.full(nf, -1, dtype=np.int64)
    index[faces] = np.arange(len(faces))
    loop_face = np.repeat(np.arange(nf), total)
    keep = cand[loop_face]
    lf, le = index[loop_face[keep]], ce[keep]
    order = np.argsort(le, kind="stable")
    lf, le = lf[order], le[order]
    same = le[1:] == le[:-1]
    a, b = lf[:-1][same], lf[1:][same]
    mask = _components(len(faces), a, b, int(index[seed]))
    return faces[mask]


def footprint_outline(obj, depsgraph, p, steps=12):
    """World points of the decal's rectangle laid onto obj's surface, for the preview.

    Each point of the outline is cast back onto the surface along the normal;
    points that miss stay on the plane.
    """
    ev = obj.evaluated_get(depsgraph)
    inv = obj.matrix_world.inverted_safe()
    mw = obj.matrix_world
    corners = p.corners()
    pts = []
    reach = max(p.width, p.height, 1.0)
    for k in range(4):
        a, b = corners[k], corners[(k + 1) % 4]
        for i in range(steps):
            pts.append(a.lerp(b, i / steps))
    out = []
    n_local = (inv.to_3x3() @ -p.normal).normalized()
    for q in pts:
        start = inv @ (q + p.normal * reach)
        reach_local = (inv.to_3x3() @ (p.normal * reach * 2)).length
        ok, loc, *_ = ev.ray_cast(start, n_local, distance=reach_local)
        out.append(mw @ loc if ok else q)
    out.append(out[0])
    return out
