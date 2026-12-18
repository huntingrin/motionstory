#!/usr/bin/env python3
"""Create original, non-private illustrations and notes for visual tests.

Run: python3 tests/visual/fixtures/make_fixtures.py
Outputs stay inside tests/visual/fixtures/assets/.
"""

from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent / "assets"
ROOT.mkdir(parents=True, exist_ok=True)


def vgrad(size: tuple[int, int], top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    w, h = size
    img = Image.new("RGB", size)
    px = img.load()
    for y in range(h):
        t = y / max(1, h - 1)
        c = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(w):
            px[x, y] = c
    return img


def grain(img: Image.Image, amount: int = 4, seed: int = 7) -> Image.Image:
    rng = random.Random(seed)
    px = img.load()
    w, h = img.size
    for _ in range((w * h) // 28):
        x, y = rng.randrange(w), rng.randrange(h)
        r, g, b = px[x, y]
        d = rng.randint(-amount, amount)
        px[x, y] = (max(0, min(255, r + d)), max(0, min(255, g + d)), max(0, min(255, b + d)))
    return img


def glow(base: Image.Image, cx: float, cy: float, radius: float, color: tuple[int, int, int], strength: int = 150) -> None:
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i in range(6, 0, -1):
        r = radius * i / 6
        alpha = int(strength * (1 - i / 7.2) / 2.2)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color + (alpha,))
    layer = layer.filter(ImageFilter.GaussianBlur(radius / 10))
    base.alpha_composite(layer) if base.mode == "RGBA" else base.paste(Image.alpha_composite(base.convert("RGBA"), layer).convert("RGB"))


def wide_avenue() -> Path:
    w, h = 1600, 900
    img = vgrad((w, h), (25, 35, 74), (226, 123, 96)).convert("RGBA")
    rng = random.Random(11)
    for _ in range(70):
        x, y = rng.randrange(w), rng.randrange(int(h * 0.42))
        a = rng.randint(90, 200)
        ImageDraw.Draw(img).ellipse((x, y, x + 2, y + 2), fill=(255, 240, 210, a))
    # distant buildings
    d = ImageDraw.Draw(img)
    x = 0
    while x < w:
        bw = rng.randint(70, 150)
        bh = rng.randint(140, 330)
        d.rectangle((x, h * 0.62 - bh, x + bw, h), fill=(28, 38, 66))
        for wy in range(int(h * 0.62 - bh + 24), int(h * 0.62), 38):
            for wx in range(x + 16, x + bw - 12, 28):
                if rng.random() < 0.42:
                    d.rectangle((wx, wy, wx + 10, wy + 16), fill=(255, 191, 106, 220))
        x += bw + rng.randint(6, 22)
    # foreground hills/road
    d.polygon([(0, 610), (360, 560), (760, 620), (1120, 570), (1600, 630), (1600, 900), (0, 900)], fill=(20, 28, 48))
    d.polygon([(0, 720), (520, 620), (960, 650), (1600, 590), (1600, 900), (0, 900)], fill=(16, 22, 38))
    # winding path
    d.polygon([(600, 900), (730, 900), (880, 650), (828, 650)], fill=(57, 62, 83))
    # street lamps and warm pools
    for lx, scale in [(250, 1.0), (560, 0.72), (1080, 0.82), (1390, 1.08)]:
        base_y = 700 - 80 * scale
        top_y = base_y - 220 * scale
        d.line((lx, base_y, lx, top_y), fill=(11, 15, 25), width=max(4, int(8 * scale)))
        d.ellipse((lx - 20 * scale, top_y - 20 * scale, lx + 20 * scale, top_y + 20 * scale), fill=(255, 207, 128, 255))
        glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow_layer)
        for k in range(5, 0, -1):
            rr = 95 * scale * k / 5
            gd.ellipse((lx - rr, top_y - rr, lx + rr, top_y + rr), fill=(255, 182, 92, int(11 + (5 - k) * 7)))
        glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(22))
        img = Image.alpha_composite(img, glow_layer)
        d = ImageDraw.Draw(img)
        # tree silhouette
    for tx in (72, 1460):
        d.rectangle((tx - 9, 530, tx + 9, 790), fill=(10, 15, 24))
        d.ellipse((tx - 112, 385, tx + 108, 635), fill=(13, 24, 31))
    # lower-left bench silhouette, upper-right sun stays clear of caption tests
    d.rectangle((114, 716, 296, 736), fill=(10, 14, 22))
    d.rectangle((128, 680, 282, 700), fill=(10, 14, 22))
    d.rectangle((136, 736, 150, 790), fill=(10, 14, 22))
    d.rectangle((260, 736, 274, 790), fill=(10, 14, 22))
    img = img.convert("L") if False else img
    out = grain(img.convert("RGB"), 3, seed=3)
    path = ROOT / "wide_avenue.png"
    out.save(path, optimize=True)
    return path


def bookshop_portrait() -> Path:
    w, h = 900, 1400
    img = vgrad((w, h), (12, 21, 48), (33, 34, 63)).convert("RGBA")
    rng = random.Random(23)
    d = ImageDraw.Draw(img)
    for _ in range(110):
        x, y = rng.randrange(w), rng.randrange(500)
        r = rng.choice([1, 1, 2])
        d.ellipse((x, y, x + r, y + r), fill=(255, 226, 178, rng.randint(100, 220)))
    # building facade
    d.rectangle((60, 250, 840, 1400), fill=(19, 29, 53))
    d.rectangle((100, 330, 800, 1300), fill=(13, 22, 43), outline=(66, 77, 104), width=5)
    # bookshop window frame
    d.rounded_rectangle((130, 420, 750, 1080), radius=180, fill=(250, 188, 98))
    d.rounded_rectangle((160, 450, 720, 1050), radius=160, fill=(255, 211, 134))
    # shelves and books
    shelf_x0, shelf_x1 = 215, 690
    for row, sy in enumerate((580, 700, 820, 940)):
        d.line((shelf_x0, sy + 40, shelf_x1, sy + 40), fill=(101, 61, 32), width=12)
        bx = shelf_x0
        while bx < shelf_x1 - 14:
            bw = rng.randint(12, 28)
            bh = rng.randint(44, 92)
            colors = [(126, 47, 39), (38, 77, 88), (203, 131, 61), (73, 96, 67), (112, 68, 99), (40, 52, 80)]
            d.rounded_rectangle((bx, sy + 42 - bh, bx + bw, sy + 42), radius=3, fill=rng.choice(colors))
            bx += bw + rng.randint(2, 5)
    # awning stripes
    for i in range(9):
        x0 = 95 + i * 82
        d.polygon([(x0, 355), (x0 + 54, 355), (x0 + 70, 430), (x0 + 6, 430)], fill=(170, 53, 46) if i % 2 == 0 else (248, 231, 200))
    # hanging sign and warm lamp
    d.rounded_rectangle((290, 275, 610, 335), radius=14, fill=(25, 25, 35), outline=(239, 188, 108), width=3)
    for k in range(4):
        d.ellipse((342 + k * 54, 296, 368 + k * 54, 322), fill=(245, 199, 120))
    d.rectangle((440, 1140, 462, 1400), fill=(11, 16, 30))
    # step and plant
    d.rectangle((0, 1300, w, 1400), fill=(14, 21, 38))
    for px, py, pr in [(770, 1230, 70), (760, 1150, 58), (810, 1190, 54)]:
        d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=(24, 57, 49))
    glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)
    gd.ellipse((40, 320, 860, 1220), fill=(255, 180, 84, 34))
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(60))
    img = Image.alpha_composite(img, glow_layer)
    out = grain(img.convert("RGB"), 4, seed=23)
    path = ROOT / "bookshop_portrait.png"
    out.save(path, optimize=True)
    return path


def bench_square() -> Path:
    s = 1100
    img = vgrad((s, s), (11, 34, 52), (37, 79, 78)).convert("RGBA")
    rng = random.Random(41)
    d = ImageDraw.Draw(img)
    for _ in range(120):
        x, y = rng.randrange(s), rng.randrange(int(s * 0.72))
        r = rng.choice([1, 2, 2])
        d.ellipse((x, y, x + r, y + r), fill=(250, 232, 183, rng.randint(110, 225)))
    # moon
    d.ellipse((760, 130, 930, 300), fill=(246, 218, 156))
    d.ellipse((800, 110, 955, 270), fill=(15, 42, 61))
    # background hill
    d.ellipse((-250, 650, 1100, 1550), fill=(17, 48, 49))
    d.ellipse((280, 720, 1450, 1600), fill=(13, 38, 43))
    # tree
    d.polygon([(130, 980), (166, 500), (198, 500), (240, 980)], fill=(11, 23, 31))
    for cx, cy, r in [(130, 390, 150), (250, 340, 170), (90, 235, 120), (280, 210, 125)]:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(10, 29, 32))
    # lamp
    d.rectangle((860, 400, 878, 900), fill=(8, 16, 24))
    d.ellipse((822, 360, 916, 454), fill=(255, 211, 128))
    # bench
    d.rounded_rectangle((330, 650, 780, 690), radius=12, fill=(114, 68, 42))
    d.rounded_rectangle((310, 700, 800, 742), radius=12, fill=(132, 79, 47))
    d.rounded_rectangle((300, 765, 810, 812), radius=14, fill=(113, 66, 41))
    for bx in (360, 720):
        d.rectangle((bx, 812, bx + 24, 930), fill=(33, 37, 44))
    d.rectangle((335, 620, 360, 930), fill=(29, 34, 42))
    d.rectangle((750, 620, 775, 930), fill=(29, 34, 42))
    # ground path
    d.ellipse((210, 870, 940, 1100), fill=(24, 53, 53))
    # drifting leaves
    for _ in range(18):
        x, y = rng.randrange(250, 850), rng.randrange(420, 900)
        dx, dy = rng.randint(9, 22), rng.randint(4, 11)
        d.ellipse((x, y, x + dx, y + dy), fill=rng.choice([(199, 117, 56), (225, 159, 75), (152, 86, 48)]))
    glow_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)
    for k in range(5, 0, -1):
        rr = k * 42
        gd.ellipse((869 - rr, 407 - rr, 869 + rr, 407 + rr), fill=(255, 190, 96, int(16 + (5 - k) * 8)))
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(26))
    img = Image.alpha_composite(img, glow_layer)
    out = grain(img.convert("RGB"), 4, seed=41)
    path = ROOT / "bench_square.png"
    out.save(path, optimize=True)
    return path


def mailbox_portrait() -> Path:
    w, h = 900, 1200
    img = vgrad((w, h), (23, 46, 50), (112, 88, 61)).convert("RGBA")
    d = ImageDraw.Draw(img)
    # sun haze
    d.ellipse((560, 80, 860, 380), fill=(245, 202, 138, 180))
    # wall
    d.rectangle((0, 280, w, 1200), fill=(101, 72, 55))
    for y in range(300, 1200, 92):
        d.line((0, y, w, y), fill=(80, 56, 44), width=6)
        offset = 70 if (y // 92) % 2 else 0
        for x in range(-40 + offset, w, 150):
            d.line((x, y, x, y + 86), fill=(80, 56, 44), width=6)
    # pole
    d.rounded_rectangle((390, 700, 438, 1200), radius=16, fill=(27, 36, 38))
    # mailbox body
    d.rounded_rectangle((270, 330, 640, 790), radius=130, fill=(168, 57, 43), outline=(92, 32, 25), width=8)
    d.rounded_rectangle((310, 390, 600, 486), radius=42, fill=(39, 42, 49))
    d.rounded_rectangle((312, 506, 596, 548), radius=14, fill=(236, 208, 174))
    # emblem leaves on mailbox
    for cx, cy, ang in [(455, 640, 0), (410, 630, 30), (500, 630, -30)]:
        d.ellipse((cx - 34, cy - 16, cx + 34, cy + 16), fill=(232, 187, 133))
    # ivy and leaves
    rng = random.Random(53)
    for _ in range(50):
        x, y = rng.randrange(170, 300), rng.randrange(430, 950)
        r = rng.randint(10, 28)
        d.ellipse((x - r, y - r, x + r, y + r), fill=rng.choice([(45, 91, 60), (67, 111, 68), (201, 132, 60)]))
    for _ in range(18):
        x, y = rng.randrange(600, 780), rng.randrange(600, 1050)
        r = rng.randint(12, 30)
        d.ellipse((x - r, y - r, x + r, y + r), fill=rng.choice([(50, 97, 66), (77, 122, 77), (118, 85, 53)]))
    # ground shadow
    d.ellipse((250, 1080, 760, 1200), fill=(64, 49, 40))
    out = grain(img.convert("RGB"), 4, seed=53)
    path = ROOT / "mailbox_portrait.png"
    out.save(path, optimize=True)
    return path


def circuit_square() -> Path:
    s = 1100
    img = vgrad((s, s), (10, 20, 31), (12, 34, 44)).convert("RGBA")
    d = ImageDraw.Draw(img)
    cx, cy = 550, 550
    for r, width, color in [(380, 8, (81, 188, 205)), (300, 3, (46, 112, 132)), (220, 18, (242, 180, 85)), (130, 4, (86, 190, 200))]:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color, width=width)
    # circuit traces
    rng = random.Random(71)
    for i in range(16):
        angle = i * math.tau / 16 + 0.13
        r0 = 245 + (i % 3) * 28
        x0, y0 = cx + math.cos(angle) * r0, cy + math.sin(angle) * r0
        r1 = 420 + (i % 4) * 36
        x1, y1 = cx + math.cos(angle) * r1, cy + math.sin(angle) * r1
        d.line((x0, y0, x1, y1), fill=(48, 111, 127), width=4)
        d.ellipse((x1 - 9, y1 - 9, x1 + 9, y1 + 9), fill=(242, 180, 85))
    d.ellipse((cx - 58, cy - 58, cx + 58, cy + 58), fill=(242, 180, 85))
    d.ellipse((cx - 24, cy - 24, cx + 24, cy + 24), fill=(11, 23, 34))
    out = grain(img.convert("RGB"), 3, seed=71)
    path = ROOT / "circuit_square.png"
    out.save(path, optimize=True)
    return path


def main() -> None:
    for make in (wide_avenue, bookshop_portrait, bench_square, mailbox_portrait, circuit_square):
        print(make().relative_to(Path(__file__).resolve().parent))


if __name__ == "__main__":
    main()
