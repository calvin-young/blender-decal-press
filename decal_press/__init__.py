# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young

"""Decal Press: put text or an image on selected faces as a texture.

By default a decal is a texture layer over the face's own material: a copy of
that material gets a Mix node (factor = the decal's alpha) in front of the
Principled BSDF Base Color, reading the decal through its own UV map. That is
the pattern blender-3mf-io exports as a layered 3MF (multiproperties). Flatten
Decals (flatten.py) bakes every layer of a part into one texture, for programs
that show only one layer of a layered 3MF.

Each decal is its own image, packed into the .blend. Its settings live on that
image and the image is redrawn whenever a setting changes.
"""

import atexit
import hashlib
import json
import math
import os
import re
import tempfile

import blf
import bmesh
import bpy
import gpu
import imbuf
import numpy as np
from bpy.app.handlers import persistent
from gpu_extras.batch import batch_for_shader
from bpy.props import (BoolProperty, EnumProperty, FloatProperty,
                       FloatVectorProperty, IntProperty, PointerProperty,
                       StringProperty)
from bpy_extras.io_utils import ExportHelper
from mathutils import Vector

from . import flatten, place

MAX_PIXELS = 8192  # longest image side
MAX_TOTAL_PIXELS = 16_000_000  # whole text image, about 256 MB while drawing
# Full-color and Dual Tone MJF print color at the printhead's 600 dpi (0.042 mm),
# and ink bleed blurs it to about one PA 12 grain (55-60 um), so no print shows
# detail finer than that. Two texels per printhead dot is the most a decal ever needs.
PRINT_PIXELS_PER_MM = 48.0  # about 1200 dpi
MIN_TEXT_PIXELS = 256  # short side of a text image, so tiny decals stay sharp on screen
SOFT_PIXELS_PER_MM = 12.0  # half the printhead's 600 dpi: an image below this prints soft
LEGIBLE_MM = 2.0  # smallest letter height the owner aims for on printed parts
UV_MAP_LIMIT = 8  # Blender's limit per mesh
MEASURE_SIZE = 200  # font size used to measure the ink box
BASE_KEY = "decal_press_base"  # material custom property: the material it was copied from
MADE_KEY = "decal_press_made"  # material custom property: made by Decal Press
WHITE_KEY = "decal_press_white"  # material custom property: White, for faces without a material

# Bundled default: Nunito ExtraBold (SIL Open Font License, see fonts/OFL.txt),
# a static instance of the Nunito variable font at weight 800.
BUNDLED_FONT = os.path.join(os.path.dirname(__file__), "fonts", "Nunito-ExtraBold.ttf")

# Bold sans system fonts, tried when the fonts above fail to load.
FONT_CANDIDATES = (
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)

_font_ids = {}  # path -> blf font id, or None when it didn't load or draw
_drawn = {}  # decal image session_uid -> settings its pixels were drawn with
# decal image session_uid -> its address when drawn. Undo and redo re-read a changed or
# re-created image from the undo file, with blank pixels and a new address.
_drawn_at = {}
font_warnings = {}  # decal image pointer -> message, shown in the panel
_hashes = {}  # decal image session_uid -> pixel hash of what it shows
unmatched = {}  # object session_uid -> names of decals in its 3MF metadata not found
flattened_on_export = {}  # object session_uid -> decals baked into one texture by the 3MF exporter


def _prefs():
    addon = bpy.context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


def _load_font(path):
    """blf id of a font that loads and draws, or None."""
    if path not in _font_ids:
        fid = blf.load(path) if os.path.isfile(path) else -1
        ok = fid != -1 and _ink_box(fid, "Hg") is not None
        _font_ids[path] = fid if ok else None
    return _font_ids[path]


def _font_id(path, decal=None):
    """The first usable font: decal's own, the preferences', bundled, system.

    Falls back to Blender's UI font, which is always there. Records a warning
    for decal when a font it asked for couldn't be used.
    """
    prefs = _prefs()
    wanted = [bpy.path.abspath(p) for p in
              (path, prefs.default_font if prefs else "") if p]
    if decal is not None:
        font_warnings.pop(decal, None)
    for p in wanted + [BUNDLED_FONT, *FONT_CANDIDATES]:
        fid = _load_font(p)
        if fid is not None:
            return fid
        if p in wanted and decal is not None and decal not in font_warnings:
            font_warnings[decal] = f"Couldn't use font {os.path.basename(p)}, using a fallback"
    return 0


def _srgb(c):
    """Scene-linear to sRGB, one channel."""
    c = max(0.0, min(1.0, c))
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def _safe_name(text):
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("_.")
    return "Decal_" + (name[:48] or "blank")


def decal_name(s):
    if s.kind == "IMAGE":
        src = s.source
        return _safe_name(os.path.splitext(src.name)[0] if src else "image")
    return _safe_name(s.text)


# ---------------------------------------------------------------------------
# Drawing

_coverage = {}  # (font id, text, size, width, height, x, y) -> last coverage drawn
_ink_boxes = {}  # (font id, text) -> ink box


def _render_alpha(fid, text, size, width, height, x, y):
    """Coverage (h x w) of text drawn into an image, cached for redraws that keep it."""
    key = (fid, text, round(size, 4), width, height, round(x, 3), round(y, 3))
    if key not in _coverage:
        if len(_coverage) > 8:
            _coverage.clear()
        _coverage[key] = _draw_alpha(fid, text, size, width, height, x, y)
    return _coverage[key].copy()


def _draw_alpha(fid, text, size, width, height, x, y):
    """Draw text into an offscreen buffer and return its coverage (h x w)."""
    buf = imbuf.new((width, height))
    blf.size(fid, size)
    with blf.bind_imbuf(fid, buf):
        blf.color(fid, 1.0, 1.0, 1.0, 1.0)
        blf.position(fid, x, y, 0.0)
        blf.draw_buffer(fid, text)
    # imbuf has no pixel access from Python, so round-trip through a file:
    # BMP, which keeps alpha and writes 15x faster than PNG.
    fd, path = tempfile.mkstemp(suffix=".bmp")
    os.close(fd)
    try:
        buf.file_type = "BMP"
        imbuf.write(buf, filepath=path)
        img = bpy.data.images.load(path, check_existing=False)
        try:
            px = np.empty(width * height * 4, dtype=np.float32)
            img.pixels.foreach_get(px)
        finally:
            bpy.data.images.remove(img)
    finally:
        os.remove(path)
    return px.reshape(height, width, 4)[..., 3]


def _ink_box(fid, text):
    """Ink extents (x0, x1, y0, y1) relative to the pen origin at MEASURE_SIZE."""
    key = (fid, text)
    if key not in _ink_boxes:
        if len(_ink_boxes) > 256:
            _ink_boxes.clear()
        _ink_boxes[key] = _measure_ink(fid, text)
    return _ink_boxes[key]


def _measure_ink(fid, text):
    blf.size(fid, MEASURE_SIZE)
    pad = MEASURE_SIZE
    width = int(blf.dimensions(fid, text)[0]) + 2 * pad
    alpha = _draw_alpha(fid, text, MEASURE_SIZE, width, 3 * pad, pad, pad)
    ys, xs = np.nonzero(alpha > 0.02)
    if not len(xs):
        return None
    return xs.min() - pad, xs.max() + 1 - pad, ys.min() - pad, ys.max() + 1 - pad


def text_pixels_per_mm(w_mm, h_mm):
    """Image resolution for a text decal of w_mm x h_mm.

    At least print resolution, more for small decals so their short side gets
    MIN_TEXT_PIXELS, within the size limits. So the same text looks the same
    on a 2 mm face and a 200 mm one.
    """
    ppm = max(PRINT_PIXELS_PER_MM, MIN_TEXT_PIXELS / min(w_mm, h_mm))
    return min(ppm, MAX_PIXELS / max(w_mm, h_mm), math.sqrt(MAX_TOTAL_PIXELS / (w_mm * h_mm)))


def _text_pixels(s, ppm):
    """The text, drawn into an image of the decal's size at ppm pixels per mm."""
    w_mm, h_mm = max(s.width_mm, 1e-3), max(s.height_mm, 1e-3)
    # Keep the image's aspect ratio exactly the decal's, or the text stretches.
    if w_mm >= h_mm:
        height = max(4, round(h_mm * ppm))
        width = max(4, round(height * w_mm / h_mm))
    else:
        width = max(4, round(w_mm * ppm))
        height = max(4, round(width * h_mm / w_mm))
    alpha = np.zeros((height, width), dtype=np.float32)
    fid = _font_id(s.font_path, s.id_data.as_pointer())
    text_box = _ink_box(fid, s.text) if s.text.strip() else None
    if text_box:
        # Vertical extent includes a cap and a descender, so decals with and
        # without them get the same text size and baseline.
        ref = _ink_box(fid, "Hg")
        x0, x1 = text_box[0], text_box[1]
        y0, y1 = min(text_box[2], ref[2]), max(text_box[3], ref[3])
        margin = _pad_mm(s) * height / h_mm
        scale = min((height - 2 * margin) / (y1 - y0),
                    (width - 2 * margin) / (x1 - x0))
        if scale > 0:
            x = (width - (x1 - x0) * scale) / 2 - x0 * scale
            y = (height - (y1 - y0) * scale) / 2 - y0 * scale
            alpha = _render_alpha(fid, s.text, MEASURE_SIZE * scale,
                                  width, height, x, y)
            # Capital letter height on the part.
            s.letter_mm = ref[3] * scale * h_mm / height
    if not text_box:
        s.letter_mm = 0.0
    rgba = np.empty((height, width, 4), dtype=np.float32)
    rgba[..., :3] = np.array(s.text_color, dtype=np.float32)
    rgba[..., 3] = alpha
    return rgba


def _pad_mm(s):
    """Margin around the content in mm, as fitted (or from the margin, before a fit)."""
    if s.pad_mm >= 0:
        return s.pad_mm
    return s.margin * min(max(s.width_mm, 1e-3), max(s.height_mm, 1e-3))


def _image_pixels(s):
    """The source image, keyed, centred on a transparent canvas of the face's shape."""
    src = s.source
    if src is None or src.size[0] == 0 or src.size[1] == 0:
        return np.zeros((4, 4, 4), dtype=np.float32)
    w, h = src.size
    px = np.empty(w * h * 4, dtype=np.float32)
    src.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    if s.use_key:
        dist = np.linalg.norm(px[..., :3] - np.array(s.key_color, dtype=np.float32),
                              axis=-1) / np.sqrt(3.0)
        soft = max(s.key_softness, 1e-4)
        px[..., 3] *= np.clip((dist - s.key_tolerance) / soft, 0.0, 1.0)

    # Pad (never resample) to the decal's aspect ratio, keeping the margin.
    w_mm, h_mm = max(s.width_mm, 1e-3), max(s.height_mm, 1e-3)
    margin = _pad_mm(s)
    mm_per_px = min((w_mm - 2 * margin) / w, (h_mm - 2 * margin) / h)
    if mm_per_px <= 0:
        return np.zeros((4, 4, 4), dtype=np.float32)
    cw, ch = max(w, round(w_mm / mm_per_px)), max(h, round(h_mm / mm_per_px))
    step = -(-max(cw, ch) // MAX_PIXELS)  # thin the source if the canvas is too big
    if step > 1:
        px = px[::step, ::step]
        h, w = px.shape[:2]
        cw, ch = cw // step, ch // step
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    ox, oy = (cw - w) // 2, (ch - h) // 2
    canvas[oy:oy + h, ox:ox + w] = px
    return canvas


def _canvas(s):
    """The fitted canvas (x0, y0, x1, y1) in mm, or None before a fit."""
    x0, y0, x1, y1 = s.canvas
    return (x0, y0, x1, y1) if x1 - x0 > 1e-6 and y1 - y0 > 1e-6 else None


def _canvas_ppm(canvas):
    """The most pixels per mm a canvas can have within the image size limits."""
    cw, ch = canvas[2] - canvas[0], canvas[3] - canvas[1]
    return min(MAX_PIXELS / max(cw, ch), math.sqrt(MAX_TOTAL_PIXELS / (cw * ch)))


def _compose(content, ppm, s, canvas):
    """content (the decal at ppm px/mm) placed on a transparent image of the canvas.

    Readers such as MiniMagics and SmartStream repeat a texture outside its
    image whatever the 3MF tile style says, so the image covers every face the
    decal is on and nothing is left to repeat.
    """
    budget = _canvas_ppm(canvas)
    if ppm > budget * 1.0001:  # an image decal at its source resolution: thin it
        step = math.ceil(ppm / budget)
        content = content[::step, ::step]
        ppm /= step
    w_mm, h_mm = max(s.width_mm, 1e-3), max(s.height_mm, 1e-3)
    x0, y0, x1, y1 = canvas
    width, height = max(4, round((x1 - x0) * ppm)), max(4, round((y1 - y0) * ppm))
    out = np.zeros((height, width, 4), dtype=np.float32)
    if s.kind == "TEXT":
        out[..., :3] = np.array(s.text_color, dtype=np.float32)  # no dark fringes
    h, w = content.shape[:2]
    ox, oy = round((-w_mm / 2 - x0) * ppm), round((-h_mm / 2 - y0) * ppm)
    sx, sy, dx, dy = max(0, -ox), max(0, -oy), max(0, ox), max(0, oy)
    cw, ch = min(w - sx, width - dx), min(h - sy, height - dy)
    if cw > 0 and ch > 0:
        out[dy:dy + ch, dx:dx + cw] = content[sy:sy + ch, sx:sx + cw]
    return out


def decal_pixels(s):
    """RGBA float pixels (bottom row first) for decal settings s."""
    w_mm, h_mm = max(s.width_mm, 1e-3), max(s.height_mm, 1e-3)
    canvas = _canvas(s)
    if s.kind == "IMAGE":
        rgba = _image_pixels(s)
        ppm = rgba.shape[1] / w_mm
    else:
        ppm = text_pixels_per_mm(w_mm, h_mm)
        if canvas:
            ppm = min(ppm, _canvas_ppm(canvas))
        rgba = _text_pixels(s, ppm)
    if canvas:
        rgba = _compose(rgba, ppm, s, canvas)
    return rgba


def _drawn_with(s):
    """Everything that changes a decal's pixels."""
    return (s.kind, s.text, tuple(s.text_color), s.font_path, round(s.margin, 6),
            s.source.name if s.source else "", s.use_key,
            tuple(s.key_color), round(s.key_tolerance, 6), round(s.key_softness, 6),
            round(s.width_mm, 6), round(s.height_mm, 6), tuple(round(c, 6) for c in s.canvas))


def update_decal(img):
    """Redraw and rename decal image img. It's packed when the file is saved."""
    s = img.decal_press
    _drawn[img.session_uid] = _drawn_with(s)
    _drawn_at[img.session_uid] = img.as_pointer()
    if s.kind == "IMAGE" and s.source and s.source.source == "FILE" and not s.source.packed_file:
        s.source.pack()  # keep the original with the .blend, for later edits
    rgba = decal_pixels(s)
    height, width = rgba.shape[:2]
    if tuple(img.size) != (width, height):
        # A blank image of the new size: scale() would resample pixels about to be replaced.
        img.source = "GENERATED"
        img.generated_width, img.generated_height = width, height
    name = decal_name(s)
    if re.sub(r"\.\d{3}$", "", img.name) != name:
        img.name = name
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    _hashes.pop(img.session_uid, None)
    for mat in decal_materials(img):
        mat.name = "+".join([_base_name(mat)] + [n.image.name for n in decal_nodes(mat)])
    sync_metadata(decal_objects(img))


def _base_name(mat):
    base = mat.get(BASE_KEY)
    return base.name if isinstance(base, bpy.types.Material) else "Material"


def _on_change(self, context):
    """Redraw only: nothing that changes where the decal goes."""
    if self.is_decal:
        update_decal(self.id_data)


def _on_content(self, context):
    """The content's shape may have changed: find its fit rectangle again."""
    if self.is_decal and not refit(self.id_data, search=True):
        update_decal(self.id_data)


def _on_place(self, context):
    if self.is_decal:
        refit(self.id_data, search=False, redraw=False)


def _on_scale(self, context):
    if self.is_decal:
        refit(self.id_data, search=False)


def _not_decal(self, img):
    return not img.decal_press.is_decal


# ---------------------------------------------------------------------------
# Settings

# Labels that other add-ons keep up to date (Bucket Builder: where a part sits in its bucket, how it
# is turned). They register in bpy.app.driver_namespace[LABEL_PROVIDERS] as {name: provider}, where a
# provider has API_VERSION (1), title, url, kinds [(id, name, description)], sample_text(kind, prefix),
# attach(context, obj, image, kind, prefix), describe(obj) -> {"text", "copies", "kind"} or None, and
# remove(context, obj). Decal Press imports nothing from them (DECISIONS D-022).
LABEL_PROVIDERS = "decal_press_label_providers"
# Shown even before the add-on that makes them is installed, so the choice can offer to get it
KNOWN_LABELS = [("LOCATION", "Location", "Where the part sits in its bucket (XXYYZZ), kept up to date",
                 "Bucket Builder", "https://github.com/calvin-young/blender-bucket-builder/releases"),
                ("ROTATION", "Rotation", "How the part is turned (three letters, 15 degree steps)",
                 "Bucket Builder", "https://github.com/calvin-young/blender-bucket-builder/releases"),
                ("BOTH", "Location + Rotation", "Location above rotation, on two lines",
                 "Bucket Builder", "https://github.com/calvin-young/blender-bucket-builder/releases")]


def label_providers():
    """The registered label providers ({name: provider}), API version 1 only."""
    reg = bpy.app.driver_namespace.get(LABEL_PROVIDERS) or {}
    return {k: v for k, v in reg.items() if getattr(v, "API_VERSION", 0) == 1}


def label_provider(kind):
    """The provider that makes labels of this kind, or None."""
    for prov in label_providers().values():
        if any(k[0] == kind for k in getattr(prov, "kinds", ())):
            return prov
    return None


def _has_provider_label(obj):
    for prov in label_providers().values():
        try:
            if prov.describe(obj):
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


def _known(kind):
    return next((k for k in KNOWN_LABELS if k[0] == kind), None)


_label_items_keep = []  # Blender needs the strings of a dynamic enum kept alive


def _label_items(self, context):
    items = [("NONE", "Plain Text", "The text as typed")]
    seen = {"NONE"}
    for prov in label_providers().values():
        for kid, name, desc in getattr(prov, "kinds", ()):
            if kid not in seen:
                items.append((kid, name, desc))
                seen.add(kid)
    for kid, name, desc, _who, _url in KNOWN_LABELS:
        if kid not in seen:
            items.append((kid, name, desc))
            seen.add(kid)
    _label_items_keep[:] = items
    return items


KINDS = [("TEXT", "Text", "A line of text", "FONT_DATA", 0),
         ("IMAGE", "Image", "An image, optionally with one color keyed out", "IMAGE_DATA", 1)]
FITS = [("CLEAR", "Clear Area",
         "Fit the decal into the largest area inside the faces", 0),
        ("BOUNDS", "Whole Selection",
         "Fit the decal to the rectangle around the faces", 1)]
SIZES = [("FILL", "Fill", "As big as the faces allow, then Scale", 0),
         ("HEIGHT", "Letter Height", "Capital letters this tall, in mm", 1)]


class DecalSettings(bpy.types.PropertyGroup):
    """Stored on the decal's image."""
    is_decal: BoolProperty(default=False)
    kind: EnumProperty(items=KINDS, default="TEXT")
    text: StringProperty(name="Text", default="", update=_on_content)
    text_color: FloatVectorProperty(
        name="Color", subtype="COLOR_GAMMA", size=3, min=0, max=1,
        default=(0.0, 0.0, 0.0), update=_on_change)
    font_path: StringProperty(
        name="Font", subtype="FILE_PATH", update=_on_content,
        description="TTF/OTF font file. Empty uses the default font from the add-on preferences")
    margin: FloatProperty(
        name="Margin", min=0.0, max=0.45, default=0.1, subtype="FACTOR",
        update=_on_scale,
        description="Space around the decal, as a fraction of the face's short side")
    source: PointerProperty(name="Image", type=bpy.types.Image, poll=_not_decal,
                            update=_on_content)
    use_key: BoolProperty(name="Remove Color", default=False, update=_on_change,
                          description="Make one color of the image transparent")
    key_color: FloatVectorProperty(
        name="Color", subtype="COLOR_GAMMA", size=3, min=0, max=1,
        default=(1.0, 1.0, 1.0), update=_on_change)
    key_tolerance: FloatProperty(
        name="Tolerance", min=0.0, max=1.0, default=0.1, subtype="FACTOR",
        update=_on_change, description="How far a color may be from it and still be removed")
    key_softness: FloatProperty(
        name="Softness", min=0.0, max=1.0, default=0.05, subtype="FACTOR",
        update=_on_change, description="Width of the fade between removed and kept colors")
    fit: EnumProperty(items=FITS, default="CLEAR", update=_on_content, name="Fit")
    offset: FloatVectorProperty(
        name="Offset", size=2, subtype="XYZ", default=(0.0, 0.0), update=_on_place,
        description="Move the decal from its fitted position, in mm along its own axes")
    angle: FloatProperty(
        name="Rotation", subtype="ANGLE", default=0.0, soft_min=-math.pi, soft_max=math.pi,
        update=_on_place, description="Turn the decal on its faces")
    scale: FloatProperty(
        name="Scale", min=0.05, max=20.0, soft_max=4.0, default=1.0, update=_on_scale,
        description="Size relative to the fitted size")
    size_mode: EnumProperty(items=SIZES, default="FILL", name="Size", update=_on_scale)
    letter_height: FloatProperty(
        name="Letter Height", min=0.1, soft_max=50.0, default=5.0, precision=2,
        update=_on_scale, description="Height of the capital letters on the part, in mm")
    rotation: IntProperty(min=0, max=3, default=0)  # quarter turns of the fit frame
    fit_rect: FloatVectorProperty(size=4)  # (u0, v0, u1, v1) in mm in the fit frame
    width_mm: FloatProperty(default=10.0)
    pad_mm: FloatProperty(default=-1.0)  # margin around the content in mm; -1: not fitted yet
    # The faces' extent around the decal (x0, y0, x1, y1), in mm from its centre along its
    # turned axes. The image covers all of it, so every UV is inside the image.
    canvas: FloatVectorProperty(size=4)
    off_faces: BoolProperty(default=False)  # moved entirely off its faces
    letter_mm: FloatProperty(default=0.0)  # capital letter height of a text decal
    height_mm: FloatProperty(default=10.0)
    uv_map: StringProperty()
    show_expanded: BoolProperty(default=True)
    # Placed on the surface in Object Mode (Place Decal): the decal's frame in the object's
    # own space and the box drawn for it in mm. Used instead of the fit's frame and clear area.
    placed: BoolProperty(default=False)
    place_center: FloatVectorProperty(size=3)
    place_normal: FloatVectorProperty(size=3, default=(0.0, 0.0, 1.0))
    place_u: FloatVectorProperty(size=3, default=(1.0, 0.0, 0.0))
    place_size: FloatVectorProperty(size=2, default=(10.0, 10.0))


class NewDecalSettings(bpy.types.PropertyGroup):
    """What the next Add Decal creates (on the scene)."""
    kind: EnumProperty(items=KINDS, default="TEXT")
    text: StringProperty(name="Text", default="Label")
    label: EnumProperty(name="Label", items=_label_items,
                        description="Plain text, or a label another add-on keeps up to date on "
                                    "every copy of the part")
    label_prefix: StringProperty(name="Prefix", default="",
                                 description="Text before the label's code, e.g. L- gives L-505050")
    image: PointerProperty(name="Image", type=bpy.types.Image, poll=_not_decal)
    letter_height: FloatProperty(
        name="Letter Height", min=0.5, soft_max=50.0, default=5.0, precision=1,
        description="Height of the capital letters when Place Decal places text with a click, "
                    "in mm")


class DecalPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    default_font: StringProperty(
        name="Default Font", subtype="FILE_PATH",
        description="Font for text decals that don't set their own. "
                    "Empty uses the bundled Nunito ExtraBold")
    panel_location: EnumProperty(
        name="Panel", default="PROPERTIES", update=lambda self, ctx: _register_panels(),
        items=[("PROPERTIES", "Material Properties", "Under the material slots in the "
                "Properties editor's Material tab", 0),
               ("SIDEBAR", "Sidebar", "In a tab of the 3D Viewport's sidebar (N)", 1)])
    sidebar_tab: StringProperty(
        name="Sidebar Tab", default="Decal", update=lambda self, ctx: _register_panels(),
        description="Sidebar tab for the panel. Give several add-ons the same name to share a tab")

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.prop(self, "default_font")
        layout.prop(self, "panel_location", expand=True)
        row = layout.row()
        row.active = self.panel_location == "SIDEBAR"
        row.prop(self, "sidebar_tab")


# ---------------------------------------------------------------------------
# Materials

def _principled(mat):
    nodes = mat.node_tree.nodes
    bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
        out = next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)
        out = out or nodes.new("ShaderNodeOutputMaterial")
        mat.node_tree.links.new(bsdf.outputs[0], out.inputs["Surface"])
    return bsdf


def _new_material(name):
    mat = bpy.data.materials.new(name)
    if not mat.node_tree:
        mat.use_nodes = True
    return mat


def decal_nodes(mat):
    """Image Texture nodes of mat that show a decal."""
    if mat is None or mat.node_tree is None:
        return []
    return [n for n in mat.node_tree.nodes
            if n.type == "TEX_IMAGE" and n.image and n.image.decal_press.is_decal]


def decal_materials(img):
    return [m for m in bpy.data.materials if any(n.image == img for n in decal_nodes(m))]


def _uv_maps_in_use(obj):
    """UV maps read by any material on obj (decal layers and the user's own)."""
    return {n.uv_map for slot in obj.material_slots
            if slot.material and slot.material.node_tree
            for n in slot.material.node_tree.nodes if n.type == "UVMAP"}


_LAYER_UV = re.compile(r"UVMap Layer \d+")


def _spare_layer_uvs(obj, used):
    """Decal UV maps on obj's mesh that no material reads any more."""
    return [uv.name for uv in obj.data.uv_layers
            if uv.name not in used and _LAYER_UV.fullmatch(uv.name)]


def _free_layer_uv(obj):
    """A UV map name no material on obj reads, so a new decal can't move another's.

    At Blender's limit it reuses a decal map nothing reads any more rather than name a new one.
    """
    used = _uv_maps_in_use(obj)
    k = 1
    while f"UVMap Layer {k}" in used:
        k += 1
    name = f"UVMap Layer {k}"
    if name not in obj.data.uv_layers and len(obj.data.uv_layers) >= UV_MAP_LIMIT:
        name = next(iter(_spare_layer_uvs(obj, used)), name)
    return name


def uv_maps_left(obj):
    """How many more decals obj's mesh has room for: each needs a UV map of its own, and
    Blender allows UV_MAP_LIMIT per mesh, the part's own maps included (#23)."""
    used = _uv_maps_in_use(obj)
    return (max(0, UV_MAP_LIMIT - len(obj.data.uv_layers))
            + len(_spare_layer_uvs(obj, used)))


def uv_limit_problem(obj):
    """Why obj can't take another decal because of the UV map limit, or None."""
    if uv_maps_left(obj) > 0:
        return None
    return (f"{obj.name} has {len(obj.data.uv_layers)} UV maps, Blender's limit is "
            f"{UV_MAP_LIMIT} and each decal needs one: Flatten Decals frees them")


def _offer_flatten(context, objects, message):
    """Show message in a popup with a Flatten Decals button for objects (at the UV map limit)."""
    objects = [o for o in objects if object_decals(o)]
    if bpy.app.background or context.window is None or not objects:
        return
    names = "\n".join(o.name for o in objects)

    def draw(menu, _context):
        col = menu.layout.column()
        for line in message.split(": ", 1):
            col.label(text=line[:1].upper() + line[1:])
        col.label(text="Flattened decals bake into one texture and are no longer editable "
                       "(undo brings them back)", icon="INFO")
        col.separator()
        op = col.operator(DECALPRESS_OT_flatten.bl_idname, icon="TEXTURE",
                          text="Flatten Decals" if len(objects) == 1
                          else f"Flatten Decals on {len(objects)} Parts")
        op.only = names

    context.window_manager.popup_menu(draw, title="Blender's UV map limit", icon="ERROR")


def layered_copy(base, img, uv_map):
    """A copy of base with img blended over its Base Color through uv_map."""
    if base is None:
        base = white_material()  # faces without a material print white (DECISIONS D-020)
    mat = base.copy()
    mat[BASE_KEY] = mat.get(BASE_KEY) or base
    if WHITE_KEY in mat:
        del mat[WHITE_KEY]
    mat[MADE_KEY] = True
    mat.name = f"{base.name}+{img.name}"
    nt = mat.node_tree
    bsdf = _principled(mat)
    sock = bsdf.inputs["Base Color"]
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MIX"
    if sock.is_linked:
        nt.links.new(sock.links[0].from_socket, mix.inputs[6])
    else:
        mix.inputs[6].default_value = sock.default_value[:]
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "CLIP"
    uvn = nt.nodes.new("ShaderNodeUVMap")
    uvn.uv_map = uv_map
    nt.links.new(uvn.outputs["UV"], tex.inputs["Vector"])
    nt.links.new(tex.outputs["Color"], mix.inputs[7])
    nt.links.new(tex.outputs["Alpha"], mix.inputs[0])
    nt.links.new(mix.outputs[2], sock)
    x, y = bsdf.location.x, bsdf.location.y - 360 - 300 * len(decal_nodes(mat))
    mix.location = (x - 220, y)
    tex.location = (x - 520, y)
    uvn.location = (x - 720, y)
    return mat


def remove_from_material(mat, img):
    """Unhook img's layer from mat. True when no decal is left in mat."""
    nt = mat.node_tree
    for tex in [n for n in decal_nodes(mat) if n.image == img]:
        for link in list(tex.outputs["Color"].links):
            mix = link.to_node
            if mix.type == "MIX":
                below = mix.inputs[6]
                targets = [l.to_socket for l in mix.outputs[2].links]
                for t in targets:
                    if below.is_linked:
                        nt.links.new(below.links[0].from_socket, t)
                    else:
                        t.default_value = below.default_value
                nt.nodes.remove(mix)
        uvn = tex.inputs["Vector"].links[0].from_node if tex.inputs["Vector"].is_linked else None
        nt.nodes.remove(tex)
        if uvn and uvn.type == "UVMAP" and not uvn.outputs[0].is_linked:
            nt.nodes.remove(uvn)
    return not decal_nodes(mat)


# ---------------------------------------------------------------------------
# UV fitting

def _slot_index(obj, mat):
    for i, slot in enumerate(obj.material_slots):
        if slot.material == mat:
            return i
    obj.data.materials.append(mat)
    return len(obj.material_slots) - 1


def white_material():
    """Decal Press's White material, for faces that had no material (made once per file)."""
    mat = next((m for m in bpy.data.materials if m.get(WHITE_KEY) and not m.library), None)
    if mat is None:
        mat = _new_material("White")
        _principled(mat).inputs["Base Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        mat.diffuse_color = (1.0, 1.0, 1.0, 1.0)
        mat[WHITE_KEY] = True
    return mat


def _restore_empty_slots(obj):
    """Give the White slots of obj back their empty material once it has no decals left."""
    if object_decals(obj):
        return
    for slot in obj.material_slots:
        mat = slot.material
        if mat is not None and mat.get(WHITE_KEY):
            slot.material = None
            if mat.users == 0:
                bpy.data.materials.remove(mat)


def _prepare_slots(obj):
    """Give every face a real material slot before decal slots are added.

    Faces of an object with no slots, or with a material index past the last
    slot, show the last slot's material. A decal slot appended after them
    would then show on all of those faces.
    """
    if not obj.material_slots:
        obj.data.materials.append(None)
    # A part without a material prints white once it has a decal, on every face, in
    # the layers and flattened alike (Calvin, 2026-12-02; DECISIONS D-020).
    for slot in obj.material_slots:
        if slot.material is None:
            slot.material = white_material()
    last = len(obj.material_slots) - 1
    if obj.mode != "EDIT":
        me = obj.data
        index = _mesh_array(me, "material_index", len(me.polygons))
        if (index > last).any():
            me.polygons.foreach_set("material_index", np.minimum(index, last))
        return
    bm = bmesh.from_edit_mesh(obj.data)
    changed = False
    for f in bm.faces:
        if f.material_index > last:
            f.material_index = last
            changed = True
    if changed:
        bmesh.update_edit_mesh(obj.data)


def _face_indices(obj):
    """Material index of every face, from Edit Mode data when editing."""
    if obj.mode == "EDIT":
        return np.array([f.material_index for f in bmesh.from_edit_mesh(obj.data).faces],
                        dtype=np.int32)
    return _mesh_array(obj.data, "material_index", len(obj.data.polygons))


def _move_faces(obj, old, new):
    """Move the faces in slot old to slot new."""
    if obj.mode == "EDIT":
        bm = bmesh.from_edit_mesh(obj.data)
        for f in bm.faces:
            if f.material_index == old:
                f.material_index = new
        bmesh.update_edit_mesh(obj.data)
    else:
        for p in obj.data.polygons:
            if p.material_index == old:
                p.material_index = new


def _drop_unused_decal_slots(obj):
    """Remove slots holding a decal material that no face uses any more."""
    used = set(np.unique(_face_indices(obj)).tolist())
    for i in reversed(range(len(obj.material_slots))):
        mat = obj.material_slots[i].material
        if i in used or mat is None or not (decal_nodes(mat) or MADE_KEY in mat
                                             or BASE_KEY in mat):
            continue
        obj.data.materials.pop(index=i)
        if obj.mode == "EDIT":
            # pop() renumbers faces in Object Mode only.
            bm = bmesh.from_edit_mesh(obj.data)
            for f in bm.faces:
                if f.material_index > i:
                    f.material_index -= 1
            bmesh.update_edit_mesh(obj.data)
        if mat.users == 0:
            bpy.data.materials.remove(mat)


def _hull(points):
    """Convex hull of 2D points (monotone chain), counter-clockwise."""
    pts = sorted(set(points))
    if len(pts) < 3:
        return pts

    def half(seq):
        out = []
        for p in seq:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    return half(pts) + half(reversed(pts))


def _hull_candidates(xy):
    """Rows of xy (N x 2) that can be on the convex hull.

    Drops the points strictly inside the octagon of the extreme points
    (Akl-Toussaint), so the Python hull only sees the outline of dense meshes.
    """
    if len(xy) < 16:
        return xy
    x, y = xy[:, 0], xy[:, 1]
    order = [np.argmin(x), np.argmin(x + y), np.argmin(y), np.argmax(x - y),
             np.argmax(x), np.argmax(x + y), np.argmax(y), np.argmin(x - y)]
    poly = [xy[i] for k, i in enumerate(order) if k == 0 or i != order[k - 1]]
    inside = np.ones(len(xy), dtype=bool)
    for p0, p1 in zip(poly, poly[1:] + poly[:1]):
        cross = (p1[0] - p0[0]) * (y - p0[1]) - (p1[1] - p0[1]) * (x - p0[0])
        inside &= cross > 1e-12
    return xy[~inside]


def _frame_axes(normal, points, quarter_turns):
    """Image axes (u, v) on the plane of normal for world points.

    The frame is the smallest rectangle around the points, or the
    world-aligned one when it's about as small (round or square shapes).
    u runs along its long side, or the side closer to world horizontal when
    it's nearly square, and reads upright on walls and from above (or
    below) on flat faces.
    """
    a = normal.orthogonal().normalized()
    b = normal.cross(a)
    xy = np.asarray(points, dtype=np.float64) @ np.array([a[:], b[:]]).T
    hull = _hull([tuple(p) for p in _hull_candidates(xy)])
    if abs(normal.z) < 0.9:
        world = Vector((0, 0, 1)).cross(normal)
    else:
        world = Vector((1, 0, 0)) - normal * normal.x
    world.normalize()

    def extent(d):
        e = (d.dot(a), d.dot(b))
        xs = [x * e[0] + y * e[1] for x, y in hull]
        ys = [y * e[0] - x * e[1] for x, y in hull]
        return max(xs) - min(xs), max(ys) - min(ys)

    edges = [a * (x1 - x0) + b * (y1 - y0)
             for (x0, y0), (x1, y1) in zip(hull, hull[1:] + hull[:1])]
    edges = [e for e in edges if e.length > 1e-9]
    perimeter = sum(e.length for e in edges)
    best, d = None, world
    for e in edges:
        w, h = extent(e.normalized())
        if best is None or w * h < best:
            best, d = w * h, e.normalized()
    # Follow the shape only when it has real straight sides along (or across)
    # that direction; organic or round outlines stay world-aligned.
    straight = sum(e.length for e in edges
                   if abs(e.normalized().dot(d)) > 0.9998 or abs(e.normalized().dot(d)) < 0.02)
    w, h = extent(world)
    if best is None or w * h <= best * 1.02 or straight < 0.3 * perimeter:
        d = world
    w, h = extent(d)
    p = normal.cross(d)
    if max(w, h) < 1.25 * min(w, h):
        u = d if abs(d.dot(world)) >= abs(p.dot(world)) else p
    else:
        u = d if w >= h else p
    if abs(normal.z) < 0.9:
        if normal.cross(u).z < 0:
            u = -u
    elif u.x < -1e-6 or (abs(u.x) <= 1e-6 and u.y < 0):
        u = -u
    v = normal.cross(u)
    for _ in range(quarter_turns):
        u, v = v, -u
    return u, v


def _clear_rect(tris, width, height, aspect):
    """Largest rectangle (u0, v0, u1, v1) inside 2D triangles for content of aspect.

    Rasterizes the triangles and picks the covered rectangle that fits the
    content biggest, then the biggest of those. Coordinates start at 0.
    """
    cell = min(max(width, height) / 96, min(width, height) / 24)
    cell = max(cell, math.sqrt(width * height / 20000))
    nu, nv = max(1, math.ceil(width / cell)), max(1, math.ceil(height / cell))
    gu = (np.arange(nu) + 0.5) * cell
    gv = (np.arange(nv) + 0.5) * cell
    mask = np.zeros((nv, nu), dtype=bool)
    tri = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 2)
    i0 = np.clip(np.floor(tri[..., 0].min(1) / cell - 0.5), 0, nu).astype(int)
    i1 = np.clip(np.ceil(tri[..., 0].max(1) / cell - 0.5) + 1, 0, nu).astype(int)
    j0 = np.clip(np.floor(tri[..., 1].min(1) / cell - 0.5), 0, nv).astype(int)
    j1 = np.clip(np.ceil(tri[..., 1].max(1) / cell - 0.5) + 1, 0, nv).astype(int)

    def inside(t, x, y):
        (ax, ay), (bx, by), (cx, cy) = (t[..., k, :].T for k in range(3)) if t.ndim == 3 else t
        if t.ndim == 3:
            ax, ay, bx, by, cx, cy = (c[:, None] for c in (ax, ay, bx, by, cx, cy))
        d1 = (bx - ax) * (y - ay) - (by - ay) * (x - ax)
        d2 = (cx - bx) * (y - by) - (cy - by) * (x - bx)
        d3 = (ax - cx) * (y - cy) - (ay - cy) * (x - cx)
        return (((d1 >= 0) & (d2 >= 0) & (d3 >= 0))
                | ((d1 <= 0) & (d2 <= 0) & (d3 <= 0)))

    # Small triangles (dense meshes) all at once, over a k x k block of cells each.
    k = 4
    small = np.maximum(i1 - i0, j1 - j0) <= k
    if small.any():
        di, dj = np.meshgrid(np.arange(k), np.arange(k))
        ii = i0[small, None] + di.ravel()
        jj = j0[small, None] + dj.ravel()
        hit = (ii < i1[small, None]) & (jj < j1[small, None]) & inside(
            tri[small], (ii + 0.5) * cell, (jj + 0.5) * cell)
        mask[jj[hit], ii[hit]] = True
    for t in np.flatnonzero(~small):
        x, y = gu[None, i0[t]:i1[t]], gv[j0[t]:j1[t], None]
        mask[j0[t]:j1[t], i0[t]:i1[t]] |= inside(tri[t], x, y)
    if mask.all():
        return 0.0, 0.0, width, height

    # Every maximal rectangle, one histogram per row.
    best, rect = (-1.0, 0), None
    heights = np.zeros(nu, dtype=int)
    for r in range(nv):
        heights = np.where(mask[r], heights + 1, 0)
        hs = heights.tolist() + [0]
        stack = []
        for i, h in enumerate(hs):
            start = i
            while stack and stack[-1][1] >= h:
                st, sh = stack.pop()
                if sh:
                    w = i - st
                    key = (min(w / aspect, sh), w * sh)
                    if key > best:
                        best, rect = key, (st, i, r + 1 - sh, r + 1)
                start = st
            stack.append((start, h))
    if rect is None:
        return 0.0, 0.0, width, height
    c0, c1, r0, r1 = rect
    # Cell centres are inside; the edges may be half a cell out.
    u0, u1 = (c0 + 0.5) * cell, min(width, (c1 - 0.5) * cell)
    v0, v1 = (r0 + 0.5) * cell, min(height, (r1 - 0.5) * cell)
    if u1 - u0 < cell:
        u0, u1 = c0 * cell, min(width, c1 * cell)
    if v1 - v0 < cell:
        v0, v1 = r0 * cell, min(height, r1 * cell)
    return u0, v0, u1, v1


def _text_metrics(s):
    """(width, height, cap height) of the text's ink at MEASURE_SIZE, or None.

    The height spans a capital and a descender, as the text is drawn.
    """
    if s.kind != "TEXT" or not s.text.strip():
        return None
    fid = _font_id(s.font_path, s.id_data.as_pointer())
    box, ref = _ink_box(fid, s.text), _ink_box(fid, "Hg")
    if not box or not ref:
        return None
    return box[1] - box[0], max(box[3], ref[3]) - min(box[2], ref[2]), ref[3]


def _content_aspect(s):
    """Width / height of what the decal shows."""
    if s.kind == "IMAGE":
        src = s.source
        return src.size[0] / src.size[1] if src and src.size[1] else 1.0
    m = _text_metrics(s)
    return m[0] / m[1] if m else 1.0


def _letter_box(s):
    """Decal (w, h, margin) in mm for text whose capitals are s.letter_height tall."""
    m = _text_metrics(s)
    if m is None:
        return None
    ink_w, ink_h, cap = m
    h_ink = s.letter_height * ink_h / cap
    w_ink = h_ink * ink_w / ink_h
    pad = s.margin * min(w_ink, h_ink) / (1 - 2 * s.margin)
    return w_ink + 2 * pad, h_ink + 2 * pad, pad


def _content_box(s, avail_w, avail_h):
    """Decal (w, h, margin) in mm: the content as big as fits in avail_w x avail_h.

    The margin is a fraction of the available short side. The decal hugs the
    content, so its image spends every pixel on the text or picture.
    """
    if s.kind == "TEXT":
        m = _text_metrics(s)
        if m is None:
            return None
        cw, ch = m[0], m[1]
    else:
        src = s.source
        if src is None or not src.size[0] or not src.size[1]:
            return None
        cw, ch = src.size
    pad = s.margin * min(avail_w, avail_h)
    k = min((avail_w - 2 * pad) / cw, (avail_h - 2 * pad) / ch)
    if k <= 0:
        return None
    return cw * k + 2 * pad, ch * k + 2 * pad, pad


def _mesh_array(me, kind, n):
    """Mesh data as a numpy array, read the fastest way that sees the current mesh.

    In Object Mode the attribute API is 10-80x faster than the legacy polygon,
    loop and vertex collections. In Edit Mode mesh.attributes shows the edit
    mesh's layers instead, so read the synced mesh through the legacy ones.
    """
    editing = me.is_editmode
    if kind == "material_index":
        out = np.zeros(n, dtype=np.int32)
        attr = None if editing else me.attributes.get("material_index")
        if editing:
            me.polygons.foreach_get("material_index", out)
        elif attr is not None:
            attr.data.foreach_get("value", out)
    elif kind == "corner_vert":
        out = np.empty(n, dtype=np.int32)
        if editing:
            me.loops.foreach_get("vertex_index", out)
        else:
            me.attributes[".corner_vert"].data.foreach_get("value", out)
    else:  # position
        out = np.empty(n * 3, dtype=np.float32)
        if editing:
            me.vertices.foreach_get("co", out)
        else:
            me.attributes["position"].data.foreach_get("vector", out)
    return out


def _decal_loops(obj, img):
    """(faces, loops, loop vertices) of obj's mesh where img shows, as arrays, or None."""
    me = obj.data
    slots = [i for i, slot in enumerate(obj.material_slots)
             if slot.material and any(n.image == img for n in decal_nodes(slot.material))]
    nf, nl = len(me.polygons), len(me.loops)
    if not slots or not nf:
        return None
    mat = _mesh_array(me, "material_index", nf)
    faces = np.flatnonzero(np.isin(mat, slots))
    if not len(faces):
        return None
    start = np.empty(nf, dtype=np.int32)
    me.polygons.foreach_get("loop_start", start)
    total = np.diff(np.append(start, nl))
    counts = total[faces]
    ends = np.cumsum(counts)
    offsets = np.arange(ends[-1]) - np.repeat(ends - counts, counts)
    loops = np.repeat(start[faces], counts) + offsets
    loop_vert = _mesh_array(me, "corner_vert", nl)
    # Each loop's successor within its face, for edge-based normals.
    nxt = np.arange(1, len(loops) + 1)
    nxt[ends - 1] = ends - counts
    return faces, loops, loop_vert[loops], nxt


def fit_decal(obj, img, search=True):
    """UVs (loops, uv) mapping the faces of obj that show img onto it, or None.

    Reads obj.data (synced from Edit Mode by the caller). The decal sits in its
    fit rectangle, found again when search is set (or never found yet), then
    moved, turned and sized by its placement settings. Stores the decal's size.
    """
    s = img.decal_press
    found = _decal_loops(obj, img)
    if found is None:
        return None
    faces, loops, verts, nxt = found
    me = obj.data
    co = _mesh_array(me, "position", len(me.vertices))
    mw = np.array(obj.matrix_world, dtype=np.float64)
    world = co.reshape(-1, 3).astype(np.float64) @ mw[:3, :3].T + mw[:3, 3]

    corners = world[verts]
    points = world[np.unique(verts)]
    if s.placed:
        normal, u, v = _placed_axes(obj, s)
    else:
        # Sum of p x p_next over every face's edges: twice the area-weighted normal.
        # A mirroring transform reverses the winding, so flip it back.
        normal = Vector(np.cross(corners, corners[nxt]).sum(axis=0))
        if np.linalg.det(mw[:3, :3]) < 0:
            normal = -normal
        if normal.length < 1e-9:
            return None
        normal.normalize()
        u, v = _frame_axes(normal, points, s.rotation)
    uv_axes = np.array([u[:], v[:]]).T
    pu, pv = (points @ uv_axes).T
    umin, vmin = pu.min(), pv.min()
    width, height = pu.max() - umin, pv.max() - vmin
    if width < 1e-6 or height < 1e-6:
        return None

    if s.placed:
        # The box it was placed with, centred where it was placed.
        c = obj.matrix_world @ Vector(s.place_center)
        w, h = s.place_size if s.rotation % 2 == 0 else tuple(reversed(s.place_size))
        cu0, cv0 = c.dot(u) - umin, c.dot(v) - vmin
        s.fit_rect = (cu0 - w / 2, cv0 - h / 2, cu0 + w / 2, cv0 + h / 2)
    elif search or s.fit_rect[2] <= s.fit_rect[0]:
        if s.fit == "CLEAR":
            me.calc_loop_triangles()
            nt = len(me.loop_triangles)
            tri_verts = np.empty(nt * 3, dtype=np.int32)
            tri_face = np.empty(nt, dtype=np.int32)
            me.loop_triangles.foreach_get("vertices", tri_verts)
            me.loop_triangles.foreach_get("polygon_index", tri_face)
            keep = np.isin(tri_face, faces)
            tris = world[tri_verts.reshape(-1, 3)[keep]] @ uv_axes - (umin, vmin)
            s.fit_rect = _clear_rect(tris, width, height, _content_aspect(s))
        else:
            s.fit_rect = (0.0, 0.0, width, height)
    u0, v0, u1, v1 = s.fit_rect
    cu = umin + (u0 + u1) / 2 + s.offset[0]
    cv = vmin + (v0 + v1) / 2 + s.offset[1]
    avail_w, avail_h = max((u1 - u0) * s.scale, 1e-3), max((v1 - v0) * s.scale, 1e-3)
    if s.kind == "TEXT" and s.size_mode == "HEIGHT":
        box = _letter_box(s)
    else:
        box = _content_box(s, avail_w, avail_h)
    if box:
        dw, dh, s.pad_mm = box
    else:
        dw, dh, s.pad_mm = avail_w, avail_h, s.margin * min(avail_w, avail_h)
    ca, sa = math.cos(-s.angle), math.sin(-s.angle)
    # Off its faces when its turned bounds miss the faces' bounds entirely.
    ex = abs(dw * ca) + abs(dh * sa)
    ey = abs(dw * sa) + abs(dh * ca)
    s.off_faces = bool(abs(cu - umin - width / 2) >= (width + ex) / 2
                       or abs(cv - vmin - height / 2) >= (height + ey) / 2)

    x, y = (corners @ uv_axes - (cu, cv)).T
    xr, yr = x * ca - y * sa, x * sa + y * ca  # along the decal's turned axes, from its centre
    x0, x1, y0, y1 = xr.min(), xr.max(), yr.min(), yr.max()
    x1, y1 = max(x1, x0 + 1e-3), max(y1, y0 + 1e-3)
    uv = np.empty((len(loops), 2), dtype=np.float32)
    uv[:, 0] = (xr - x0) / (x1 - x0)
    uv[:, 1] = (yr - y0) / (y1 - y0)
    s.canvas = (x0, y0, x1, y1)
    s.width_mm, s.height_mm = dw, dh
    return faces, loops, uv


def _placed_axes(obj, s):
    """World (normal, u, v) of a decal placed on the surface, turned by its quarter turns."""
    m = obj.matrix_world.to_3x3()
    n = (m.inverted_safe().transposed() @ Vector(s.place_normal)).normalized()
    u = m @ Vector(s.place_u)
    u = (u - n * u.dot(n)).normalized()
    v = n.cross(u)
    for _ in range(s.rotation):
        u, v = v, -u
    return n, u, v


def decal_objects(img):
    """Mesh objects with a material that shows img."""
    mats = set(decal_materials(img))
    return [o for o in bpy.data.objects if o.type == "MESH"
            and any(slot.material in mats for slot in o.material_slots)]


refit_problems = []  # why the last refit skipped an object, for the operators to report


def refit(img, search=True, redraw=True, objects=None):
    """Refit decal img on its objects and redraw it."""
    s = img.decal_press
    ok = False
    refit_problems.clear()
    for obj in objects or decal_objects(img):
        editing = obj.mode == "EDIT"
        if editing:
            obj.update_from_editmode()  # read the edited mesh with numpy
        fitted = fit_decal(obj, img, search)
        if fitted is None:
            continue
        faces, loops, uv = fitted
        if not s.uv_map:
            active = obj.data.uv_layers.active
            s.uv_map = active.name if active else "UVMap"
        if s.uv_map not in obj.data.uv_layers and len(obj.data.uv_layers) >= UV_MAP_LIMIT:
            # Its UV map is gone and Blender has no room for another (#23): say so rather
            # than draw it through another decal's map.
            refit_problems.append(f"{img.name}'s UV map {s.uv_map} is missing on {obj.name}, "
                                  f"which has {UV_MAP_LIMIT} UV maps already: "
                                  "Flatten Decals frees them")
            continue
        ok = True
        if editing:
            bm = bmesh.from_edit_mesh(obj.data)
            layer = bm.loops.layers.uv.get(s.uv_map) or bm.loops.layers.uv.new(s.uv_map)
            bm.faces.ensure_lookup_table()
            k = 0
            for fi in faces.tolist():
                for loop in bm.faces[fi].loops:
                    loop[layer].uv = uv[k]
                    k += 1
            bmesh.update_edit_mesh(obj.data)
        else:
            me = obj.data
            if s.uv_map not in me.uv_layers and me.uv_layers.new(name=s.uv_map) is None:
                refit_problems.append(f"Blender could not add UV map {s.uv_map} to {obj.name}")
                continue
            attr = me.attributes[s.uv_map]  # 30x faster than uv_layers[...].data
            data = np.empty(len(me.loops) * 2, dtype=np.float32)
            attr.data.foreach_get("vector", data)
            data = data.reshape(-1, 2)
            data[loops] = uv
            attr.data.foreach_set("vector", data.ravel())
            me.update()
    if ok and redraw:
        update_decal(img)
    elif ok:
        sync_metadata(objects or decal_objects(img))
    return ok


def active_material(context):
    """The material under the active face (Edit Mode) or in the active slot."""
    obj = context.active_object
    if obj is None or obj.type != "MESH":
        return None
    if obj.mode != "EDIT":
        return obj.active_material
    bm = bmesh.from_edit_mesh(obj.data)
    face = bm.faces.active
    if face is None or not face.select:
        face = next((f for f in bm.faces if f.select), None)
    if face and face.material_index < len(obj.material_slots):
        return obj.material_slots[face.material_index].material
    return None


def active_decals(context):
    return [n.image for n in decal_nodes(active_material(context))]


def object_decals(obj):
    """Every decal shown on obj, in slot order."""
    found = []
    for slot in obj.material_slots if obj and obj.type == "MESH" else ():
        for n in decal_nodes(slot.material):
            if n.image not in found:
                found.append(n.image)
    return found


def decals_on(obj):
    """The decals shown on obj, for other add-ons (e.g. an export check).

    A list of dicts: name, kind ("TEXT" or "IMAGE"), text, width_mm, height_mm,
    letter_mm (0 for images), and problems: a
    list of short strings ("letters under 2 mm", "moved off its faces").
    Other add-ons find it through the add-on's module, e.g.
    ``sys.modules["bl_ext.user_default.decal_press"].decals_on(obj)``.
    """
    out = []
    for img in object_decals(obj):
        s = img.decal_press
        problems = []
        if s.kind == "TEXT" and 0 < s.letter_mm < LEGIBLE_MM:
            problems.append(f"letters under {LEGIBLE_MM:g} mm")
        if s.off_faces:
            problems.append("moved off its faces")
        out.append({"name": img.name, "kind": s.kind, "text": s.text if s.kind == "TEXT" else "",
                    "width_mm": s.width_mm, "height_mm": s.height_mm,
                    "letter_mm": s.letter_mm if s.kind == "TEXT" else 0.0,
                    "problems": problems})
    return out


# ---------------------------------------------------------------------------
# 3MF round trip (DECISIONS D-015)
#
# Each object carries its decals' settings as one 3MF metadata entry, in the
# custom property format blender-3mf-io reads and writes ({"value",
# "datatype", "preserve"}): exported on the part's <object>, read back as a
# custom property on import. adopt_imported() then finds each decal's image
# among the imported textures and makes it an editable decal again. Programs
# that drop the metadata leave a plain, printable texture layer.

META_NAME = "dp:decals"
META_NAMESPACE = "urn:decal-press"
META_VERSION = 1
NAMESPACES_PROPERTY = "3mf_metadata_namespaces"  # blender-3mf-io: {prefix: URI} on the scene
# Settings that aren't written: derived from the import, UI state, or a pointer.
_NOT_SAVED = {"rna_type", "name", "is_decal", "source", "uv_map", "show_expanded", "off_faces"}
FONT_DIRS = ("C:/Windows/Fonts", "/System/Library/Fonts", "/Library/Fonts",
             os.path.expanduser("~/Library/Fonts"), os.path.expanduser("~/.fonts"),
             os.path.expanduser("~/.local/share/fonts"), "/usr/share/fonts",
             "/usr/local/share/fonts")
_adopt_seen = set()  # (object session_uid, metadata value) already looked at
_adopt_queued = False


def pixel_hash(img):
    """SHA-256 of an image's size and 8-bit RGBA pixels.

    The same before export and after import: a PNG keeps 8-bit pixels exactly,
    whatever its encoder or compression.
    """
    cached = _hashes.get(img.session_uid) if img.decal_press.is_decal else None
    if cached:
        return cached
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    digest = hashlib.sha256(f"{w}x{h}:".encode())
    digest.update(np.clip(np.round(px * 255.0), 0, 255).astype(np.uint8).tobytes())
    out = digest.hexdigest()
    if img.decal_press.is_decal:
        _hashes[img.session_uid] = out
    return out


def _settings_dict(s):
    out = {}
    for prop in s.bl_rna.properties:
        key = prop.identifier
        if key in _NOT_SAVED or prop.type in {"POINTER", "COLLECTION"}:
            continue
        value = getattr(s, key)
        if key == "font_path":
            value = os.path.basename(bpy.path.abspath(value)) if value else ""  # no local paths
        elif getattr(prop, "is_array", False):
            value = list(value)
        out[key] = value
    return out


def _entry(img):
    s = img.decal_press
    entry = {"image_sha256": pixel_hash(img), "image_name": img.name,
             "settings": _settings_dict(s)}
    if s.kind == "IMAGE" and s.source:
        entry["source_name"] = s.source.name
    bases = {m.get(BASE_KEY) for m in decal_materials(img)}
    names = sorted(b.name for b in bases if isinstance(b, bpy.types.Material))
    if names:
        entry["bases"] = names  # what the decal was put on, to give the faces back on Remove
    return entry


def sync_metadata(objects):
    """Write each object's decals into its 3MF metadata entry (or remove the entry)."""
    for obj in objects or ():
        if obj is None or obj.type != "MESH":
            continue
        decals = object_decals(obj)
        if not decals:
            if META_NAME in obj:
                del obj[META_NAME]
            continue
        value = json.dumps({"version": META_VERSION, "decals": [_entry(i) for i in decals]},
                           separators=(",", ":"), sort_keys=True)
        old = obj.get(META_NAME)
        if not (hasattr(old, "get") and old.get("value") == value):
            obj[META_NAME] = {"datatype": "xs:string", "preserve": True, "value": value}
        for scene in set(obj.users_scene) | {bpy.context.scene}:
            if scene is None:
                continue
            table = dict(scene.get(NAMESPACES_PROPERTY, {}))
            if table.get("dp") != META_NAMESPACE:
                table["dp"] = META_NAMESPACE
                scene[NAMESPACES_PROPERTY] = table


def _metadata(obj):
    """The parsed dp:decals entry of obj, or None."""
    entry = obj.get(META_NAME)
    value = entry.get("value") if hasattr(entry, "get") else entry
    if not isinstance(value, str):
        return None
    try:
        data = json.loads(value)
    except ValueError:
        return None
    return data if isinstance(data, dict) and isinstance(data.get("decals"), list) else None


def _stem(name):
    """An image name without extension, Blender's .001 or an importer's _1 suffix."""
    name = re.sub(r"\.\d{3}$", "", os.path.basename(str(name or "")))
    return os.path.splitext(name)[0] if name.lower().endswith((".png", ".jpg", ".jpeg")) else name


def _texture_images(obj):
    """Images shown through Image Texture nodes of obj's materials, in slot order."""
    out = []
    for slot in obj.material_slots:
        mat = slot.material
        for n in (mat.node_tree.nodes if mat and mat.node_tree else ()):
            if n.type == "TEX_IMAGE" and n.image and n.image not in out:
                out.append(n.image)
    return out


def _match(entry, candidates, hashes):
    want = entry.get("image_sha256")
    if want:
        for img in candidates:
            if img.size[0] and img not in hashes:
                hashes[img] = pixel_hash(img)
            if hashes.get(img) == want:
                return img
    name = _stem(entry.get("image_name"))
    for key in (lambda i: _stem(i.get("3mf_path", "")), lambda i: _stem(i.name),
                lambda i: re.sub(r"_\d+$", "", _stem(i.name))):
        for img in candidates:
            if name and key(img) == name:
                return img
    return None


def _find_font(name):
    """A font file called name: the default, a known font, or one in the usual font folders."""
    if not name or name == os.path.basename(BUNDLED_FONT):
        return ""
    prefs = _prefs()
    known = [prefs.default_font if prefs else "", *FONT_CANDIDATES]
    for p in known:
        if p and os.path.basename(bpy.path.abspath(p)) == name and os.path.isfile(bpy.path.abspath(p)):
            return p
    for folder in FONT_DIRS:
        for root, _dirs, files in os.walk(folder) if os.path.isdir(folder) else ():
            if name in files:
                return os.path.join(root, name)
    return name  # not here: drawing falls back to the default font and says so


def _bottom_color(mat):
    """Color of the bottom layer of an imported layered material, or None."""
    if mat is None or mat.node_tree is None:
        return None
    rgb = next((n for n in mat.node_tree.nodes if n.type == "RGB"), None)
    return tuple(rgb.outputs[0].default_value[:]) if rgb else None


def _find_base(obj, names, layered):
    """The material a decal was put on: the plain material of obj named in its metadata that
    looks most like the layered material's bottom layer, or (layered only) a new one of that
    color. Existing materials outside obj are never touched."""
    color = _bottom_color(layered)
    found = []
    for slot in obj.material_slots:
        mat = slot.material
        if (mat and re.sub(r"\.\d{3}$", "", mat.name) in names and not mat.get("3mf_layered")
                and MADE_KEY not in mat and mat not in found and not any(
                    n.type == "TEX_IMAGE" for n in (mat.node_tree.nodes if mat.node_tree else ()))):
            found.append(mat)
    if found:
        if color is None:
            return found[0]
        def distance(mat):
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) \
                if mat.node_tree else None
            c = bsdf.inputs["Base Color"].default_value[:] if bsdf else mat.diffuse_color[:]
            return sum((x - y) ** 2 for x, y in zip(c[:3], color[:3]))
        return min(found, key=distance)
    if color is None:
        return None
    base = _new_material(names[0] if names else "Material")
    _principled(base).inputs["Base Color"].default_value = color
    base.diffuse_color = color
    return base


def _source_from(img, s, name):
    """The picture of an image decal, cut from the decal image (already keyed)."""
    canvas = _canvas(s)
    w, h = img.size
    if not canvas or not w or not h:
        return None
    x0, y0, x1, y1 = canvas
    ppm = w / (x1 - x0)
    pad = _pad_mm(s)
    hw, hh = s.width_mm / 2 - pad, s.height_mm / 2 - pad
    c0, c1 = max(0, round((-hw - x0) * ppm)), min(w, round((hw - x0) * ppm))
    r0, r1 = max(0, round((-hh - y0) * ppm)), min(h, round((hh - y0) * ppm))
    if c1 - c0 < 1 or r1 - r0 < 1:
        return None
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    crop = np.ascontiguousarray(px.reshape(h, w, 4)[r0:r1, c0:c1])
    src = bpy.data.images.new(name or f"{img.name} source", c1 - c0, r1 - r0, alpha=True)
    src.alpha_mode = "STRAIGHT"
    src.pixels.foreach_set(crop.ravel())
    src.pack()
    return src


def _adopt(obj, img, entry):
    """Make imported image img an editable decal again, from its metadata entry."""
    s = img.decal_press
    for key, value in (entry.get("settings") or {}).items():
        if key in _NOT_SAVED or key not in s.bl_rna.properties:
            continue  # a newer version's setting, or one rebuilt from the import
        try:
            setattr(s, key, value)
        except (TypeError, ValueError, AttributeError):
            pass
    s.font_path = _find_font(s.font_path)
    if (entry.get("settings") or {}).get("mode") == "REPLACE":
        s["mode"] = LEGACY_REPLACE  # from 0.9.0 or earlier: converted by adopt_imported
    mats = [slot.material for slot in obj.material_slots if slot.material
            and slot.material.node_tree and any(n.type == "TEX_IMAGE" and n.image == img
                                                for n in slot.material.node_tree.nodes)]
    uv_map = ""
    for mat in mats:
        for n in mat.node_tree.nodes:
            if n.type == "TEX_IMAGE" and n.image == img and n.inputs["Vector"].is_linked:
                src = n.inputs["Vector"].links[0].from_node
                if src.type == "UVMAP" and src.uv_map:
                    uv_map = uv_map or src.uv_map
    active = obj.data.uv_layers.active
    s.uv_map = uv_map or (active.name if active else "UVMap")
    for mat in mats:
        mat[MADE_KEY] = True
        if not isinstance(mat.get(BASE_KEY), bpy.types.Material):
            names = [str(n) for n in entry.get("bases") or () if n]
            if mat.get("3mf_base_material"):
                names.append(str(mat["3mf_base_material"]))
            base = _find_base(obj, names, mat)
            if base is not None:
                mat[BASE_KEY] = base
    if s.kind == "IMAGE":
        s.source = _source_from(img, s, entry.get("source_name"))
        s.use_key = False  # the cut-out is already keyed
    img.alpha_mode = "STRAIGHT"
    s.is_decal = True
    _drawn[img.session_uid] = _drawn_with(s)  # nothing to redraw until it's edited
    _drawn_at[img.session_uid] = img.as_pointer()


def adopt_decals(obj):
    """Turn the decals named in obj's 3MF metadata back into editable decals.

    Images are matched by pixel hash, then by the texture's 3MF path, then by
    name. Returns the adopted images; entries not found go to ``unmatched``.
    """
    data = _metadata(obj) if obj.type == "MESH" else None
    if data is None:
        return []
    if _has_provider_label(obj):  # its label's template is hidden by the copies' own images (D-022)
        unmatched.pop(obj.session_uid, None)
        return []
    have = {_stem(i.name) for i in object_decals(obj)}
    candidates = [i for i in _texture_images(obj) if not i.decal_press.is_decal]
    hashes, adopted, missing = {}, [], []
    for entry in data["decals"]:
        if not isinstance(entry, dict):
            continue
        img = _match(entry, candidates, hashes) if candidates else None
        if img is None:
            if _stem(entry.get("image_name")) not in have:
                missing.append(str(entry.get("image_name") or "?"))
            continue
        _adopt(obj, img, entry)
        candidates.remove(img)
        adopted.append(img)
    if missing and not adopted and not have and not flatten.has_layers(obj):
        # Exported with Layered Textures: Flatten: the decals are part of one plain
        # texture now, so the entry describes nothing that can be edited.
        del obj[META_NAME]
        flattened_on_export[obj.session_uid] = len(missing)
        missing = []
    if missing:
        unmatched[obj.session_uid] = missing
    else:
        unmatched.pop(obj.session_uid, None)
    return adopted


def adopt_imported(objects=None):
    """Adopt the decals of every object with new dp:decals metadata (after a 3MF import)."""
    adopted = []
    for obj in objects if objects is not None else list(bpy.data.objects):
        entry = obj.get(META_NAME) if obj.type == "MESH" else None
        if entry is None:
            continue
        key = (obj.session_uid, str(entry.get("value") if hasattr(entry, "get") else entry))
        if key in _adopt_seen and objects is None:
            continue
        _adopt_seen.add(key)
        adopted += adopt_decals(obj)
    if adopted:
        convert_legacy_decals()
        _batches.clear()
    return adopted


def _adopt_timer():
    global _adopt_queued
    _adopt_queued = False
    try:
        adopt_imported()
    except Exception as e:  # never break the user's session over metadata
        print(f"Decal Press: couldn't adopt decals from 3MF metadata: {e}")
    return None


def _queue_adoption():
    global _adopt_queued
    if not _adopt_queued:
        _adopt_queued = True
        bpy.app.timers.register(_adopt_timer, first_interval=0.0)


# ---------------------------------------------------------------------------
# Operators

class DECALPRESS_OT_add(bpy.types.Operator):
    """Put a new text or image decal on the selected faces"""
    bl_idname = "decal_press.add"
    bl_label = "Add Decal"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.edit_object
        return obj is not None and obj.type == "MESH"

    def execute(self, context):
        new = context.scene.decal_press_new
        if new.kind == "IMAGE" and new.image is None:
            self.report({"WARNING"}, "Pick or open an image first")
            return {"CANCELLED"}
        # Every object in Edit Mode with selected faces gets its own decal.
        objects = [o for o in context.objects_in_mode_unique_data if o.type == "MESH"
                   and any(f.select for f in bmesh.from_edit_mesh(o.data).faces)]
        if not objects:
            self.report({"WARNING"}, "Select the faces for the decal")
            return {"CANCELLED"}
        problems = [p for p in (self._check(o, new) for o in objects) if p]
        if problems:
            self.report({"WARNING"}, "; ".join(problems))
            full = [o for o in objects if uv_limit_problem(o)]
            if full:
                _offer_flatten(context, full, "; ".join(uv_limit_problem(o) for o in full))
            return {"CANCELLED"}
        for obj in objects:
            self._add(obj, new)
        return {"FINISHED"}

    @staticmethod
    def _check(obj, new):
        """What stops a decal going on obj's selected faces, or None."""
        name = f"{obj.name}: " if len(bpy.context.objects_in_mode_unique_data) > 1 else ""
        selected = [f for f in bmesh.from_edit_mesh(obj.data).faces if f.select]
        nmat = obj.matrix_world.to_3x3().inverted_safe().transposed()
        normal, total = Vector(), 0.0
        for f in selected:
            n = (nmat @ f.normal) * f.calc_area()
            normal += n
            total += n.length
        if total < 1e-12:
            return name + "the selected faces have no area"
        if normal.length < 0.2 * total:
            return (name + "the selected faces point in all directions: "
                    "select faces on one side of the part")
        return uv_limit_problem(obj)

    @staticmethod
    def _add(obj, new):
        """Put a new decal on obj's selected faces. _check passed."""
        _prepare_slots(obj)
        bm = bmesh.from_edit_mesh(obj.data)  # slot changes can rebuild it
        new_decal(obj, new, [f.index for f in bm.faces if f.select])


def new_decal(obj, new, faces, **settings):
    """A new decal from new (NewDecalSettings) on faces of obj, in Edit or Object Mode.

    _prepare_slots(obj) ran. settings are set on the decal before its first fit.
    """
    faces = np.asarray(faces, dtype=np.int64)
    slots = obj.material_slots
    index = _face_indices(obj)
    bases = {int(i): slots[int(i)].material for i in np.unique(index[faces])}

    img = bpy.data.images.new("Decal", 4, 4, alpha=True)
    img.alpha_mode = "STRAIGHT"
    s = img.decal_press
    s.kind = new.kind
    if new.kind == "TEXT":
        s.text = new.text
    else:
        s.source = new.image
    img.name = decal_name(s)

    s.uv_map = _free_layer_uv(obj)
    copies = {base: layered_copy(base, img, s.uv_map) for base in set(bases.values())}
    targets = {i: copies[b] for i, b in bases.items()}
    slot_of = {m: _slot_index(obj, m) for m in set(targets.values())}
    remap = np.arange(max(len(obj.material_slots), int(index.max()) + 1), dtype=np.int32)
    for i, mat in targets.items():
        remap[i] = slot_of[mat]

    if obj.mode == "EDIT":
        bm = bmesh.from_edit_mesh(obj.data)  # slot changes can rebuild it
        bm.faces.ensure_lookup_table()
        for fi in faces.tolist():
            f = bm.faces[fi]
            f.material_index = int(remap[f.material_index])
        bmesh.update_edit_mesh(obj.data)
    else:
        index[faces] = remap[index[faces]]
        obj.data.polygons.foreach_set("material_index", index)
        obj.data.update()
    _drop_unused_decal_slots(obj)  # a decal moved onto every face of another one
    for key, value in settings.items():
        setattr(s, key, value)
    s.is_decal = True
    refit(img, objects=[obj])
    obj.active_material_index = next(i for i, slot in enumerate(obj.material_slots)
                                     if slot.material in targets.values())
    return img


# ---------------------------------------------------------------------------
# Place Decal: Object Mode, click or drag a box on the part (#21, DECISIONS D-017)

CLICK_IMAGE_MM = 20.0  # long side of an image decal placed with a click
TURN_STEP = math.radians(15.0)
_place_draw = {}  # what the running Place Decal draws: "rect" (region, pixels), "outline", "up"


def _new_metrics(new):
    """(width, height, cap height) of new's text ink in the default font, or None."""
    if new.kind != "TEXT" or not new.text.strip():
        return None
    fid = _font_id("")
    box, ref = _ink_box(fid, new.text), _ink_box(fid, "Hg")
    if not box or not ref:
        return None
    return box[1] - box[0], max(box[3], ref[3]) - min(box[2], ref[2]), ref[3]


def _click_size(new):
    """(w, h) in mm of a decal placed with a click: text at new.letter_height, else 20 mm."""
    margin = DecalSettings.bl_rna.properties["margin"].default
    m = _new_metrics(new)
    if m:
        ink_w, ink_h, cap = m
        h = new.letter_height * ink_h / cap
        w = h * ink_w / ink_h
        pad = margin * min(w, h) / (1 - 2 * margin)
        return w + 2 * pad, h + 2 * pad
    src = new.image if new.kind == "IMAGE" else None
    if src and src.size[0] and src.size[1]:
        a = src.size[0] / src.size[1]
        return (CLICK_IMAGE_MM, CLICK_IMAGE_MM / a) if a >= 1 else (CLICK_IMAGE_MM * a,
                                                                    CLICK_IMAGE_MM)
    return CLICK_IMAGE_MM, CLICK_IMAGE_MM / 3


def _fill_size(new, w, h):
    """(w, h) in mm of new's content filling a w x h box, as Fill sizes it."""
    margin = DecalSettings.bl_rna.properties["margin"].default
    m = _new_metrics(new)
    src = new.image if new.kind == "IMAGE" else None
    if m:
        cw, ch = m[0], m[1]
    elif src and src.size[0] and src.size[1]:
        cw, ch = src.size
    else:
        return w, h
    pad = margin * min(w, h)
    k = min((w - 2 * pad) / cw, (h - 2 * pad) / ch)
    return (cw * k + 2 * pad, ch * k + 2 * pad) if k > 0 else (w, h)


def _view_under(context, x, y):
    """(area, region) of the 3D Viewport's main region under window pixel x, y, or None."""
    def inside(r):
        return r.x <= x < r.x + r.width and r.y <= y < r.y + r.height

    for area in context.window.screen.areas:
        if area.type != "VIEW_3D" or not inside(area):
            continue
        # The sidebar, toolbar and headers overlap the main region.
        if any(r.type != "WINDOW" and r.width > 1 and r.height > 1 and inside(r)
               for r in area.regions):
            return None
        for region in area.regions:
            if (region.type == "WINDOW" and region.x <= x < region.x + region.width
                    and region.y <= y < region.y + region.height):
                return area, region
    return None


def placement_problem(obj, new):
    """Why a decal can't be placed on obj, in one line, or None."""
    if obj.type != "MESH":
        return f"{obj.name} is a {obj.type.title()} object: decals go on meshes (convert it first)"
    if obj.library or obj.data.library or obj.override_library:
        return f"{obj.name} is linked from another file: make it local to add a decal"
    if not obj.data.polygons:
        return f"{obj.name} has no faces"
    return uv_limit_problem(obj)


def place_decal(context, p, new, letter_height=None):
    """Put a new decal from new on the faces under placement p. Returns (image, notes)."""
    obj = p.obj
    depsgraph = context.evaluated_depsgraph_get()
    seed = place.seed_face(obj, depsgraph, p.seed)
    faces = place.pick_faces(obj, p, seed)
    inv = obj.matrix_world.inverted_safe()
    m3 = obj.matrix_world.to_3x3()
    settings = {"placed": True, "place_center": inv @ p.center,
                "place_normal": (m3.transposed() @ p.normal).normalized(),
                "place_u": (m3.inverted_safe() @ p.u), "place_size": (p.width, p.height)}
    if p.clicked and new.kind == "TEXT":
        settings.update(size_mode="HEIGHT", letter_height=letter_height or new.letter_height)
    _prepare_slots(obj)
    img = new_decal(obj, new, faces, **settings)
    notes = []
    if not p.clicked and p.missed > 0.2 * (place.GRID ** 2 + 1):
        notes.append("part of the box is off the part or over a hole, so the decal is cut off "
                     "there")
    s = img.decal_press
    x0, y0, x1, y1 = s.canvas
    hw, hh, tol = s.width_mm / 2, s.height_mm / 2, 0.02
    past = x0 > tol - hw or x1 < hw - tol or y0 > tol - hh or y1 < hh - tol
    if notes:
        pass  # cut off for the reason above
    elif p.steep > 0 or past:
        notes.append(("it reaches past the surface facing its way (an edge, or a bend over 45°), "
                     "so it's cut off there"))
    if obj.data.users > 1:
        notes.append(f"the mesh is shared by {obj.data.users} objects, so it shows on all")
    if img.decal_press.off_faces:
        notes.append("it landed off its faces: try again a little further onto the part")
    return img, notes


class DECALPRESS_OT_place(bpy.types.Operator):
    """Place a new decal on a part without Edit Mode: click to place it at its letter height, \
or drag a box over the part for its size"""
    bl_idname = "decal_press.place"
    bl_label = "Place Decal"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and context.window is not None

    def invoke(self, context, event):
        new = context.scene.decal_press_new
        self.label = new.label if new.kind == "TEXT" and new.label != "NONE" else ""
        if self.label:
            prov = label_provider(self.label)
            if prov is None:
                known = _known(self.label)
                self.report({"WARNING"}, f"{known[1] if known else 'This'} labels need "
                            f"{known[3] if known else 'another add-on'}: install it first")
                return {"CANCELLED"}
            new.text = prov.sample_text(self.label, new.label_prefix)
        if new.kind == "IMAGE" and new.image is None:
            self.report({"WARNING"}, "Pick or open an image first")
            return {"CANCELLED"}
        if new.kind == "TEXT" and not new.text.strip():
            self.report({"WARNING"}, "Type the decal's text first")
            return {"CANCELLED"}
        self.turn = 0.0
        self.start = None  # window pixel where the button went down
        self.view = None  # (area, region) the box is drawn in
        self.dragging = False
        self.preview = None
        self.areas = set()
        self.mouse = (event.mouse_x, event.mouse_y)
        # From the toolbar tool, the press that started it is this event.
        self._from_tool = (event.type == "LEFTMOUSE" and event.value == "PRESS"
                           and context.area is not None and context.area.type == "VIEW_3D"
                           and context.region is not None and context.region.type == "WINDOW")
        if self._from_tool:
            self.view = _view_under(context, *self.mouse)
            self.start = self.mouse if self.view else None
        global _place_handles
        _place_draw.clear()
        _place_handles = (
            bpy.types.SpaceView3D.draw_handler_add(_draw_place_px, (), "WINDOW", "POST_PIXEL"),
            bpy.types.SpaceView3D.draw_handler_add(_draw_place_3d, (), "WINDOW", "POST_VIEW"))
        context.window.cursor_modal_set("CROSSHAIR")
        context.workspace.status_text_set(self._status)
        context.window_manager.modal_handler_add(self)
        self._update(context)
        return {"RUNNING_MODAL"}

    @staticmethod
    def _status(header, context):
        row = header.layout.row(align=True)
        for icon, text in (("MOUSE_LMB", "Place"), ("MOUSE_LMB_DRAG", "Draw Box"),
                           ("EVENT_R", "Rotate"), ("MOUSE_MMB_SCROLL", "Rotate (dragging)"),
                           ("EVENT_CTRL", ""), ("MOUSE_MMB_SCROLL", "Letter Height"),
                           ("EVENT_ESC", "Cancel")):
            row.label(text=text, icon=icon)
            if text:
                row.separator(factor=2.0)

    def _rect(self):
        area, region = self.view
        x0, y0 = self.start[0] - region.x, self.start[1] - region.y
        x1, y1 = self.mouse[0] - region.x, self.mouse[1] - region.y
        return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)

    def _placement(self, context):
        """The Placement for the box (dragging) or the cursor, or None."""
        view = self.view if self.start else _view_under(context, *self.mouse)
        if view is None:
            return None, None
        area, region = view
        rv3d = region.data
        scene, depsgraph = context.scene, context.evaluated_depsgraph_get()
        new = scene.decal_press_new
        if self.dragging:
            return place.place(scene, depsgraph, region, rv3d, self._rect(), self.turn), view
        x, y = (self.start or self.mouse)
        x, y = x - region.x, y - region.y
        return place.place(scene, depsgraph, region, rv3d, (x, y, x, y), self.turn,
                           size=_click_size(new)), view

    def _update(self, context):
        p, view = self._placement(context)
        self.preview = p
        _place_draw.clear()
        if view and self.dragging:
            _place_draw["rect"] = (view[1].as_pointer(), self._rect())
        new = context.scene.decal_press_new
        text = "Place Decal: click a part, or drag a box over it"
        if p is not None:
            w, h = (p.width, p.height) if p.clicked else _fill_size(new, p.width, p.height)
            shown = place.Placement(**{k: getattr(p, k) for k in place.Placement.__slots__})
            shown.width, shown.height = w, h
            try:
                outline = place.footprint_outline(p.obj, context.evaluated_depsgraph_get(), shown)
            except Exception:  # not a mesh, no faces: show the flat rectangle
                outline = shown.corners() + shown.corners()[:1]
            _place_draw["outline"] = outline
            top = shown.center + shown.v * (h / 2)
            _place_draw["up"] = [top, top + shown.v * min(w, h) * 0.25]
            turn = round(math.degrees(self.turn)) % 360
            size = (f"letters {new.letter_height:.1f} mm" if p.clicked and new.kind == "TEXT"
                    else f"{w:.1f} x {h:.1f} mm")
            text = f"Place Decal on {p.obj.name}: {size}" + (f", turned {turn}°" if turn else "")
        for area in self.areas:
            area.header_text_set(None)
        self.areas = set()
        if view:
            view[0].header_text_set(text)
            self.areas.add(view[0])
        for area in context.window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()

    def _end(self, context):
        global _place_handles
        for h in _place_handles or ():
            bpy.types.SpaceView3D.draw_handler_remove(h, "WINDOW")
        _place_handles = None
        _place_draw.clear()
        for area in self.areas:
            area.header_text_set(None)
        context.window.cursor_modal_restore()
        context.workspace.status_text_set(None)
        for area in context.window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()

    def _finish(self, context):
        self._update(context)
        p = self.preview
        new = context.scene.decal_press_new
        if p is None:
            self.report({"WARNING"}, "Nothing under the cursor: click or drag over a part")
            self.start, self.dragging = None, False
            return self._cancel(context) if self.from_tool else {"RUNNING_MODAL"}
        problem = placement_problem(p.obj, new)
        if problem and uv_limit_problem(p.obj) and object_decals(p.obj):
            # Stop and offer Flatten Decals; the popup needs the part active and Place ended.
            self.report({"WARNING"}, problem)
            self._end(context)
            for o in context.selected_objects:
                o.select_set(False)
            p.obj.select_set(True)
            context.view_layer.objects.active = p.obj
            _offer_flatten(context, [p.obj], problem)
            return {"CANCELLED"}
        if problem:
            self.report({"WARNING"}, problem)
            self.start, self.dragging = None, False
            return self._cancel(context) if self.from_tool else {"RUNNING_MODAL"}
        self._end(context)
        for o in context.selected_objects:
            o.select_set(False)
        p.obj.select_set(True)
        context.view_layer.objects.active = p.obj
        img, notes = place_decal(context, p, new)
        msg = f"Placed {img.name} on {p.obj.name}"
        if getattr(self, "label", ""):
            prov = label_provider(self.label)
            try:
                prov.attach(context, p.obj, img, self.label, new.label_prefix)
                info = prov.describe(p.obj) or {}
                msg = f"Placed a {self.label.lower()} label on {p.obj.name}"
                if info.get("copies", 1) > 1:
                    msg += f" and its {info['copies'] - 1} copies"
                notes = [n for n in notes if "shared by" not in n]
            except Exception as ex:  # noqa: BLE001  (the other add-on's problem: keep the decal)
                notes.append(f"the label could not be made: {ex}")
        self.report({"WARNING"} if notes else {"INFO"},
                    msg + (": " + "; ".join(notes) if notes else ""))
        return {"FINISHED"}

    def _cancel(self, context):
        self._end(context)
        return {"CANCELLED"}

    @property
    def from_tool(self):
        return bool(getattr(self, "_from_tool", False))

    def modal(self, context, event):
        t, value = event.type, event.value
        if t in {"MOUSEMOVE", "INBETWEEN_MOUSEMOVE"}:
            self.mouse = (event.mouse_x, event.mouse_y)
            if self.start and not self.dragging:
                limit = context.preferences.inputs.drag_threshold_mouse
                if max(abs(self.mouse[0] - self.start[0]),
                       abs(self.mouse[1] - self.start[1])) > limit:
                    self.dragging = True
            self._update(context)
            return {"RUNNING_MODAL"}
        if t in {"ESC", "RIGHTMOUSE"} and value == "PRESS":
            return self._cancel(context)
        if t == "LEFTMOUSE" and value == "PRESS":
            self.mouse = (event.mouse_x, event.mouse_y)
            self.view = _view_under(context, *self.mouse)
            if self.view is None:  # a click elsewhere in the window ends it
                self._end(context)
                self.report({"INFO"}, "Place Decal cancelled")
                return {"CANCELLED", "PASS_THROUGH"}
            self.start, self.dragging = self.mouse, False
            return {"RUNNING_MODAL"}
        if t == "LEFTMOUSE" and value == "RELEASE" and self.start:
            self.mouse = (event.mouse_x, event.mouse_y)
            return self._finish(context)
        if t in {"RET", "NUMPAD_ENTER"} and value == "PRESS":
            if not self.start:
                self.view = _view_under(context, *self.mouse)
                self.start = self.mouse if self.view else None
            return self._finish(context)
        if t == "R" and value == "PRESS":
            self.turn += -TURN_STEP if event.shift else TURN_STEP
            self._update(context)
            return {"RUNNING_MODAL"}
        if t in {"WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
            step = 1 if t == "WHEELUPMOUSE" else -1
            if self.dragging:
                self.turn += step * TURN_STEP
            elif event.ctrl:
                new = context.scene.decal_press_new
                new.letter_height = max(0.5, round(new.letter_height + 0.5 * step, 1))
            else:
                return {"PASS_THROUGH"}  # zoom
            self._update(context)
            return {"RUNNING_MODAL"}
        if t in {"NUMPAD_PLUS", "NUMPAD_MINUS", "EQUAL", "MINUS"} and value == "PRESS":
            new = context.scene.decal_press_new
            step = 1 if t in {"NUMPAD_PLUS", "EQUAL"} else -1
            new.letter_height = max(0.5, round(new.letter_height + 0.5 * step, 1))
            self._update(context)
            return {"RUNNING_MODAL"}
        if (t in {"MIDDLEMOUSE", "TRACKPADPAN", "TRACKPADZOOM", "MOUSEROTATE", "MOUSESMARTZOOM"}
                or t.startswith("NDOF") or t.startswith("NUMPAD_")):
            return {"PASS_THROUGH"}  # navigate while placing
        return {"RUNNING_MODAL"}


_place_handles = None


def _place_shader():
    return gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")


def _draw_place_3d():
    outline = _place_draw.get("outline")
    if not outline:
        return
    shader = _place_shader()
    vp = gpu.state.viewport_get()
    gpu.state.blend_set("ALPHA")
    gpu.state.depth_test_set("NONE")
    shader.bind()
    shader.uniform_float("viewportSize", (vp[2], vp[3]))
    for width, color in ((4.0, (0.0, 0.0, 0.0, 0.6)), (2.0, (1.0, 0.55, 0.1, 1.0))):
        shader.uniform_float("lineWidth", width)
        shader.uniform_float("color", color)
        batch_for_shader(shader, "LINE_STRIP", {"pos": outline}).draw(shader)
        up = _place_draw.get("up")
        if up:
            batch_for_shader(shader, "LINES", {"pos": up}).draw(shader)
    gpu.state.blend_set("NONE")


def _draw_place_px():
    rect = _place_draw.get("rect")
    region = bpy.context.region
    if not rect or region is None or region.as_pointer() != rect[0]:
        return
    x0, y0, x1, y1 = rect[1]
    # Dashed, like Blender's own box tools.
    pts = []
    for (ax, ay), (bx, by) in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)),
                               ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        n = max(1, int(math.hypot(bx - ax, by - ay) / 6))
        for i in range(0, n, 2):
            t0, t1 = i / n, min(1.0, (i + 1) / n)
            pts += [(ax + (bx - ax) * t0, ay + (by - ay) * t0, 0),
                    (ax + (bx - ax) * t1, ay + (by - ay) * t1, 0)]
    shader = _place_shader()
    gpu.state.blend_set("ALPHA")
    shader.bind()
    shader.uniform_float("viewportSize", (region.width, region.height))
    for width, color in ((3.0, (0.0, 0.0, 0.0, 0.5)), (1.0, (1.0, 1.0, 1.0, 1.0))):
        shader.uniform_float("lineWidth", width)
        shader.uniform_float("color", color)
        batch_for_shader(shader, "LINES", {"pos": pts}).draw(shader)
    gpu.state.blend_set("NONE")


class DECALPRESS_TL_place(bpy.types.WorkSpaceTool):
    bl_space_type = "VIEW_3D"
    bl_context_mode = "OBJECT"
    bl_idname = "decal_press.place_tool"
    bl_label = "Place Decal"
    bl_description = ("Click on a part to place a decal at its letter height, "
                      "or drag a box over the part for its size")
    bl_icon = "ops.gpencil.primitive_box"
    bl_widget = None
    bl_keymap = (("decal_press.place", {"type": "LEFTMOUSE", "value": "PRESS"},
                  {"properties": []}),)

    def draw_settings(context, layout, tool):
        new = context.scene.decal_press_new
        layout.prop(new, "kind", expand=True)
        if new.kind == "TEXT":
            layout.prop(new, "text", text="")
            layout.prop(new, "letter_height")
        else:
            layout.template_ID(new, "image", open="image.open")


class _DecalOperator:
    bl_options = {"REGISTER", "UNDO"}
    image: StringProperty()

    def decal(self, context):
        img = bpy.data.images.get(self.image)
        return img if img and img.decal_press.is_decal else None


class DECALPRESS_OT_rotate(_DecalOperator, bpy.types.Operator):
    """Fit the decal along the other side of its faces"""
    bl_idname = "decal_press.rotate"
    bl_label = "Other Side"

    def execute(self, context):
        img = self.decal(context)
        if img is None:
            return {"CANCELLED"}
        img.decal_press.rotation = (img.decal_press.rotation + 1) % 4
        refit(img)
        if refit_problems:
            self.report({"WARNING"}, "; ".join(refit_problems))
        return {"FINISHED"}


class DECALPRESS_OT_select(_DecalOperator, bpy.types.Operator):
    """Select the faces this decal is on, in Edit Mode"""
    bl_idname = "decal_press.select"
    bl_label = "Select Faces"

    def execute(self, context):
        img = self.decal(context)
        obj = context.active_object
        if img is None or obj is None or obj.type != "MESH":
            return {"CANCELLED"}
        slots = {i for i, slot in enumerate(obj.material_slots)
                 if slot.material and any(n.image == img for n in decal_nodes(slot.material))}
        if obj.mode != "EDIT":
            bpy.ops.object.mode_set(mode="EDIT")
        context.tool_settings.mesh_select_mode = (False, False, True)
        bm = bmesh.from_edit_mesh(obj.data)
        for f in bm.faces:
            f.select_set(f.material_index in slots)
        bm.select_flush_mode()
        bmesh.update_edit_mesh(obj.data)
        return {"FINISHED"}


class DECALPRESS_OT_refit(_DecalOperator, bpy.types.Operator):
    """Find the decal's place on its faces again, after editing them"""
    bl_idname = "decal_press.refit"
    bl_label = "Refit"
    release: BoolProperty(options={"SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        if properties.release:
            return ("Forget where the decal was placed and fit it into its faces' clear area, "
                    "like a decal added to selected faces")
        return None

    def execute(self, context):
        img = self.decal(context)
        if img is None:
            return {"CANCELLED"}
        if self.release:
            s = img.decal_press
            s.placed = False
            s.offset, s.angle, s.scale = (0.0, 0.0), 0.0, 1.0
        refit(img)
        if refit_problems:
            self.report({"WARNING"}, "; ".join(refit_problems))
        return {"FINISHED"}


class DECALPRESS_OT_remove(_DecalOperator, bpy.types.Operator):
    """Remove the decal. Faces go back to their original material where there is one"""
    bl_idname = "decal_press.remove"
    bl_label = "Remove Decal"

    def execute(self, context):
        img = self.decal(context)
        if img is None:
            return {"CANCELLED"}
        s = img.decal_press
        objects = decal_objects(img)
        for mat in decal_materials(img):
            base = mat.get(BASE_KEY)
            base = base if isinstance(base, bpy.types.Material) else None
            if remove_from_material(mat, img):
                # Nothing left on these faces: give them back their own material.
                for obj in objects:
                    for i, slot in enumerate(obj.material_slots):
                        if slot.material == mat:
                            _move_faces(obj, i, _slot_index(obj, base))
            else:
                mat.name = "+".join([_base_name(mat)] + [n.image.name for n in decal_nodes(mat)])
        for obj in objects:
            _drop_unused_decal_slots(obj)
            uv = obj.data.uv_layers.get(s.uv_map)
            if (uv and re.fullmatch(r"UVMap Layer \d+", uv.name)
                    and uv.name not in _uv_maps_in_use(obj)):
                obj.data.uv_layers.remove(uv)
        for mat in decal_materials(img):
            if mat.users == 0:
                bpy.data.materials.remove(mat)
        s.is_decal = False  # out of the objects' 3MF metadata even if the image stays
        for obj in objects:
            _restore_empty_slots(obj)
        sync_metadata(objects)
        if img.users == 0:
            bpy.data.images.remove(img)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Replace Material decals from 0.9.0 and earlier (DECISIONS D-021)
#
# Until 0.9.0 a decal could replace its faces' material with an opaque one
# (the image drawn on a background color, read through the active UV map).
# The mode is gone; such decals become ordinary layered decals when a file is
# opened (or a 3MF imported): their faces get back a layered copy of the material
# they had, the decal gets its own UV map, and the background color goes.

LEGACY_REPLACE = 1  # what the old "mode" setting stored for Replace Material


def legacy_replace_decals():
    """Decal images in the file that are still Replace Material decals."""
    return [i for i in bpy.data.images if not i.library and i.decal_press.is_decal
            and i.decal_press.get("mode") == LEGACY_REPLACE]


def convert_replace(img):
    """Turn Replace Material decal img into a layered decal. Returns True when done."""
    s = img.decal_press
    objects = decal_objects(img)
    if any(o.library or o.data.library for o in objects):
        return False
    old_uv = s.uv_map
    used = set()
    for obj in objects:
        used |= _uv_maps_in_use(obj)
    k = 1
    while f"UVMap Layer {k}" in used:
        k += 1
    uv_map = f"UVMap Layer {k}"
    if any(uv_map not in o.data.uv_layers and len(o.data.uv_layers) >= UV_MAP_LIMIT
           for o in objects):
        uv_map = old_uv  # no room for another UV map: keep reading the old one
    for obj in objects:
        if uv_map != old_uv:
            _copy_uv_map(obj, old_uv, uv_map)
        _prepare_slots(obj)  # empty slots get White, as for a new decal
    copies = {}
    for mat in decal_materials(img):
        base = mat.get(BASE_KEY)
        base = base if isinstance(base, bpy.types.Material) else white_material()
        if base not in copies:
            copies[base] = layered_copy(base, img, uv_map)
        for obj in objects:
            for i, slot in enumerate(obj.material_slots):
                if slot.material == mat:
                    _move_faces(obj, i, _slot_index(obj, copies[base]))
    for obj in objects:
        _drop_unused_decal_slots(obj)  # also removes the Replace materials, now unused
    for key in ("mode", "background_color"):
        if key in s:
            del s[key]
    s.uv_map = uv_map
    update_decal(img)  # redrawn without its background
    return True


def _copy_uv_map(obj, src, dst):
    """Copy obj's UV map src (or the active one) to a new UV map dst."""
    me = obj.data
    if obj.mode == "EDIT":
        bm = bmesh.from_edit_mesh(me)
        a = bm.loops.layers.uv.get(src) or bm.loops.layers.uv.active
        b = bm.loops.layers.uv.get(dst) or bm.loops.layers.uv.new(dst)
        if a is not None:
            for f in bm.faces:
                for loop in f.loops:
                    loop[b].uv = loop[a].uv
        bmesh.update_edit_mesh(me)
        return
    layer = me.uv_layers.get(src) or me.uv_layers.active
    data = np.zeros(len(me.loops) * 2, dtype=np.float32)
    if layer is not None:
        me.attributes[layer.name].data.foreach_get("vector", data)
    if dst not in me.uv_layers:
        me.uv_layers.new(name=dst, do_init=False)
    me.attributes[dst].data.foreach_set("vector", data)
    me.update()


def convert_legacy_decals():
    """Convert every Replace Material decal in the file. Returns how many."""
    done = 0
    for img in legacy_replace_decals():
        try:
            done += convert_replace(img)
        except Exception as e:  # never break opening a file over an old decal
            print(f"Decal Press: couldn't convert Replace Material decal {img.name}: {e}")
    if done:
        print(f"Decal Press: {done} Replace Material decal(s) from an older version are "
              "now layered decals")
    return done


def layered_parts(objects):
    """The mesh objects among objects that show a decal layer (not flattened yet)."""
    return [o for o in objects if o.type == "MESH" and object_decals(o)]


class DECALPRESS_OT_flatten(bpy.types.Operator):
    """Bake the decals of the selected objects into one texture, UV map and material per part, \
in the scene, for older programs that show only one layer of a 3MF. The 3MF exporter already \
does this by default (Layered Textures: Flatten); use this with another exporter or to check the \
result. Undo brings the decals back"""
    bl_idname = "decal_press.flatten"
    bl_label = "Flatten Decals"
    bl_options = {"REGISTER", "UNDO"}
    only: StringProperty(options={"HIDDEN", "SKIP_SAVE"},
                         description="Flatten only these objects (names, one per line)")

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == "MESH" and bool(object_decals(obj))

    def execute(self, context):
        objects, meshes = [], set()
        candidates = [context.active_object] + list(context.selected_objects)
        if self.only:
            candidates = [bpy.data.objects.get(n) for n in self.only.split("\n")]
        for obj in candidates:
            if obj and obj.type == "MESH" and object_decals(obj) and obj.data not in meshes:
                objects.append(obj)
                meshes.add(obj.data)
        editing = context.mode == "EDIT_MESH"
        if editing:
            bpy.ops.object.mode_set(mode="OBJECT")
        done, problems = [], []
        for obj in objects:
            try:
                result = flatten.flatten_object(obj)
            except flatten.FlattenError as err:
                problems.append(f"{obj.name}: {err}")
                continue
            for mat in result.old_materials:
                if mat.users == 0 and (MADE_KEY in mat or BASE_KEY in mat or WHITE_KEY in mat):
                    bpy.data.materials.remove(mat)
            _batches.pop(obj.name, None)
            sync_metadata([o for o in bpy.data.objects if o.data == obj.data])
            problems += [f"{obj.name}: {w}" for w in result.warnings]
            done.append(result)
        if editing:
            bpy.ops.object.mode_set(mode="EDIT")
        if not done:
            self.report({"WARNING"}, "; ".join(problems) or "Nothing to flatten")
            return {"CANCELLED"}
        w, h = done[0].image.size
        what = (f"{done[0].image.name} ({w} x {h} px)" if len(done) == 1
                else f"{len(done)} parts, one texture each")
        self.report({"WARNING"} if problems else {"INFO"},
                    "; ".join([f"Flattened {what}"] + problems))
        return {"FINISHED"}


HELP_URL = ("https://github.com/calvin-young/blender-decal-press/blob/main/README.md"
            "#when-to-flatten")


class DECALPRESS_OT_get_labels(bpy.types.Operator):
    """Open the page of the add-on that makes this kind of label, to download and install it"""
    bl_idname = "decal_press.get_label_addon"
    bl_label = "Get Add-on"

    url: StringProperty()

    def execute(self, context):
        bpy.ops.wm.url_open(url=self.url)
        return {"FINISHED"}


class DECALPRESS_OT_remove_label(bpy.types.Operator):
    """Take this label off the part and all its copies"""
    bl_idname = "decal_press.remove_label"
    bl_label = "Remove Label"
    bl_options = {"REGISTER", "UNDO"}

    provider: StringProperty()

    def execute(self, context):
        prov = label_providers().get(self.provider)
        obj = context.active_object
        if prov is None or obj is None:
            return {"CANCELLED"}
        prov.remove(context, obj)
        return {"FINISHED"}


def _draw_labels(layout, obj):
    """Labels other add-ons keep on obj, listed with the decals."""
    for name, prov in label_providers().items():
        try:
            info = prov.describe(obj)
        except Exception:  # noqa: BLE001
            info = None
        if not info:
            continue
        box = layout.box()
        row = box.row()
        row.label(text=f"{info.get('kind', 'Label')}: {info.get('text', '')}", icon="EMPTY_AXIS")
        row.operator(DECALPRESS_OT_remove_label.bl_idname, text="", icon="X",
                     emboss=False).provider = name
        n = info.get("copies", 1)
        box.label(text=(f"On {n} copies, " if n > 1 else "") + f"kept up to date by "
                       f"{getattr(prov, 'title', name)}", icon="INFO")


class DECALPRESS_OT_help(bpy.types.Operator):
    """When decals need flattening, and when they don't: opens the Decal Press guide on GitHub"""
    bl_idname = "decal_press.help"
    bl_label = "When to Flatten"

    def execute(self, context):
        bpy.ops.wm.url_open(url=HELP_URL)
        return {"FINISHED"}


def _file_stem(name, taken):
    """A file name for name's image: letters, digits, - and _ only (some OBJ readers stop at a
    space), unique among taken."""
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "part"
    out, n = stem, 1
    while out.lower() in taken:
        n += 1
        out = f"{stem}_{n}"
    taken.add(out.lower())
    return out


class _FlattenedCopies:
    """For the length of a with-block, each object shows a flattened copy of its mesh, with
    the image saved as a PNG in folder; afterwards the scene is exactly as it was (the same
    swap as blender-3mf-io's 3MF export, layer_flattening.py). .done counts the flattened
    meshes, .problems lists the objects left as they are, .warnings Flatten's notes."""

    def __init__(self, objects, folder):
        self.objects, self.folder = objects, folder
        self.done, self.problems, self.warnings = 0, [], []
        self._swaps, self._made = [], []  # (obj, mesh, linked slots); (copy, name, mesh, result)

    def __enter__(self):
        copies, taken = {}, set()
        for obj in self.objects:
            original = obj.data
            linked = [(i, s.material) for i, s in enumerate(obj.material_slots) if s.link == "OBJECT"]
            if original in copies:
                copy = copies[original]
                self._swaps.append((obj, original, linked))
                obj.data = copy
                for slot in obj.material_slots:
                    if slot.link == "OBJECT":
                        slot.material = copy.materials[0] if copy.materials else None
                continue
            copy = original.copy()
            name = original.name
            self._swaps.append((obj, original, linked))
            obj.data = copy
            try:
                result = flatten.flatten_object(obj, name=f"{obj.name} Flattened")
            except flatten.FlattenError as err:
                obj.data = original
                self._swaps.pop()
                bpy.data.meshes.remove(copy)
                self.problems.append(f"{obj.name}: {err}")
                continue
            original.name = name + " (layers)"
            copy.name = name
            self._made.append((copy, name, original, result))
            copies[original] = copy
            img = result.image
            path = os.path.join(self.folder, _file_stem(obj.name, taken) + ".png")
            img.filepath_raw = path
            img.file_format = "PNG"
            img.save(filepath=path)
            img.unpack(method="REMOVE")  # a file now, which the OBJ exporter writes
            self.warnings += [f"{obj.name}: {w}" for w in result.warnings]
            self.done += 1
        return self

    def __exit__(self, *exc):
        for obj, original, linked in reversed(self._swaps):
            obj.data = original
            for index, material in linked:
                obj.material_slots[index].material = material
        for copy, name, original, result in self._made:
            bpy.data.meshes.remove(copy)
            original.name = name
            if result.material.users == 0:
                bpy.data.materials.remove(result.material)
            if result.image.users == 0:
                bpy.data.images.remove(result.image)
        return False


_AXES = [(a, n, "") for a, n in (("X", "X"), ("Y", "Y"), ("Z", "Z"), ("NEGATIVE_X", "-X"),
                                 ("NEGATIVE_Y", "-Y"), ("NEGATIVE_Z", "-Z"))]


class DECALPRESS_OT_export_obj(bpy.types.Operator, ExportHelper):
    """Export Wavefront OBJ with the decals baked into one texture per part, saved next to the \
file. Blender's own OBJ export leaves decals out. The scene isn't changed"""
    bl_idname = "decal_press.export_obj"
    bl_label = "Export OBJ"
    filename_ext = ".obj"
    filter_glob: StringProperty(default="*.obj", options={"HIDDEN"})
    # The OBJ exporter's own names and defaults; everything else stays at its default, with
    # materials, UVs and normals on and Path Mode: Copy.
    export_selected_objects: BoolProperty(
        name="Selected Only", default=False, description="Export only the selected objects")
    global_scale: FloatProperty(name="Scale", default=1.0, min=0.0001, max=10000.0,
                                description="Value by which to enlarge or shrink the objects")
    forward_axis: EnumProperty(name="Forward Axis", items=_AXES, default="NEGATIVE_Z")
    up_axis: EnumProperty(name="Up Axis", items=_AXES, default="Y")
    apply_modifiers: BoolProperty(name="Apply Modifiers", default=True,
                                  description="Apply modifiers to the exported meshes")
    export_triangulated_mesh: BoolProperty(
        name="Triangulated Mesh", default=False,
        description="All ngons with four or more vertices are triangulated")

    @classmethod
    def poll(cls, context):
        return context.mode in {"OBJECT", "EDIT_MESH"}

    def _objects(self, context):
        pool = context.selected_objects if self.export_selected_objects else context.view_layer.objects
        return [o for o in pool if o.type == "MESH" and object_decals(o)]

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        n = len(self._objects(context))
        col = layout.column(align=True)
        col.label(text=f"Decals on {n} part{'' if n == 1 else 's'} are baked" if n
                  else "No decals to bake", icon="INFO")
        col.label(text="into textures next to the file" if n else "", icon="BLANK1")
        header, body = layout.panel("DECALPRESS_obj_include", default_closed=False)
        header.label(text="Include")
        if body:
            body.column(heading="Limit to").prop(self, "export_selected_objects",
                                                 text="Selected Only")
        header, body = layout.panel("DECALPRESS_obj_transform", default_closed=False)
        header.label(text="Transform")
        if body:
            body.prop(self, "global_scale")
            body.prop(self, "forward_axis")
            body.prop(self, "up_axis")
        header, body = layout.panel("DECALPRESS_obj_geometry", default_closed=False)
        header.label(text="Geometry")
        if body:
            body.prop(self, "apply_modifiers")
            body.prop(self, "export_triangulated_mesh")

    def execute(self, context):
        if self.forward_axis[-1] == self.up_axis[-1]:
            self.report({"ERROR"}, "Forward and Up can't be the same axis")
            return {"CANCELLED"}
        editing = context.mode == "EDIT_MESH"
        if editing:
            bpy.ops.object.mode_set(mode="OBJECT")
        try:
            with tempfile.TemporaryDirectory(prefix="decal_press_obj_") as folder:
                with _FlattenedCopies(self._objects(context), folder) as flat:
                    result = bpy.ops.wm.obj_export(
                        filepath=self.filepath, check_existing=False,
                        export_selected_objects=self.export_selected_objects,
                        global_scale=self.global_scale, forward_axis=self.forward_axis,
                        up_axis=self.up_axis, apply_modifiers=self.apply_modifiers,
                        export_triangulated_mesh=self.export_triangulated_mesh,
                        export_uv=True, export_normals=True, export_materials=True,
                        path_mode="COPY")
        finally:
            if editing:
                bpy.ops.object.mode_set(mode="EDIT")
        if "FINISHED" not in result:
            return {"CANCELLED"}
        name = os.path.basename(self.filepath)
        msg = (f"Exported {name} with decals baked on {flat.done} part"
               f"{'' if flat.done == 1 else 's'}" if flat.done else f"Exported {name}")
        notes = [f"decals left out on {p}" for p in flat.problems] + flat.warnings
        self.report({"WARNING"} if notes else {"INFO"}, "; ".join([msg] + notes))
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Solid shading: draw the decals over their faces, as they will print

SHAPE_MODIFIERS = {"SUBSURF", "MULTIRES", "DISPLACE", "SMOOTH", "LAPLACIANSMOOTH",
                   "CORRECTIVE_SMOOTH", "SHRINKWRAP", "SIMPLE_DEFORM", "CAST", "WAVE",
                   "REMESH", "SOLIDIFY"}
_shader = None
_batches = {}  # object name -> [(image, batch)]
_draw_handle = None


def _overlay_shader():
    global _shader
    if _shader is None:
        iface = gpu.types.GPUStageInterfaceInfo("decal_press_iface")
        iface.smooth("VEC2", "uvInterp")
        info = gpu.types.GPUShaderCreateInfo()
        info.push_constant("MAT4", "viewProjection")
        info.push_constant("MAT4", "objectMatrix")
        info.sampler(0, "FLOAT_2D", "image")
        info.vertex_in(0, "VEC3", "pos")
        info.vertex_in(1, "VEC2", "uv")
        info.vertex_out(iface)
        info.fragment_out(0, "VEC4", "fragColor")
        # Pulled a little toward the viewer so it wins against its own face.
        info.vertex_source(
            "void main() {"
            "  uvInterp = uv;"
            "  gl_Position = viewProjection * objectMatrix * vec4(pos, 1.0);"
            "  gl_Position.z -= 0.00005 * gl_Position.w;"
            "}")
        # Layer decals clip outside the image (extension CLIP), as they print.
        info.fragment_source(
            "void main() {"
            "  if (any(lessThan(uvInterp, vec2(0.0))) || any(greaterThan(uvInterp, vec2(1.0))))"
            "    discard;"
            "  vec4 c = texture(image, uvInterp);"
            "  if (c.a < 0.004) discard;"
            "  fragColor = c;"
            "}")
        _shader = gpu.shader.create_from_info(info)
    return _shader


def _object_batches(obj, depsgraph):
    if obj.name in _batches:
        return _batches[obj.name]
    out = []
    decals = object_decals(obj)
    if decals:
        ev = obj.evaluated_get(depsgraph)
        me = ev.to_mesh()
        try:
            me.calc_loop_triangles()
            n = len(me.loop_triangles)
            tri_loops = np.empty(n * 3, dtype=np.int32)
            me.loop_triangles.foreach_get("loops", tri_loops)
            tri_mat = np.empty(n, dtype=np.int32)
            me.loop_triangles.foreach_get("material_index", tri_mat)
            loop_vert = np.empty(len(me.loops), dtype=np.int32)
            me.loops.foreach_get("vertex_index", loop_vert)
            co = np.empty(len(me.vertices) * 3, dtype=np.float32)
            me.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
            for img in decals:
                layer = me.uv_layers.get(img.decal_press.uv_map)
                slots = [i for i, slot in enumerate(obj.material_slots)
                         if slot.material and any(nd.image == img
                                                  for nd in decal_nodes(slot.material))]
                if layer is None or not slots:
                    continue
                loops = tri_loops.reshape(-1, 3)[np.isin(tri_mat, slots)].ravel()
                if not len(loops):
                    continue
                uv = np.empty(len(me.loops) * 2, dtype=np.float32)
                layer.data.foreach_get("uv", uv)
                out.append((img, batch_for_shader(
                    _overlay_shader(), "TRIS",
                    {"pos": co[loop_vert[loops]], "uv": uv.reshape(-1, 2)[loops]})))
        finally:
            ev.to_mesh_clear()
    _batches[obj.name] = out
    return out


def _draw_solid():
    context = bpy.context
    space = context.space_data
    scene = context.scene
    if (space is None or space.shading.type != "SOLID"
            or not getattr(scene, "decal_press_show_solid", True)
            or not space.overlay.show_overlays):
        return
    depsgraph = context.evaluated_depsgraph_get()
    shader = _overlay_shader()
    vp = context.region_data.perspective_matrix
    gpu.state.depth_test_set("LESS_EQUAL")
    gpu.state.depth_mask_set(False)
    gpu.state.blend_set("ALPHA")
    try:
        for obj in context.visible_objects:
            if obj.type != "MESH":
                continue
            for img, batch in _object_batches(obj, depsgraph):
                shader.bind()
                shader.uniform_float("viewProjection", vp)
                shader.uniform_float("objectMatrix", obj.matrix_world)
                shader.uniform_sampler("image", gpu.texture.from_image(img))
                batch.draw(shader)
    finally:
        gpu.state.blend_set("NONE")
        gpu.state.depth_test_set("NONE")


@persistent
def _on_depsgraph(scene, depsgraph):
    if depsgraph.id_type_updated("OBJECT"):
        for update in depsgraph.updates:
            obj = update.id.original if isinstance(update.id, bpy.types.Object) else None
            entry = obj.get(META_NAME) if obj is not None and obj.type == "MESH" else None
            if entry is not None and (obj.session_uid, str(
                    entry.get("value") if hasattr(entry, "get") else entry)) not in _adopt_seen:
                _queue_adoption()
                break
    for update in depsgraph.updates:
        if isinstance(update.id, bpy.types.Object):
            if update.is_updated_geometry or update.is_updated_shading:
                _batches.pop(update.id.name, None)
        elif isinstance(update.id, (bpy.types.Mesh, bpy.types.Material, bpy.types.Image)):
            _batches.clear()
            return


@persistent
def _on_load(*_):
    # Opening a file frees the fonts loaded with blf.load: their ids are stale.
    _font_ids.clear()
    _ink_boxes.clear()
    _coverage.clear()
    _batches.clear()
    _drawn.clear()
    _drawn_at.clear()
    _hashes.clear()
    unmatched.clear()
    _adopt_seen.clear()
    font_warnings.clear()
    convert_legacy_decals()


@persistent
def _on_save(*_):
    """Pack decals drawn since the last save, so the .blend carries them."""
    for img in bpy.data.images:
        if img.decal_press.is_decal and (img.is_dirty or not img.packed_file):
            img.pack()
        src = img.decal_press.source if img.decal_press.is_decal else None
        if src and not src.packed_file and (src.source == "GENERATED" or src.is_dirty):
            src.pack()  # an image made or painted in Blender would be lost on reload


@persistent
def _on_undo(*_):
    """Undo brings back a decal's settings but not its pixels: redraw what changed."""
    convert_legacy_decals()  # in case undo went back past the conversion on opening
    for img in bpy.data.images:
        s = img.decal_press
        uid = img.session_uid
        if s.is_decal and (_drawn.get(uid, _drawn_with(s)) != _drawn_with(s)
                           or _drawn_at.get(uid, img.as_pointer()) != img.as_pointer()):
            update_decal(img)
    _batches.clear()


def _convert_timer():
    try:
        convert_legacy_decals()
    except Exception as e:
        print(f"Decal Press: {e}")
    return None


def _free_gpu():
    # GPU batches still held when Blender quits show up as unfreed memory.
    global _shader
    _batches.clear()
    _shader = None


atexit.register(_free_gpu)


def _draw_overlay_toggle(self, context):
    self.layout.prop(context.scene, "decal_press_show_solid")


# ---------------------------------------------------------------------------
# UI

def _draw_decal(layout, img, on_face=False):
    s = img.decal_press
    box = layout.box()
    row = box.row(align=True)
    row.prop(s, "show_expanded", text="", emboss=False,
             icon="DISCLOSURE_TRI_DOWN" if s.show_expanded else "DISCLOSURE_TRI_RIGHT")
    if s.kind == "TEXT":
        row.prop(s, "text", text="", icon="FONT_DATA")
    else:
        row.label(text=img.name, icon="IMAGE_DATA")
    row.operator(DECALPRESS_OT_select.bl_idname, text="", icon="RESTRICT_SELECT_OFF",
                 emboss=False).image = img.name
    row.operator(DECALPRESS_OT_remove.bl_idname, text="", icon="X", emboss=False).image = img.name
    if not s.show_expanded:
        return
    col = box.column(align=True)
    col.use_property_split = True
    col.use_property_decorate = False
    if s.kind == "TEXT":
        col.prop(s, "text_color")
        prefs = _prefs()
        default = os.path.basename(prefs.default_font) if prefs and prefs.default_font else ""
        try:
            col.prop(s, "font_path", placeholder=default or "Nunito ExtraBold (bundled)")
        except TypeError:  # no placeholders before Blender 5.x (untested there)
            col.prop(s, "font_path")
        warning = font_warnings.get(img.as_pointer())
        if warning:
            col.label(text=warning, icon="ERROR")
    else:
        col.template_ID(s, "source", open="image.open")
        col.prop(s, "use_key")
        sub = col.column(align=True)
        sub.active = s.use_key
        sub.prop(s, "key_color")
        sub.prop(s, "key_tolerance")
        sub.prop(s, "key_softness")
    col.prop(s, "margin")

    col.separator()
    row = col.row(align=True)
    if s.placed:
        row.operator(DECALPRESS_OT_rotate.bl_idname, icon="FILE_REFRESH").image = img.name
        op = row.operator(DECALPRESS_OT_refit.bl_idname, text="Fit to Faces", icon="UV")
        op.image, op.release = img.name, True
    else:
        col.prop(s, "fit")
        row = col.row(align=True)
        row.operator(DECALPRESS_OT_rotate.bl_idname, icon="FILE_REFRESH").image = img.name
        row.operator(DECALPRESS_OT_refit.bl_idname, icon="UV").image = img.name
    col.separator()
    if s.kind == "TEXT":
        col.row().prop(s, "size_mode", expand=True)
    if s.kind == "TEXT" and s.size_mode == "HEIGHT":
        col.prop(s, "letter_height")
    else:
        col.prop(s, "scale")
    col.prop(s, "offset")
    col.prop(s, "angle")

    info = box.column(align=True)
    canvas = _canvas(s)
    ppm = img.size[0] / (canvas[2] - canvas[0]) if canvas else img.size[0] / max(s.width_mm, 1e-6)
    if s.kind == "TEXT" and s.letter_mm > 0:
        info.label(text=f"Letters {s.letter_mm:.1f} mm tall, decal "
                        f"{s.width_mm:.1f} x {s.height_mm:.1f} mm")
        if ppm < SOFT_PIXELS_PER_MM:
            info.label(text=f"{ppm:.1f} px per mm: select fewer faces for sharper text",
                       icon="ERROR")
        if s.letter_mm < LEGIBLE_MM:
            info.label(text=f"Letters under {LEGIBLE_MM:g} mm may not print legibly",
                       icon="ERROR")
    else:
        w, h = img.size
        info.label(text=f"{s.width_mm:.1f} x {s.height_mm:.1f} mm, {w} x {h} px")
        if s.kind == "IMAGE" and ppm < SOFT_PIXELS_PER_MM:
            info.label(text=f"{ppm:.1f} px per mm: may print soft (the printer resolves "
                            f"about 24)", icon="ERROR")
    if s.off_faces:
        info.label(text="Moved off its faces: it won't show. Reset Offset", icon="ERROR")
    u0, v0, u1, v1 = s.fit_rect
    if s.width_mm > (u1 - u0) * 1.01 + 1e-6 or s.height_mm > (v1 - v0) * 1.01 + 1e-6:
        info.label(text="Bigger than the faces' clear area: may be cut off", icon="INFO")


def _draw_other_programs(layout):
    """Flatten Decals and Export OBJ, with when they're needed and a link to the guide."""
    header, body = layout.panel("decal_press_other_programs", default_closed=False)
    header.label(text="Older Programs and OBJ")
    header.operator(DECALPRESS_OT_help.bl_idname, text="", icon="HELP", emboss=False)
    if not body:
        return
    col = body.column(align=True)
    col.label(text="Not needed to keep working in Blender,", icon="INFO")
    col.label(text="or for programs that read layered 3MF", icon="BLANK1")
    row = body.row(align=True)
    row.operator(DECALPRESS_OT_flatten.bl_idname, text="Flatten Decals", icon="TEXTURE")
    row.operator(DECALPRESS_OT_export_obj.bl_idname, text="Export OBJ…", icon="EXPORT")


def _draw_uv_room(layout, obj):
    """A note when obj's mesh nears Blender's limit of UV maps, one per decal (#23)."""
    left = uv_maps_left(obj)
    if left > 1:
        return
    box = layout.box().column(align=True)
    if left == 1:
        box.label(text=f"1 decal left before Blender's limit of {UV_MAP_LIMIT} UV maps",
                  icon="INFO")
    else:
        box.label(text=f"Blender's limit of {UV_MAP_LIMIT} UV maps reached: "
                       "each decal needs one", icon="ERROR")
    if object_decals(obj):
        box.label(text="Flatten Decals frees them", icon="BLANK1")
        if left == 0:
            box.operator(DECALPRESS_OT_flatten.bl_idname, icon="TEXTURE").only = obj.name
    else:
        box.label(text="Remove a UV map from the part to add one", icon="BLANK1")


class _DecalPanel:
    bl_label = "Decal Press"

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == "MESH"

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        decals = object_decals(obj)
        _draw_labels(layout, obj)
        under = set(active_decals(context)) if context.mode == "EDIT_MESH" else set()
        for img in sorted(decals, key=lambda i: i not in under):
            _draw_decal(layout, img, img in under)
        if decals:
            if obj.data.users > 1:
                layout.label(text=f"This mesh is shared by {obj.data.users} objects: "
                                  "the decals show on all of them", icon="INFO")
            if any(m.type in SHAPE_MODIFIERS and m.show_viewport for m in obj.modifiers):
                layout.label(text="Modifiers move the surface under the decals: "
                                  "apply them for exact placement", icon="INFO")
            _draw_other_programs(layout)
        flat = flattened_on_export.get(obj.session_uid)
        if flat and not decals:
            layout.label(text=f"{flat} decal(s) were flattened when this file was exported",
                         icon="INFO")
        missing = unmatched.get(obj.session_uid)
        if missing:
            layout.label(text=f"{len(missing)} decal(s) from the 3MF file not found: "
                              "they stay plain textures", icon="INFO")

        editing = context.mode == "EDIT_MESH"
        if not editing and context.mode != "OBJECT":
            return
        new = context.scene.decal_press_new
        col = layout.column()
        col.label(text="New Decal on Selected Faces" if editing else "New Decal")
        col.row().prop(new, "kind", expand=True)
        label = new.label if new.kind == "TEXT" and not editing else "NONE"
        if new.kind == "TEXT" and not editing:
            col.prop(new, "label", text="")
        if label != "NONE":
            prov = label_provider(label)
            if prov is None:
                known = _known(label)
                box = col.box()
                box.label(text=f"{known[1] if known else 'These'} labels come from "
                               f"{known[3] if known else 'another add-on'}", icon="INFO")
                if known:
                    box.operator(DECALPRESS_OT_get_labels.bl_idname, text=f"Get {known[3]}",
                                 icon="URL").url = known[4]
                return
            col.prop(new, "label_prefix")
        elif new.kind == "TEXT":
            col.prop(new, "text", text="")
        else:
            col.template_ID(new, "image", open="image.open")
        _draw_uv_room(col, obj)
        if editing:
            col.operator(DECALPRESS_OT_add.bl_idname, icon="ADD")
        else:
            if new.kind == "TEXT":
                col.prop(new, "letter_height", text="Letter Height (click)")
            col.operator(DECALPRESS_OT_place.bl_idname, icon="RESTRICT_SELECT_OFF")
            col.label(text="Click a part, or drag a box over it", icon="MOUSE_LMB_DRAG")
            col.label(text="Or select faces in Edit Mode", icon="EDITMODE_HLT")


class DECALPRESS_PT_material(_DecalPanel, bpy.types.Panel):
    """Under the material slots, for EEVEE and Workbench"""
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"
    bl_parent_id = "EEVEE_MATERIAL_PT_context_material"


class DECALPRESS_PT_material_cycles(_DecalPanel, bpy.types.Panel):
    """Under the material slots, for Cycles"""
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"
    bl_parent_id = "CYCLES_PT_context_material"


class DECALPRESS_PT_sidebar(_DecalPanel, bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Decal"


# The exporters whose file dialog gets a note: operator idname -> its "selection only" property.
EXPORTERS = {"EXPORT_MESH_OT_threemf": "use_selection", "WM_OT_obj_export": "export_selected_objects",
             "WM_OT_stl_export": "export_selected_objects"}


def _unsaved_images(objects):
    """Images in the objects' materials that only live in the .blend (packed or never saved)."""
    out = set()
    for obj in objects:
        for slot in getattr(obj, "material_slots", ()):
            tree = slot.material.node_tree if slot.material else None
            for n in tree.nodes if tree else ():
                if n.type == "TEX_IMAGE" and n.image and (n.image.packed_file or not n.image.filepath):
                    out.add(n.image)
    return out


class DECALPRESS_PT_export_hint(bpy.types.Panel):
    """A note in the 3MF, OBJ and STL export dialogs about what happens to decals"""
    bl_space_type = "FILE_BROWSER"
    bl_region_type = "TOOL_PROPS"
    bl_label = "Decal Press"
    bl_options = {"HIDE_HEADER"}

    @staticmethod
    def _objects(context):
        """(exporter idname, the mesh objects it will write), or (None, [])."""
        op = getattr(context.space_data, "active_operator", None)
        if op is None or op.bl_idname not in EXPORTERS:
            return None, []
        selected = getattr(op, EXPORTERS[op.bl_idname], False)
        objects = context.selected_objects if selected else context.scene.objects
        return op.bl_idname, [o for o in objects if o.type == "MESH"]

    @classmethod
    def _lines(cls, context):
        """The note's lines; empty when there's nothing to say."""
        kind, objects = cls._objects(context)
        if kind == "EXPORT_MESH_OT_threemf":
            n = len(layered_parts(objects))
            if not n:
                return []
            parts = f"{n} part{'s' if n > 1 else ''}"
            mode = getattr(context.space_data.active_operator, "layered_textures", None)
            # Short lines: the dialog's sidebar is narrow.
            if mode == "FLATTEN":
                return ["For older programs, decals", f"on {parts} are flattened",
                        "Keep Layers to edit in Blender"]
            if mode == "KEEP":
                return [f"Decal layers on {parts}, for", "Blender and programs that",
                        "read layers. Older programs:", "Flatten"]
            return [f"Decal layers on {parts}",  # a 3MF add-on without the option
                    "For older programs, Flatten", "Decals first (undo restores)"]
        n = len([o for o in objects if object_decals(o)])
        parts = f"{n} part{'s' if n > 1 else ''}"
        if kind == "WM_OT_stl_export":
            return ["STL has no color: decals", f"on {parts} are lost"] if n else []
        if kind == "WM_OT_obj_export":
            if n:
                return [f"OBJ loses decals on {parts}", "Use Export OBJ in the",
                        "Decal Press panel instead"]
            if _unsaved_images(objects):
                return ["OBJ writes only saved images:", "File > External Data >",
                        "Unpack Resources"]
        return []

    @classmethod
    def poll(cls, context):
        return bool(cls._lines(context))

    def draw(self, context):
        col = self.layout.column(align=True)
        for i, line in enumerate(self._lines(context)):
            col.label(text=line, icon="INFO" if i == 0 else "BLANK1")


PANELS = (DECALPRESS_PT_material, DECALPRESS_PT_material_cycles, DECALPRESS_PT_sidebar)


def _register_panels():
    """Register the panel where the preferences say."""
    for cls in PANELS:
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
    prefs = _prefs()
    if prefs and prefs.panel_location == "SIDEBAR":
        DECALPRESS_PT_sidebar.bl_category = prefs.sidebar_tab.strip() or "Decal"
        bpy.utils.register_class(DECALPRESS_PT_sidebar)
        return
    for cls in (DECALPRESS_PT_material, DECALPRESS_PT_material_cycles):
        try:
            bpy.utils.register_class(cls)
        except RuntimeError:
            pass  # Cycles turned off: its slot panel isn't there


classes = (DecalSettings, NewDecalSettings, DecalPreferences, DECALPRESS_OT_add,
           DECALPRESS_OT_place,
           DECALPRESS_OT_rotate, DECALPRESS_OT_select, DECALPRESS_OT_refit,
           DECALPRESS_OT_remove, DECALPRESS_OT_flatten, DECALPRESS_OT_export_obj,
           DECALPRESS_OT_help, DECALPRESS_OT_get_labels, DECALPRESS_OT_remove_label,
           DECALPRESS_PT_export_hint)


def register():
    global _draw_handle
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Image.decal_press = PointerProperty(type=DecalSettings)
    bpy.types.Scene.decal_press_new = PointerProperty(type=NewDecalSettings)
    bpy.types.Scene.decal_press_show_solid = BoolProperty(
        name="Decals", default=True,
        description="Show Decal Press decals in Solid shading, as they will print")
    _register_panels()
    try:
        bpy.utils.register_tool(DECALPRESS_TL_place, after={"builtin.measure"}, separator=True)
    except Exception as e:  # no tool system (some background runs)
        print("Decal Press: Place Decal tool not registered:", e)
    bpy.types.VIEW3D_PT_overlay_object.append(_draw_overlay_toggle)
    _draw_handle = bpy.types.SpaceView3D.draw_handler_add(_draw_solid, (), "WINDOW", "POST_VIEW")
    bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph)
    bpy.app.handlers.load_post.append(_on_load)
    bpy.app.handlers.undo_post.append(_on_undo)
    bpy.app.handlers.save_pre.append(_on_save)
    bpy.app.handlers.redo_post.append(_on_undo)
    bpy.app.timers.register(_convert_timer, first_interval=0.0)  # a file open when enabled


def unregister():
    global _draw_handle
    bpy.app.handlers.save_pre.remove(_on_save)
    bpy.app.handlers.redo_post.remove(_on_undo)
    bpy.app.handlers.undo_post.remove(_on_undo)
    bpy.app.handlers.load_post.remove(_on_load)
    bpy.app.handlers.depsgraph_update_post.remove(_on_depsgraph)
    if _draw_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw_handle, "WINDOW")
        _draw_handle = None
    bpy.types.VIEW3D_PT_overlay_object.remove(_draw_overlay_toggle)
    try:
        bpy.utils.unregister_tool(DECALPRESS_TL_place)
    except Exception:
        pass
    _free_gpu()
    for cls in PANELS:
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
    del bpy.types.Scene.decal_press_show_solid
    del bpy.types.Scene.decal_press_new
    del bpy.types.Image.decal_press
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
