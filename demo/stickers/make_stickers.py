# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Calvin Young
"""Synthetic grayscale sticker images and a camo texture for the demo reel (Pillow only).

    python3 demo/stickers/make_stickers.py      # writes PNGs next to this file

Every image is grayscale ink on a transparent background (RGBA with R = G = B).
Names, places and marks are made up.
"""
import math
import os
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
LATO = "/usr/share/fonts/truetype/lato/"
INK, PAPER, MID = 30, 250, 120


def font(size, w="Black"):
    return ImageFont.truetype(os.path.join(LATO, f"Lato-{w}.ttf"), size)


def canvas(w, h):
    return Image.new("LA", (w, h), (0, 0))


def text_c(d, xy, s, f, fill):
    x, y = xy
    l, t, r, b = d.textbbox((0, 0), s, font=f)
    d.text((x - (r - l) / 2 - l, y - (b - t) / 2 - t), s, font=f, fill=fill)


def arc_text(im, s, f, center, radius, start, end, fill, outward=True):
    """Letters around a circle from angle start to end (degrees, 0 = up, clockwise)."""
    n = len(s)
    for k, ch in enumerate(s):
        a = math.radians(start + (end - start) * (k + 0.5) / n)
        x, y = center[0] + radius * math.sin(a), center[1] - radius * math.cos(a)
        g = Image.new("RGBA", (f.size * 2, f.size * 2), (0, 0, 0, 0))
        text_c(ImageDraw.Draw(g), (f.size, f.size), ch, f, fill)
        g = g.rotate(-math.degrees(a) if outward else 180 - math.degrees(a), Image.BICUBIC)
        im.alpha_composite(g, (int(x - f.size), int(y - f.size)))


def save(im, name):
    im = im.convert("RGBA")
    im.save(os.path.join(HERE, name + ".png"), optimize=True)


def kiss():
    s = 4
    im = Image.new("L", (520 * s, 300 * s), 0)
    d = ImageDraw.Draw(im)
    # upper lip: two lobes and a dip; lower lip: a fuller curve
    up = []
    for k in range(101):
        t = k / 100
        x = 30 + 460 * t
        bump = math.sin(math.pi * t) ** 0.7
        dip = 26 * math.exp(-((t - 0.5) / 0.07) ** 2)
        lobes = 18 * (math.exp(-((t - 0.33) / 0.12) ** 2) + math.exp(-((t - 0.67) / 0.12) ** 2))
        up.append((x * s, (150 - 95 * bump - lobes + dip) * s))
    mid = [((30 + 460 * (1 - k / 100)) * s, (150 + 8 * math.sin(math.pi * k / 100)) * s) for k in range(101)]
    d.polygon(up + mid, fill=255)
    low = [((30 + 460 * k / 100) * s, (158 + 6 * math.sin(math.pi * k / 100)) * s) for k in range(101)]
    low += [((30 + 460 * (1 - k / 100)) * s, (158 + 120 * math.sin(math.pi * (1 - k / 100)) ** 0.8) * s)
            for k in range(101)]
    d.polygon(low, fill=255)
    rnd = random.Random(3)
    for _ in range(60):  # lip lines
        x = rnd.uniform(60, 460) * s
        y = rnd.choice([rnd.uniform(80, 140), rnd.uniform(170, 260)]) * s
        d.line((x, y - 18 * s, x + rnd.uniform(-6, 6) * s, y + 18 * s), fill=0, width=3 * s)
    im = im.resize((520, 300), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.8))
    out = Image.merge("LA", (Image.new("L", im.size, 40), im))
    save(out, "kiss")


def stamp_round(name, top, bottom, middle):
    W = 512
    im = canvas(W, W)
    d = ImageDraw.Draw(im)
    d.ellipse((8, 8, W - 8, W - 8), fill=(PAPER, 255), outline=(INK, 255), width=14)
    d.ellipse((70, 70, W - 70, W - 70), outline=(INK, 255), width=6)
    im = im.convert("RGBA")
    arc_text(im, top, font(52), (W / 2, W / 2), 205, -70, 70, (INK, INK, INK, 255))
    arc_text(im, bottom, font(46), (W / 2, W / 2), 205, 250, 110, (INK, INK, INK, 255), outward=False)
    d = ImageDraw.Draw(im)
    text_c(d, (W / 2, W / 2), middle, font(96), (INK, INK, INK, 255))
    for a in (-90, 90):
        x = W / 2 + 205 * math.sin(math.radians(a))
        text_c(d, (x, W / 2), "★", ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 40),
               (INK, INK, INK, 255))
    save(im, name)


def stamp_rect(name, line1, line2):
    im = canvas(640, 300)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((6, 6, 634, 294), 30, fill=(PAPER, 255), outline=(INK, 255), width=12)
    d.rounded_rectangle((28, 28, 612, 272), 18, outline=(INK, 255), width=4)
    text_c(d, (320, 120), line1, font(104), (INK, 255))
    text_c(d, (320, 222), line2, font(44, "Bold"), (INK, 255))
    save(im.rotate(-6, Image.BICUBIC, expand=True), name)


def star_badge(name, text, sub):
    W = 512
    im = canvas(W, W)
    d = ImageDraw.Draw(im)
    pts = []
    for k in range(32):
        r = 250 if k % 2 == 0 else 212
        a = math.pi * 2 * k / 32
        pts.append((W / 2 + r * math.sin(a), W / 2 - r * math.cos(a)))
    d.polygon(pts, fill=(INK, 255))
    d.ellipse((70, 70, W - 70, W - 70), fill=(PAPER, 255))
    d.ellipse((92, 92, W - 92, W - 92), outline=(INK, 255), width=5)
    text_c(d, (W / 2, W / 2 - 20), text, font(130), (INK, 255))
    text_c(d, (W / 2, W / 2 + 92), sub, font(40, "Bold"), (INK, 255))
    save(im, name)


def arrow(name):
    im = canvas(360, 560)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 4, 356, 556), 26, fill=(PAPER, 255), outline=(INK, 255), width=10)
    for x in (110, 250):
        d.polygon([(x, 60), (x + 70, 170), (x + 25, 170), (x + 25, 330), (x - 25, 330), (x - 25, 170),
                   (x - 70, 170)], fill=(INK, 255))
    text_c(d, (180, 410), "THIS SIDE", font(56), (INK, 255))
    text_c(d, (180, 480), "UP", font(72), (INK, 255))
    save(im, name)


def barcode(name):
    rnd = random.Random(7)
    im = canvas(640, 300)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 639, 299), fill=(PAPER, 255), outline=(INK, 255), width=6)
    x = 40
    while x < 600:
        w = rnd.choice([3, 3, 5, 8])
        d.rectangle((x, 30, x + w, 220), fill=(INK, 255))
        x += w + rnd.choice([3, 4, 6])
    text_c(d, (320, 255), "0 41207 33918 5", font(44, "Bold"), (INK, 255))
    save(im, name)


def travel_oval(name, big, small):
    im = canvas(680, 420)
    d = ImageDraw.Draw(im)
    d.ellipse((4, 4, 676, 416), fill=(INK, 255))
    d.ellipse((26, 26, 654, 394), fill=(PAPER, 255))
    # mountains
    d.polygon([(90, 300), (230, 120), (300, 210), (380, 90), (590, 300)], fill=(MID, 255))
    d.polygon([(380, 90), (420, 150), (395, 140), (365, 160), (345, 140)], fill=(PAPER, 255))
    d.rectangle((60, 280, 620, 340), fill=(INK, 255))
    text_c(d, (340, 311), big, font(52), (PAPER, 255))
    text_c(d, (340, 60), small, font(36, "Bold"), (INK, 255))
    save(im, name)


def shield(name, top, big):
    im = canvas(440, 520)
    d = ImageDraw.Draw(im)
    poly = [(10, 10), (430, 10), (430, 300), (220, 510), (10, 300)]
    d.polygon(poly, fill=(INK, 255))
    d.polygon([(34, 34), (406, 34), (406, 290), (220, 476), (34, 290)], fill=(PAPER, 255))
    d.rectangle((34, 130, 406, 220), fill=(INK, 255))
    text_c(d, (220, 82), top, font(46, "Bold"), (INK, 255))
    text_c(d, (220, 176), big, font(64), (PAPER, 255))
    for k, y in enumerate((260, 300, 340)):
        d.line((110 + 20 * k, y, 330 - 20 * k, y), fill=(INK, 255), width=8)
    save(im, name)


def fragile(name):
    im = canvas(640, 300)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 639, 299), fill=(PAPER, 255), outline=(INK, 255), width=12)
    # a glass
    d.polygon([(60, 50), (160, 50), (150, 140), (70, 140)], outline=(INK, 255), width=8)
    d.line((110, 140, 110, 230), fill=(INK, 255), width=8)
    d.line((70, 240, 150, 240), fill=(INK, 255), width=10)
    d.line((100, 60, 125, 95, 105, 120), fill=(INK, 255), width=5)
    text_c(d, (400, 120), "FRAGILE", font(110), (INK, 255))
    text_c(d, (400, 220), "HANDLE WITH CARE", font(38, "Bold"), (INK, 255))
    save(im, name)


def tag(name, text):
    im = canvas(620, 300)
    d = ImageDraw.Draw(im)
    d.polygon([(10, 150), (120, 10), (610, 10), (610, 290), (120, 290)], fill=(INK, 255))
    d.ellipse((70, 128, 114, 172), fill=(0, 0))
    text_c(d, (360, 150), text, font(96), (PAPER, 255))
    save(im, name)


def globe(name, top, bottom):
    W = 480
    im = canvas(W, W)
    d = ImageDraw.Draw(im)
    d.ellipse((4, 4, W - 4, W - 4), fill=(INK, 255))
    d.ellipse((110, 110, W - 110, W - 110), fill=(PAPER, 255))
    c = W / 2
    for k in range(-2, 3):
        e = abs(k) * 40
        d.ellipse((c - 130 + e, 110, c + 130 - e, W - 110), outline=(INK, 255), width=5)
    for y in (180, 240, 300):
        d.line((125, y, W - 125, y), fill=(INK, 255), width=5)
    im = im.convert("RGBA")
    arc_text(im, top, font(46), (c, c), 190, -75, 75, (PAPER, PAPER, PAPER, 255))
    arc_text(im, bottom, font(40), (c, c), 190, 250, 110, (PAPER, PAPER, PAPER, 255), outward=False)
    save(im, name)


def camo():
    """A tileable four-tone grayscale camo, 1024 px."""
    import numpy as np
    W = 1024
    rnd = np.random.default_rng(11)
    out = np.zeros((W, W))
    for scale, wgt in ((256, 1.0), (128, 0.5), (64, 0.25)):
        n = W // scale
        g = rnd.random((n, n))
        g = np.tile(g, (3, 3))
        im = Image.fromarray((g * 255).astype(np.uint8)).resize((n * 3 * scale, n * 3 * scale), Image.BICUBIC)
        a = np.asarray(im, dtype=float)[W:2 * W, W:2 * W] / 255
        out += a * wgt
    out = Image.fromarray((out / out.max() * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(6))
    a = np.asarray(out, dtype=float)
    q = np.quantile(a, [0.3, 0.55, 0.8])
    tones = np.select([a < q[0], a < q[1], a < q[2]], [62, 104, 140], 178).astype(np.uint8)
    Image.fromarray(tones, "L").filter(ImageFilter.MedianFilter(5)).convert("RGB").save(
        os.path.join(HERE, "camo.png"), optimize=True)


def qr_codes(n=6):
    """QR codes for the serial-number shot: each encodes a made-up product URL with its serial
    (example.com is reserved for examples). Ink on transparent. Needs the qrcode package."""
    import qrcode
    for k in range(1, n + 1):
        q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=12, border=2)
        q.add_data(f"https://example.com/p/SN-{k:04d}")
        q.make(fit=True)
        m = q.get_matrix()
        side = len(m) * 12
        im = canvas(side, side)
        d = ImageDraw.Draw(im)
        for y, row in enumerate(m):
            for x, on in enumerate(row):
                if on:
                    d.rectangle((x * 12, y * 12, x * 12 + 11, y * 12 + 11), fill=(INK, 255))
        save(im, f"qr_sn-{k:04d}")


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["qr"]:
        qr_codes()
        sys.exit()
    kiss()
    stamp_round("stamp_inspected", "INSPECTED", "QUALITY", "OK")
    stamp_round("stamp_passed", "PASSED", "BATCH 07", "No. 7")
    stamp_rect("stamp_approved", "APPROVED", "FINAL CHECK")
    star_badge("badge_star", "07", "FIELD UNIT")
    star_badge("badge_best", "No.1", "BEST")
    arrow("this_side_up")
    barcode("barcode")
    travel_oval("travel_mountain", "SUMMIT LINE", "VIA THE HIGH PASS")
    shield("shield_express", "EST. 1958", "EXPRESS")
    fragile("fragile")
    tag("tag_priority", "PRIORITY")
    globe("globe_tour", "AROUND THE", "WORLD")
    camo()
    qr_codes()
    print("written to", HERE)
