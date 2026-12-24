"""Code-drawn fight arenas. Kept dim so the fighters and captions stay readable."""
import random
import zlib

ARENAS = ["rooftop", "dojo", "forest", "desert", "volcano", "ice"]
# sky top, sky bottom, floor
COLORS = {
    "rooftop": ((8, 10, 35), (45, 30, 80), (28, 28, 40)),
    "dojo":    ((50, 30, 20), (85, 55, 32), (60, 38, 20)),
    "forest":  ((5, 22, 28), (18, 62, 50), (16, 36, 22)),
    "desert":  ((60, 25, 50), (170, 85, 40), (95, 62, 32)),
    "volcano": ((20, 5, 8), (110, 28, 12), (32, 18, 18)),
    "ice":     ((8, 25, 55), (50, 100, 140), (70, 100, 125)),
}


def pick(name, seed):
    return name if name in ARENAS else ARENAS[zlib.crc32(seed.encode()) % len(ARENAS)]


def draw(d, name, W, H, gy, dx, t):
    top, low, floor = COLORS[name]
    for y in range(0, gy, 8):
        k = y / gy
        d.rectangle([0, y, W, y + 8], fill=tuple(int(a + (b - a) * k) for a, b in zip(top, low)))
    r = random.Random(name)
    px = -dx * 0.3  # slow parallax with the camera
    dark = tuple(int(c * 0.55) for c in low)
    if name == "rooftop":
        d.ellipse([W * .74, gy * .16, W * .74 + 130, gy * .16 + 130], fill=(190, 190, 215))
        x = -80
        while x < W + 80:
            w, h = r.randint(110, 200), r.randint(int(gy * .18), int(gy * .48))
            d.rectangle([x + px, gy - h, x + w + px, gy], fill=(16, 14, 36))
            for wy in range(gy - h + 25, gy - 30, 55):
                for wx in range(x + 20, x + w - 25, 45):
                    if r.random() < .3:
                        d.rectangle([wx + px, wy, wx + 16 + px, wy + 22], fill=(150, 125, 60))
            x += w + 10
    elif name == "dojo":
        for x in range(-40, W + 200, 240):
            d.rectangle([x + px, gy * .32, x + 200 + px, gy], fill=(125, 105, 75), outline=(45, 26, 14), width=10)
            d.line([(x + 100 + px, gy * .32), (x + 100 + px, gy)], fill=(45, 26, 14), width=6)
        d.rectangle([0, gy * .26, W, gy * .32], fill=(45, 26, 14))
    elif name == "forest":
        for x in range(-60, W + 120, 105):
            x += r.randint(-30, 30)
            h = r.randint(int(gy * .3), int(gy * .6))
            d.polygon([(x - 90 + px, gy), (x + px, gy - h), (x + 90 + px, gy)], fill=(8, 34, 30))
    elif name == "desert":
        d.ellipse([W * .36, gy * .45, W * .36 + 300, gy * .45 + 300], fill=(215, 135, 60))
        for x in range(-300, W + 300, 420):
            d.pieslice([x + px, gy - 140, x + 620 + px, gy + 140], 180, 360, fill=(120, 66, 36))
    elif name == "volcano":
        m, half = W * .5 + px, W * .5
        d.polygon([(m - half, gy), (m - 90, gy * .45), (m + 90, gy * .45), (m + half, gy)], fill=(36, 14, 14))
        d.polygon([(m - 90, gy * .45), (m + 90, gy * .45), (m + 25, gy * .56)], fill=(220, 90, 25))
        for i in range(35):  # rising embers
            x, y = r.randint(0, W), (r.randint(0, gy) - t * r.randint(40, 110)) % gy
            d.ellipse([x, y, x + 7, y + 7], fill=(240, 130, 40))
    elif name == "ice":
        for x in range(-150, W + 200, 260):
            h = r.randint(int(gy * .25), int(gy * .5))
            d.polygon([(x - 190 + px, gy), (x + px, gy - h), (x + 190 + px, gy)], fill=dark)
            d.polygon([(x - 55 + px, gy - h * .71), (x + px, gy - h), (x + 55 + px, gy - h * .71)], fill=(150, 180, 205))
        for i in range(60):  # snow
            x, y = r.randint(0, W), (r.randint(0, H) + t * r.randint(50, 130)) % H
            d.ellipse([x, y, x + 6, y + 6], fill=(200, 215, 230))
    d.rectangle([0, gy + 8, W, H], fill=floor)
    d.line([(0, gy + 8), (W, gy + 8)], fill=tuple(min(255, c + 70) for c in floor), width=5)
