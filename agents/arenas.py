"""Desaturated Dojo-style fight arenas with parallax, 3D wireframe blocks, weather, and ground cracks.

Keeping arenas low-saturation slate/charcoal ensures pure neon-yellow RIOT and vivid rival colors
remain readable even during rapid sakuga combos.
"""
import math
import random
import zlib

from .common import CONFIG, jload, theme

BUILTIN = [
    "dojo_monolith",
    "wireframe_void",
    "rain_rooftop",
    "mirror_hall",
    "clock_monoliths",
    "ash_crater",
    "gravity_well",
    "broken_monoliths",
    "storm_bridge",
    "abyss_pillars",
]
KINDS = ["orb", "buildings", "mountains", "trees", "pillars", "hills", "particles", "beams", "grid_floor"]
WEATHERS = ["none", "rain", "ash", "sparks"]


def _desat(rgb, amount=0.45):
    r, g, b = rgb
    gray = 0.299 * r + 0.587 * g + 0.114 * b
    return (
        int(r * (1 - amount) + gray * amount),
        int(g * (1 - amount) + gray * amount),
        int(b * (1 - amount) + gray * amount),
    )


def _rgb(c, limit=180, desat_amt=0.45):
    vals = [max(0, min(255, int(x))) for x in c[:3]]
    if len(vals) != 3:
        raise ValueError("colour needs 3 numbers")
    vals = list(_desat(vals, desat_amt))
    k = min(1.0, limit / max(1.0, sum(vals) / 3))
    return tuple(int(x * k) for x in vals)


def clean(spec):
    ds = float((theme().get("sakuga") or {}).get("desaturate_arena", 0.45))
    layers = [
        {
            "kind": l["kind"],
            "color": _rgb(l["color"], 150, ds),
            "height": max(0.05, min(0.75, float(l.get("height", 0.35)))),
            "count": max(1, min(80, int(l.get("count", 8)))),
            "speed": max(-150, min(150, int(l.get("speed", 0)))),
        }
        for l in spec.get("layers", [])
        if l.get("kind") in KINDS
    ][:5]
    if not layers:
        raise ValueError("no usable layers")
    return {
        "sky_top": _rgb(spec["sky_top"], 60, ds),
        "sky_bottom": _rgb(spec["sky_bottom"], 92, ds),
        "floor": _rgb(spec["floor"], 55, ds),
        "weather": spec.get("weather") if spec.get("weather") in WEATHERS else "ash",
        "wireframe": bool(spec.get("wireframe", True)),
        "cracks": bool(spec.get("cracks", True)),
        "layers": layers,
    }


def _load_specs():
    out = {}
    for name, spec in (jload(CONFIG / "arenas.json", {}) or {}).items():
        try:
            out[name] = clean(spec)
        except (KeyError, TypeError, ValueError):
            print(f"[dojo] skipped bad arena {name}", flush=True)
    return out


SPECS = _load_specs()
ARENAS = list(dict.fromkeys([n for n in BUILTIN if n in SPECS] + list(SPECS.keys()))) or BUILTIN


def pick(name, seed="dojo"):
    if name in SPECS:
        return name
    pool = list(SPECS.keys()) or BUILTIN
    return pool[zlib.crc32(str(seed).encode()) % len(pool)]


def _draw_wire_cube(d, cx, cy, sz, rot_y, rot_x, col, width=2):
    """Project a simple rotating 3D wireframe slab (Red vs Black spatial background feel)."""
    pts = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz_ in (-1, 1):
                x, y, z = sx * sz, sy * sz * 0.45, sz_ * sz * 0.65
                # Rotate Y
                x1 = x * math.cos(rot_y) - z * math.sin(rot_y)
                z1 = x * math.sin(rot_y) + z * math.cos(rot_y)
                # Rotate X
                y2 = y * math.cos(rot_x) - z1 * math.sin(rot_x)
                z2 = y * math.sin(rot_x) + z1 * math.cos(rot_x)
                f = 420.0 / max(120.0, 420.0 + z2)
                pts.append((cx + x1 * f, cy + y2 * f))
    edges = [
        (0, 1), (2, 3), (4, 5), (6, 7),
        (0, 2), (1, 3), (4, 6), (5, 7),
        (0, 4), (1, 5), (2, 6), (3, 7),
    ]
    for a, b in edges:
        d.line([pts[a], pts[b]], fill=col, width=width)


def _draw_layer(d, l, r, W, H, gy, px, t):
    col, h, n = l["color"], gy * l["height"], l["count"]
    kind = l["kind"]
    if kind == "orb":
        s = h / 2
        ox, oy = W * 0.56 + px * 0.25, gy * 0.34
        # subtle halo ring + flat moon/sun disc
        halo = tuple(min(255, int(c * 0.45 + 22)) for c in col)
        d.ellipse([ox - s * 1.18, oy - s * 1.18, ox + s * 1.18, oy + s * 1.18], outline=halo, width=3)
        d.ellipse([ox - s, oy - s, ox + s, oy + s], fill=col)
        return
    if kind == "particles":
        for _ in range(n):
            x = (r.randint(0, W) + px * 0.5) % W
            y = (r.randint(0, gy) + t * l["speed"]) % gy
            sz = r.randint(2, 6)
            d.ellipse([x, y, x + sz, y + sz], fill=col)
        return
    if kind == "grid_floor":
        horizon = int(gy * 0.86)
        vx = W * 0.5 + px * 0.4
        for i in range(-8, 9):
            bx = W * 0.5 + i * (W / 6.5) + px * 1.1
            d.line([(vx, horizon), (bx, gy + 12)], fill=col, width=2)
        for j in range(1, 5):
            yy = horizon + (gy - horizon) * (j / 5.0) ** 1.4
            d.line([(0, yy), (W, yy)], fill=col, width=2)
        return
    step = (W + 240) / max(1, n)
    for i in range(n):
        x = -120 + step * (i + 0.5) + px
        v = h * r.uniform(0.62, 1.0)
        if kind == "buildings":
            d.rectangle([x - step * 0.43, gy - v, x + step * 0.43, gy], fill=col)
            # sparse dim window slits
            wc = tuple(min(255, c + 36) for c in col)
            for wy in range(int(gy - v + 22), int(gy - 28), 46):
                if r.random() < 0.35:
                    d.rectangle([x - 10, wy, x + 10, wy + 12], fill=wc)
        elif kind == "mountains":
            d.polygon([(x - step * 1.05, gy), (x, gy - v), (x + step * 1.05, gy)], fill=col)
        elif kind == "trees":
            d.rectangle([x - 8, gy - v * 0.6, x + 8, gy], fill=col)
            d.polygon([(x - v * 0.3, gy - v * 0.45), (x, gy - v), (x + v * 0.3, gy - v * 0.45)], fill=col)
        elif kind == "pillars":
            pw = max(18, int(step * 0.16))
            d.rectangle([x - pw, gy - v, x + pw, gy], fill=col)
            d.rectangle([x - pw * 1.45, gy - v - 18, x + pw * 1.45, gy - v], fill=col)
            edge = tuple(min(255, c + 24) for c in col)
            d.line([(x - pw, gy - v), (x - pw, gy)], fill=edge, width=2)
        elif kind == "hills":
            d.pieslice([x - step, gy - v * 0.7, x + step, gy + v * 0.7], 180, 360, fill=col)
        elif kind == "beams":
            d.line([(x, 0), (x + h * 0.22, gy)], fill=col, width=4)


def _draw_weather(d, weather, W, H, gy, t, seed_key):
    if weather == "none":
        return
    r = random.Random(f"w-{seed_key}")
    if weather == "rain":
        col = (145, 152, 168)
        for _ in range(42):
            x = (r.randint(0, W + 200) - t * 220) % (W + 100) - 50
            y = (r.randint(0, H) + t * 1450) % (gy + 120)
            d.line([(x, y), (x - 16, y + 54)], fill=col, width=2)
    elif weather == "ash":
        col = (140, 142, 150)
        for _ in range(28):
            x = (r.randint(0, W) + math.sin(t * 1.4 + r.random() * 6) * 28) % W
            y = (r.randint(0, gy) - t * r.randint(25, 65)) % gy
            sz = r.randint(2, 5)
            d.ellipse([x, y, x + sz, y + sz], fill=col)
    elif weather == "sparks":
        col = (195, 198, 210)
        for _ in range(22):
            x = (r.randint(0, W) + t * r.choice([-45, 45])) % W
            y = (r.randint(0, gy) - t * r.randint(55, 120)) % gy
            d.line([(x, y), (x + 2, y + 12)], fill=col, width=2)


def draw_cracks(d, cx, gy, strength, col):
    """Subtle persistent ground fracture radiating under heavy impact / crater_down."""
    if strength <= 0.05:
        return
    r = random.Random(int(cx // 30))
    rays = 7
    for i in range(rays):
        ang = (i / rays) * math.pi + r.uniform(-0.2, 0.2)
        ln = (55 + 150 * strength) * r.uniform(0.65, 1.15)
        mx = cx + math.cos(ang) * ln * 0.52 + r.uniform(-12, 12)
        my = gy + 12 + math.sin(ang) * ln * 0.16
        ex = cx + math.cos(ang) * ln
        ey = gy + 14 + math.sin(ang) * ln * 0.24
        d.line([(cx, gy + 10), (mx, my), (ex, ey)], fill=col, width=3)


def draw(d, name, W, H, gy, dx, t, crack_pos=None, crack_strength=0.0):
    spec = SPECS.get(name) or SPECS.get(next(iter(SPECS))) if SPECS else None
    if spec is None:
        top, low, floor, weather, wire, cracks, layers = (16, 18, 24), (54, 58, 68), (24, 26, 32), "ash", True, True, []
    else:
        top, low, floor = spec["sky_top"], spec["sky_bottom"], spec["floor"]
        weather, wire, cracks, layers = spec["weather"], spec["wireframe"], spec["cracks"], spec["layers"]

    # Smooth vertical sky gradient
    band = 10
    for y in range(0, gy + band, band):
        k = min(1.0, y / max(1, gy))
        c = tuple(int(a + (b - a) * k) for a, b in zip(top, low))
        d.rectangle([0, y, W, y + band], fill=c)

    # Parallax background layers
    r = random.Random(name)
    px = -dx * 0.30
    for layer in layers:
        _draw_layer(d, layer, r, W, H, gy, px, t)

    # Subtle 3D wireframe monolith blocks drifting in perspective (Dojo depth trick)
    if wire:
        wc = tuple(min(255, int(c + 26)) for c in low)
        _draw_wire_cube(d, W * 0.20 + px * 0.55, gy * 0.44 + math.sin(t * 0.8) * 14, 72, t * 0.45, 0.35, wc, 2)
        _draw_wire_cube(d, W * 0.82 + px * 0.55, gy * 0.36 + math.cos(t * 0.7) * 12, 58, -t * 0.38, -0.28, wc, 2)

    # Ground plane + crisp perspective slab lines
    d.rectangle([0, gy + 8, W, H], fill=floor)
    ridge = tuple(min(255, c + 65) for c in floor)
    d.line([(0, gy + 8), (W, gy + 8)], fill=ridge, width=4)
    slab_col = tuple(min(255, c + 22) for c in floor)
    for i in range(-5, 6):
        top_x = W * 0.5 + i * 160 + px * 0.8
        bot_x = W * 0.5 + i * 320 + px * 1.4
        d.line([(top_x, gy + 8), (bot_x, H)], fill=slab_col, width=2)

    if cracks and crack_pos is not None and crack_strength > 0:
        draw_cracks(d, crack_pos, gy, crack_strength, ridge)

    _draw_weather(d, weather, W, H, gy, t, name)
