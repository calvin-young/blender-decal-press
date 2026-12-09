# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Decal Press reel: the edit (cards, captions, pointer, 3MF file icon) -> out/decal-press-reel.mp4.

    demo/reel/make.sh edit                       # the video
    python3 demo/reel/edit.py --still 12.5 x.png  # one frame at 12.5 s
    python3 demo/reel/edit.py --sheet x.png       # contact sheet, one frame every 2 s

Everything drawn here is grayscale.
"""
import json
import math
import os
import sys
from dataclasses import dataclass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "lib"))
import compose  # noqa: E402
from compose import FPS, Caption, Edit, Frames, Still, font, hero_card, render, still  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

FR = os.path.join(ROOT, "cache", "reel", "frames")
OUT = os.path.join(ROOT, "out", "decal-press-reel.mp4")
DATE = "December 2026"

# Where the panel's fields and buttons are on screen (image pixels), read off the frames.
UI = {
    "new_text": (1730, 196),
    "place_btn": (1750, 248),
    "decal_text": (1690, 149),
    "letter_height": (1794, 316),
    "rotation": (1794, 388),
    "kind_image": (1818, 597),
    "image_field": (1675, 623),
    "place_btn_img": (1750, 649),
    "edit_new_text": (1680, 196),
    "add_btn": (1750, 222),
    "rt_scale": (1794, 340),
    "rt_offset": (1794, 364),
    "ho_place_btn": (1750, 248),
    "ho_color": (1795, 182),
    "ho_kind_image": (1818, 325),
    "ho_place_btn2": (1750, 377),
    "flatten_btn": (720, 310),
    "tex_scale": (1740, 171),
    "kiss_row": (1690, 149),
    "kiss_scale": (1794, 360),
    "br_kind_image": (1808, 618),
    "br_image_field": (1700, 646),
    "br_add_btn": (1742, 670),
}
DRAG = 46     # how far the pointer moves along a dragged field


def resolve(p):
    if isinstance(p, list) and p and isinstance(p[0], str):
        name = p[1]
        if name.endswith("+"):
            x, y = UI[name[:-1]]
            return x + DRAG, y
        return UI[name]
    return tuple(p)


def pointer_image():
    s = 3
    im = Image.new("RGBA", (40 * s, 52 * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pts = [(2, 2), (2, 38), (11, 30), (18, 46), (25, 43), (18, 28), (30, 28)]
    pts = [(x * s, y * s) for x, y in pts]
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).polygon([(x + 3 * s, y + 4 * s) for x, y in pts], fill=(0, 0, 0, 110))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(3 * s)))
    d.polygon(pts, fill=(255, 255, 255, 255), outline=(0, 0, 0, 255), width=2 * s)
    return im.resize((40, 52), Image.LANCZOS)


def file_icon(scale):
    """A '3MF' document icon, grayscale."""
    w, h = 150, 190
    s = 3
    im = Image.new("RGBA", (w * s + 60, h * s + 60), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    o = 30
    fold = 46 * s
    body = [(o, o), (o + w * s - fold, o), (o + w * s, o + fold), (o + w * s, o + h * s), (o, o + h * s)]
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).polygon([(x + 8, y + 14) for x, y in body], fill=(0, 0, 0, 120))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(14)))
    d.polygon(body, fill=(250, 250, 250, 255), outline=(40, 40, 40, 255), width=4 * s)
    d.polygon([(o + w * s - fold, o), (o + w * s - fold, o + fold), (o + w * s, o + fold)],
              fill=(200, 200, 200, 255), outline=(40, 40, 40, 255), width=3 * s)
    d.rounded_rectangle((o + 14 * s, o + 112 * s, o + (w - 14) * s, o + 162 * s), 8 * s, fill=(35, 35, 35, 255))
    f = font("black", 40 * s)
    tw = f.getlength("3MF")
    d.text((o + (w * s - tw) / 2, o + 113 * s), "3MF", font=f, fill=(255, 255, 255, 255))
    for k in range(3):
        y = o + (40 + 20 * k) * s
        d.line((o + 22 * s, y, o + (w - 40 - 10 * k) * s, y), fill=(150, 150, 150, 255), width=5 * s)
    im = im.resize((int(im.width / s * scale), int(im.height / s * scale)), Image.LANCZOS)
    return im


_POINTER = None


@dataclass
class Shot(Frames):
    """Captured frames plus the pointer, click ring and file icon from overlay.json."""

    upto: int = 0                    # keep only the first `upto` frames (0: all)

    def __post_init__(self):
        super().__post_init__()
        if self.upto:
            self.files = self.files[:self.upto]
        path = os.path.join(self.folder, "overlay.json")
        self.rows = json.load(open(path)) if os.path.exists(path) else []

    def frame(self, i):
        global _POINTER
        im = super().frame(i).convert("RGBA")
        if not self.rows:
            return im.convert("RGB")
        if self.fit:
            m = int(round(self.fit * FPS))
            i = round(min(i, m - 1) * (len(self.files) - 1) / max(m - 1, 1))
        row = self.rows[min(i, len(self.rows) - 1, len(self.files) - 1)]
        icon = row.get("icon")
        if icon and icon[3] > 0.01:
            x, y, sc, a = icon
            fi = file_icon(max(0.05, sc))
            if a < 1:
                fi.putalpha(fi.getchannel("A").point(lambda v: int(v * a)))
            im.alpha_composite(fi, (int(x - fi.width / 2), int(y - fi.height / 2)))
        cur = row.get("cur")
        if cur:
            a, b, t = resolve(cur[0]), resolve(cur[1]), cur[2]
            if t < 0:      # dragging a field: start at the field, move right
                t = -t
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            if row.get("click"):
                d = ImageDraw.Draw(im)
                k = row["click"]
                r = 26 if k > 6 else 12 + 2.5 * (6 - k)
                al = 200 if k > 6 else int(40 * k)
                d.ellipse((x - r, y - r, x + r, y + r), outline=(255, 255, 255, al), width=4)
                d.ellipse((x - r - 2, y - r - 2, x + r + 2, y + r + 2), outline=(0, 0, 0, al // 2), width=2)
            if _POINTER is None:
                _POINTER = pointer_image()
            im.alpha_composite(_POINTER, (int(x - 2), int(y - 2)))
        return im.convert("RGB")


def seg(name, **kw):
    return Shot(os.path.join(FR, name), **kw)


def card():
    """First and last frame (PowerPoint shows one as the poster)."""
    im = Image.open(os.path.join(FR, "z_hero", "0001.png")).convert("RGB")
    return hero_card(im.crop((0, 40, 1920, 1120 - 40)).resize((1920, 1080)), "Decal Press",
                     ["Text and image decals on 3D-printed parts,", "for HP Dual Tone grayscale printing"],
                     "Blender add-on by Calvin Young", ["Open source  ·  " + DATE])


EDIT = Edit(
    clips=[
        Still(card, 3.5, name="title"),
        seg("a_label", fade_in=0.7),
        seg("b_kiss"),
        seg("c_suitcase"),
        seg("d_bracket", fade_in=0.5),
        seg("e_serial"),
        seg("f_roundtrip"),
        seg("g_camo", fade_in=0.5),
        seg("g2_retexture"),
        seg("h_flatten", fade_in=0.4),
        Still(card, 3.5, fade_in=1.0, name="end"),
    ],
    captions=[
        Caption("Place a label with a click", "Object Mode, right on the surface", "white", "a_label", 1.0, "a_label", 6.9),
        Caption("Edit it any time", "Text, rotation, size", "white", "a_label", 7.2),
        Caption("Image decals too", "", "white", "b_kiss", 0.3),
        Caption("As many as you like*", "* Blender allows 8 UV maps per mesh; we have workarounds for more decals",
                "white", "c_suitcase", 0.5, "c_suitcase", 8.6),
        Caption("Every decal stays editable", "Make the kiss a little bigger", "white", "c_suitcase", 8.9),
        Caption("Exact placement in Edit Mode", "On the faces you select", "white", "d_bracket", 0.8, "d_bracket", 6.2),
        Caption("A QR code: a link to the part in your MES", "Tied to the part's serial number", "white", "d_bracket", 9.3),
        Caption("Serial numbers", "Each copy gets the next number and its own QR code", "white", "e_serial", 0.5),
        Caption("Still editable after a 3MF round trip", "Exported and imported again, it comes back as a decal", "white", "f_roundtrip", 1.4),
        Caption("Over an existing texture", "Decals layer on top of the part's own texture", "white", "g_camo", 0.8),
        Caption("Adjust the texture underneath", "The decals stay as they are", "white", "g2_retexture", 0.4),
        Caption("Flatten: one image per part", "Needed for Autodesk Netfabb and HP SmartStream;"
                " not needed for Materialise Magics", "white", "h_flatten", 3.4),
    ],
)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--still"]:
        still(EDIT, int(float(a[1]) * FPS), a[2])
    elif a[:1] == ["--sheet"]:
        _, n = EDIT.layout()
        step = int(float(a[2]) * FPS) if len(a) > 2 else 2 * FPS
        thumbs = []
        compose._init(EDIT)
        for f in range(0, n, step):
            im = Image.frombytes("RGB", (1920, 1080), compose._compose(f)).resize((384, 216))
            ImageDraw.Draw(im).text((6, 4), f"{f / FPS:.0f}s", fill=(255, 255, 255))
            thumbs.append(im)
        cols = 6
        rows = math.ceil(len(thumbs) / cols)
        sheet = Image.new("RGB", (cols * 384, rows * 216))
        for k, t in enumerate(thumbs):
            sheet.paste(t, ((k % cols) * 384, (k // cols) * 216))
        sheet.save(a[1])
        print(a[1], len(thumbs))
    else:
        render(EDIT, OUT, crf=23)
