"""Agent 4 - Dojo Sakuga Motion Renderer (Pillow + NumPy -> FFmpeg pipe).

Input : script.json, timing.json, beats.json (optional), config/brand_theme.json, config/story.json
Output: work/<id>/visual.mp4 (1080x1920 @ 30fps vertical or 1920x1080 @ 30fps landscape)

Upgrades over v1:
  - 32 poses incl. combo_flurry, uppercut, roundhouse, clash, parry, beam_clash, crater_down, rise_up,
    closeup_face, closeup_fist.
  - Hand-locked weapons (katana, greatsword, scythe, twin_daggers, chain_whip, staff, gauntlets).
  - All 16 rival accessories + shadow_core rim lighting + multi-segment flowing scarf physics.
  - 2-frame pure B&W radial speedline impact inversions.
  - 3-frame hitstop freeze on heavy contact strikes with damped camera shake.
  - Tapered curved smear arcs + dash ghost afterimages + ground cracks + beat-synced camera pulse.
  - High-detail manga-ink close-up cut-in panels for defeat/realization scenes.
  - Top Versus HUD + RPG "+ SKILL LEARNED" unlock card.
"""
import functools
import math
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import arenas
from .common import DATA, ROOT, jload, log, story, theme, workdir
from .fighters import get_hero, get_rival

W, H, FPS = 1080, 1920, 30
GROUND_Y = 1140
HUD_Y = 0.095
TITLE_Y = 0.165
CAPTION_Y = 0.68
CX = 500
BASE_SCALE = {1: 0.96, 2: 0.80}
SLOTS_X = {1: [500], 2: [275, 725]}
ZOOM_RANGE = {1: 0.16, 2: 0.11}


def _theme_caption_y():
    try:
        cap = (theme().get("captions") or {})
        return max(0.35, min(0.74, float(cap.get("y_center", 0.68))))
    except Exception:
        return 0.68


def set_layout(landscape=False):
    global W, H, GROUND_Y, HUD_Y, TITLE_Y, CAPTION_Y, CX, BASE_SCALE, SLOTS_X
    if landscape:
        W, H, GROUND_Y, HUD_Y, TITLE_Y, CAPTION_Y, CX = 1920, 1080, 815, 0.06, 0.145, 0.89, 960
        BASE_SCALE = {1: 0.92, 2: 0.86}
        SLOTS_X = {1: [960], 2: [590, 1330]}
    else:
        W, H, GROUND_Y, HUD_Y, TITLE_Y, CAPTION_Y, CX = 1080, 1920, 1140, 0.095, 0.165, _theme_caption_y(), 500
        BASE_SCALE = {1: 0.96, 2: 0.80}
        SLOTS_X = {1: [500], 2: [275, 725]}


# ---------- utils ----------
def hexc(s):
    s = str(s or "#FFFFFF").lstrip("#")
    if len(s) != 6:
        return (255, 255, 255)
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    t = max(0.0, min(1.0, float(t)))
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def ease(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def ease_out(p):
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def lerp(a, b, t):
    return a + (b - a) * t


FONT_FALLBACKS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/GoogleSans-Regular.ttf",
]


@functools.lru_cache(maxsize=96)
def font(size, path=None):
    size = max(10, int(size))
    cands = ([str(ROOT / path)] if path else []) + FONT_FALLBACKS
    for c in cands:
        if Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def tline(d, a, b, w, col):
    w = max(2, int(w))
    d.line([a, b], fill=col, width=w)
    r = w / 2.0
    for x, y in (a, b):
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)


# ---------- poses (hip=(0,0), ground at y=260, facing right) ----------
BASE = dict(
    neck=(0, -210), head=(0, -290), hip=(0, 0),
    elbow_l=(-70, -130), hand_l=(-90, -50),
    elbow_r=(70, -130), hand_r=(90, -50),
    knee_l=(-38, 130), foot_l=(-48, 260),
    knee_r=(38, 130), foot_r=(48, 260),
)


def P(**kw):
    d = dict(BASE)
    d.update(kw)
    return d


_run_a = P(
    neck=(42, -198), head=(62, -274),
    knee_l=(82, 82), foot_l=(16, 212), knee_r=(-58, 138), foot_r=(-128, 248),
    elbow_l=(78, -142), hand_l=(132, -88), elbow_r=(-76, -138), hand_r=(-126, -78),
)
_swap = {"l": "r", "r": "l"}
_run_b = {(k[:-1] + _swap[k[-1]] if k[-1] in "lr" else k): v for k, v in _run_a.items()}
_up = dict(head=(0, -300), elbow_l=(-110, -230), hand_l=(-135, -345), elbow_r=(110, -230), hand_r=(135, -345))

POSES = {
    "idle": P(),
    "guard": P(
        neck=(22, -206), head=(32, -284),
        elbow_l=(65, -148), hand_l=(118, -215),
        elbow_r=(-15, -148), hand_r=(45, -225),
        knee_l=(-55, 135), foot_l=(-95, 260), knee_r=(62, 132), foot_r=(88, 260),
    ),
    "dash": P(
        neck=(95, -172), head=(130, -238),
        elbow_l=(-62, -155), hand_l=(-148, -135),
        elbow_r=(118, -162), hand_r=(185, -178),
        knee_l=(-90, 128), foot_l=(-175, 250), knee_r=(90, 128), foot_r=(62, 260),
    ),
    "run_a": _run_a,
    "run_b": _run_b,
    "jump": P(
        knee_l=(-90, 58), foot_l=(-40, 148), knee_r=(82, 48), foot_r=(62, 158),
        elbow_l=(-115, -215), hand_l=(-152, -268), elbow_r=(110, -210), hand_r=(155, -262),
    ),
    "punch": P(
        neck=(48, -198), head=(70, -272),
        elbow_r=(158, -182), hand_r=(268, -190),
        elbow_l=(-65, -150), hand_l=(-18, -222),
        knee_l=(-75, 132), foot_l=(-122, 260), knee_r=(82, 128), foot_r=(108, 260),
    ),
    "uppercut": P(
        neck=(28, -218), head=(35, -298),
        elbow_r=(92, -248), hand_r=(118, -365),
        elbow_l=(-68, -138), hand_l=(-105, -205),
        knee_l=(-70, 130), foot_l=(-108, 260), knee_r=(70, 118), foot_r=(88, 256),
    ),
    "kick": P(
        neck=(-48, -195), head=(-72, -270),
        knee_r=(118, -18), foot_r=(248, -72), foot_l=(-44, 260),
        elbow_l=(-92, -168), hand_l=(-150, -185), elbow_r=(28, -172), hand_r=(52, -218),
    ),
    "roundhouse": P(
        neck=(-82, -180), head=(-115, -245),
        knee_r=(132, -88), foot_r=(262, -175),
        knee_l=(-28, 128), foot_l=(-52, 260),
        elbow_l=(-128, -132), hand_l=(-175, -80), elbow_r=(-22, -185), hand_r=(35, -238),
    ),
    "slash": P(
        neck=(42, -196), head=(58, -274),
        elbow_r=(132, -152), hand_r=(206, -96),
        elbow_l=(-62, -148), hand_l=(-108, -195),
        knee_l=(-78, 132), foot_l=(-122, 260), knee_r=(84, 128), foot_r=(112, 260),
    ),
    "combo_flurry": P(
        neck=(55, -196), head=(78, -270),
        elbow_r=(162, -185), hand_r=(265, -188),
        elbow_l=(96, -155), hand_l=(192, -148),
        knee_l=(-74, 132), foot_l=(-128, 260), knee_r=(84, 125), foot_r=(108, 260),
    ),
    "clash": P(
        neck=(45, -198), head=(62, -275),
        elbow_r=(138, -205), hand_r=(218, -235),
        elbow_l=(-45, -145), hand_l=(32, -200),
        knee_l=(-78, 134), foot_l=(-132, 260), knee_r=(78, 132), foot_r=(106, 260),
    ),
    "parry": P(
        neck=(-18, -206), head=(-26, -284),
        elbow_r=(102, -220), hand_r=(152, -310),
        elbow_l=(-68, -148), hand_l=(-110, -185),
        knee_l=(-64, 135), foot_l=(-102, 260), knee_r=(66, 130), foot_r=(94, 260),
    ),
    "block": P(
        neck=(-12, -205), head=(-18, -282),
        elbow_l=(72, -150), hand_l=(62, -272), elbow_r=(104, -140), hand_r=(78, -264),
        knee_l=(-68, 135), foot_l=(-102, 260), knee_r=(58, 132), foot_r=(82, 260),
    ),
    "power": P(
        head=(0, -305),
        elbow_l=(-125, -112), hand_l=(-156, -16),
        elbow_r=(125, -112), hand_r=(156, -16),
        knee_l=(-88, 122), foot_l=(-138, 260), knee_r=(88, 122), foot_r=(138, 260),
    ),
    "blast": P(
        neck=(28, -202), head=(40, -282),
        elbow_r=(118, -182), hand_r=(212, -185),
        elbow_l=(48, -142), hand_l=(192, -160),
        knee_l=(-80, 130), foot_l=(-124, 260), knee_r=(78, 125), foot_r=(108, 260),
    ),
    "beam_clash": P(
        neck=(38, -202), head=(54, -278),
        elbow_r=(126, -182), hand_r=(218, -188),
        elbow_l=(58, -140), hand_l=(196, -168),
        knee_l=(-92, 128), foot_l=(-145, 260), knee_r=(86, 122), foot_r=(118, 260),
    ),
    "hit": P(
        neck=(-82, -186), head=(-130, -245),
        elbow_l=(-145, -200), hand_l=(-198, -262),
        elbow_r=(20, -230), hand_r=(74, -302),
        knee_l=(-45, 128), foot_l=(-85, 260), knee_r=(82, 102), foot_r=(138, 205),
    ),
    "knockback": P(
        hip=(0, -40), neck=(-155, -110), head=(-225, -135),
        elbow_l=(-120, -210), hand_l=(-92, -295),
        elbow_r=(-70, -20), hand_r=(10, -45),
        knee_l=(112, 22), foot_l=(210, 75), knee_r=(95, -55), foot_r=(188, -18),
    ),
    "crater_down": P(
        hip=(0, 208), neck=(-172, 198), head=(-252, 192),
        elbow_l=(-145, 250), hand_l=(-88, 258),
        elbow_r=(-108, 152), hand_r=(-32, 178),
        knee_l=(92, 182), foot_l=(185, 258), knee_r=(82, 248), foot_r=(196, 260),
    ),
    "down": P(
        hip=(0, 215), neck=(-170, 200), head=(-250, 190),
        elbow_l=(-150, 250), hand_l=(-90, 258),
        elbow_r=(-110, 160), hand_r=(-40, 190),
        knee_l=(90, 180), foot_l=(180, 258), knee_r=(80, 250), foot_r=(190, 260),
    ),
    "rise_up": P(
        hip=(0, 88), neck=(48, -108), head=(65, -185),
        elbow_l=(-28, -22), hand_l=(8, 72),
        elbow_r=(95, -24), hand_r=(135, 256),
        knee_l=(72, 145), foot_l=(86, 260), knee_r=(-65, 232), foot_r=(-148, 258),
    ),
    "point": P(elbow_r=(100, -170), hand_r=(200, -215)),
    "shock": P(**_up, knee_l=(-52, 130), foot_l=(-75, 260), knee_r=(52, 130), foot_r=(75, 260)),
    "celebrate": P(**_up, knee_l=(-65, 125), foot_l=(-105, 255), knee_r=(65, 125), foot_r=(105, 255)),
    "think": P(elbow_r=(60, -150), hand_r=(25, -255), elbow_l=(-30, -120), hand_l=(40, -130)),
    "shrug": P(elbow_l=(-115, -150), hand_l=(-160, -205), elbow_r=(115, -150), hand_r=(160, -205)),
    "sad": P(head=(0, -272), neck=(0, -205), elbow_l=(-60, -100), hand_l=(-55, -20), elbow_r=(60, -100), hand_r=(55, -20)),
    "facepalm": P(elbow_r=(85, -165), hand_r=(15, -290)),
    "wave": P(elbow_r=(110, -200), hand_r=(150, -290)),
}
ATTACKS = ("punch", "uppercut", "kick", "roundhouse", "slash", "combo_flurry", "clash")
HEAVY_POSES = ("clash", "uppercut", "roundhouse", "blast", "beam_clash", "crater_down", "knockback")


def mirror(p):
    return {j: (-x, y) for j, (x, y) in p.items()}


def pose_at(name, t):
    if name == "run":
        k = (math.sin(t * math.tau / 0.34) + 1) / 2
        a, b = POSES["run_a"], POSES["run_b"]
        return {j: (lerp(a[j][0], b[j][0], k), lerp(a[j][1], b[j][1], k)) for j in a}
    p = dict(POSES.get(name, POSES["idle"]))
    if name == "combo_flurry":
        cyc = math.sin(t * 38.0)
        p["hand_r"] = (225 + 65 * cyc, -195 + 24 * math.cos(t * 27.0))
        p["hand_l"] = (210 - 65 * cyc, -150 - 22 * math.cos(t * 29.0))
    elif name == "wave":
        p["hand_r"] = (150 + 35 * math.sin(t * 11), -290)
    elif name == "rise_up":
        # subtle breathing tremor
        p["head"] = (p["head"][0], p["head"][1] + math.sin(t * 6.0) * 5)
    return p


def blend(a, b, k):
    return {j: (lerp(a[j][0], b[j][0], k), lerp(a[j][1], b[j][1], k)) for j in a}


# ---------- camera ----------
def camera(kind, tl, dur, rng, n, beat_pulse=0.0):
    p = tl / max(dur, 0.01)
    zr = ZOOM_RANGE[n]
    bp = beat_pulse * 0.028
    if kind == "zoom_in":
        return 1.0 + zr * ease(p) + bp, 0, 0
    if kind == "zoom_out":
        return 1.0 + zr * (1 - ease(p)) + bp, 0, 0
    if kind in ("shake", "dutch_shake"):
        amp = (38 if kind == "dutch_shake" else 28) * max(0.0, 1 - tl / 0.36)
        return 1.0 + zr * 0.52 + bp, rng.uniform(-amp, amp), rng.uniform(-amp, amp)
    if kind == "pan":
        return 1.0 + zr * 0.4 + bp, -72 + 144 * ease(p), 0
    return 1.0 + bp, 0, 0


# ---------- FX ----------
def draw_aura(d, x, gy, k, col, bg, t, tier=1):
    count = 12 + min(12, tier * 4)
    for i in range(count):
        ph = (t * (1.8 + 0.15 * tier) + i * 0.33) % 1.0
        px = x + math.sin(i * 2.5 + t * 2.0) * (130 + tier * 18) * k * (1 - ph * 0.4)
        py = gy - ph * (560 + tier * 45) * k
        d.line([(px, py), (px, py - 88 * k * (1 - ph))], fill=mix(bg, col, 0.95 - ph * 0.55), width=max(3, int((10 + tier * 2) * k)))
    r = (165 + 24 * math.sin(t * 20)) * k
    d.ellipse([x - r, gy - r * 0.22, x + r, gy + r * 0.22], outline=col, width=max(4, int(9 * k)))
    if tier >= 2:
        r2 = r * 1.28
        d.ellipse([x - r2, gy - r2 * 0.20, x + r2, gy + r2 * 0.20], outline=mix(bg, col, 0.5), width=max(2, int(5 * k)))


def draw_smear_arc(d, ox, oy, rad, toward, k, col, a_span=125):
    """Tapered curved smear polygon mimicking hand-drawn sakuga speed blur."""
    a0 = math.radians(-70 if toward > 0 else 110)
    a1 = math.radians((-70 + a_span) if toward > 0 else (110 + a_span))
    outer, inner = [], []
    steps = 12
    for i in range(steps + 1):
        u = i / steps
        ang = lerp(a0, a1, u)
        thk = math.sin(u * math.pi) * 38 * k
        outer.append((ox + math.cos(ang) * (rad + thk * 0.65), oy + math.sin(ang) * (rad + thk * 0.65)))
        inner.append((ox + math.cos(ang) * max(10, rad - thk * 0.75), oy + math.sin(ang) * max(10, rad - thk * 0.75)))
    poly = outer + list(reversed(inner))
    d.polygon(poly, fill=col)
    # crisp inner white core edge
    d.line(outer[2:-2], fill=(255, 255, 255), width=max(2, int(5 * k)))


def draw_beam(d, x, y, toward, tl, k, col, clash_mode=False):
    max_len = (W * 0.26) if clash_mode else min(W, 2600 * max(0.05, tl))
    end = x + toward * max_len
    pulse = 1.0 + 0.14 * math.sin(tl * 75)
    for width, c in ((108, mix((0, 0, 0), col, 0.58)), (68, col), (26, (255, 255, 255))):
        tline(d, (x, y), (end, y), max(4, int(width * k * pulse)), c)
    if clash_mode:
        r = (58 + 18 * math.sin(tl * 60)) * k
        d.ellipse([end - r, y - r, end + r, y + r], fill=col)
        d.ellipse([end - r * 0.55, y - r * 0.55, end + r * 0.55, y + r * 0.55], fill=(255, 255, 255))


def draw_speed_lines(d, x, y, toward, k, col, fr, count=10):
    r = random.Random(fr)
    for _ in range(count):
        sx = x - toward * r.randint(70, 310) * k
        sy = y + r.randint(-270, 210) * k
        ln = r.randint(65, 210) * k
        d.line([(sx, sy), (sx - toward * ln, sy)], fill=col, width=max(2, int(5 * k)))


def draw_impact_star(d, x, y, tl, k, col):
    if tl > 0.34:
        return
    r = (48 + 520 * tl) * k
    for i in range(12):
        a = i * math.tau / 12
        inner = r * (0.30 if i % 2 == 0 else 0.52)
        d.line(
            [(x + math.cos(a) * inner, y + math.sin(a) * inner),
             (x + math.cos(a) * r, y + math.sin(a) * r)],
            fill=(255, 255, 255) if i % 2 == 0 else col,
            width=max(3, int((11 if i % 2 == 0 else 7) * k)),
        )


def make_impact_flash(img, cx, cy, frame_idx):
    """Pure black-and-white radial speedlines + silhouette inversion (classic 2-frame sakuga punch!)."""
    gray = img.convert("L")
    inv = ImageOps.invert(gray)
    # High contrast threshold for stark ink feel
    bw = inv.point(lambda p: 255 if p > 118 else 0).convert("RGB")
    d = ImageDraw.Draw(bw)
    r = random.Random(frame_idx * 97 + 13)
    diag = math.hypot(W, H)
    for i in range(38):
        ang = (i / 38.0) * math.tau + r.uniform(-0.04, 0.04)
        inner = r.uniform(95, 230)
        x0, y0 = cx + math.cos(ang) * inner, cy + math.sin(ang) * inner
        x1, y1 = cx + math.cos(ang) * diag, cy + math.sin(ang) * diag
        d.line([(x0, y0), (x1, y1)], fill=(0, 0, 0) if i % 2 == 0 else (255, 255, 255), width=r.randint(3, 14))
    return bw


# ---------- accessories & weapons ----------
def draw_weapon(d, weapon, T, pose, toward, k, col, sec, t):
    if not weapon or weapon == "none":
        return
    hx, hy = T(pose["hand_r"])
    lw = max(4, int(9 * k))
    if weapon == "katana":
        tip = (hx + toward * 245 * k, hy - 145 * k)
        tline(d, (hx - toward * 32 * k, hy + 18 * k), (hx, hy), int(lw * 1.1), (40, 40, 46))
        tline(d, (hx, hy), tip, max(4, int(8 * k)), sec)
        d.line([(hx, hy), tip], fill=(255, 255, 255), width=max(2, int(3 * k)))
    elif weapon == "greatsword":
        tip = (hx + toward * 265 * k, hy - 175 * k)
        dx, dy = tip[0] - hx, tip[1] - hy
        nx, ny = -dy * 0.09, dx * 0.09
        poly = [(hx - nx, hy - ny), (hx + nx, hy + ny), (tip[0] + nx * 0.4, tip[1] + ny * 0.4),
                (tip[0] + toward * 38 * k, tip[1] - 24 * k), (tip[0] - nx * 0.4, tip[1] - ny * 0.4)]
        d.polygon(poly, fill=mix((30, 30, 36), col, 0.5), outline=sec)
        d.line([(hx, hy), tip], fill=(255, 255, 255), width=max(2, int(4 * k)))
    elif weapon == "scythe":
        top = (hx + toward * 85 * k, hy - 255 * k)
        bot = (hx - toward * 75 * k, hy + 185 * k)
        tline(d, bot, top, max(4, int(8 * k)), sec)
        blade = [top, (top[0] + toward * 165 * k, top[1] + 10 * k), (top[0] + toward * 135 * k, top[1] + 95 * k),
                 (top[0] + toward * 55 * k, top[1] + 45 * k)]
        d.polygon(blade, fill=col, outline=(255, 255, 255))
    elif weapon == "twin_daggers":
        for hk in ("hand_r", "hand_l"):
            px, py = T(pose[hk])
            tline(d, (px, py), (px + toward * 105 * k, py - 58 * k), max(4, int(8 * k)), sec)
            d.line([(px, py), (px + toward * 105 * k, py - 58 * k)], fill=col, width=max(2, int(3 * k)))
    elif weapon == "chain_whip":
        pts = [(hx, hy)]
        for s in range(1, 7):
            u = s / 6.0
            pts.append((hx + toward * (250 * u * k), hy + math.sin(u * 5.0 + t * 14.0) * 55 * k - 35 * u * k))
        d.line(pts, fill=sec, width=max(3, int(6 * k)))
        ex, ey = pts[-1]
        d.ellipse([ex - 16 * k, ey - 16 * k, ex + 16 * k, ey + 16 * k], fill=col, outline=(255, 255, 255), width=2)
    elif weapon == "staff":
        tline(d, (hx - toward * 95 * k, hy + 180 * k), (hx + toward * 115 * k, hy - 225 * k), max(4, int(9 * k)), sec)
        ox, oy = hx + toward * 115 * k, hy - 225 * k
        d.ellipse([ox - 20 * k, oy - 20 * k, ox + 20 * k, oy + 20 * k], outline=col, width=max(3, int(6 * k)))
    elif weapon == "gauntlets":
        for hk in ("hand_r", "hand_l"):
            px, py = T(pose[hk])
            r_ = 28 * k
            d.ellipse([px - r_, py - r_, px + r_, py + r_], fill=col, outline=sec, width=max(3, int(5 * k)))


def draw_face(d, c, r, emo, line_col, eye_col, w, talk, t):
    cx, cy = c
    ex, ey, er = 0.34 * r, -0.10 * r, max(3, 0.11 * r)
    lw = max(3, w // 2)
    # Subtle glow halo around eyes
    for sx in (-1, 1):
        d.ellipse([cx + sx * ex - er * 1.9, cy + ey - er * 1.9, cx + sx * ex + er * 1.9, cy + ey + er * 1.9],
                  fill=mix((14, 15, 18), eye_col, 0.35))
        if emo == "shock":
            R = 0.22 * r
            d.ellipse([cx + sx * ex - R, cy + ey - R, cx + sx * ex + R, cy + ey + R], outline=eye_col, width=lw)
        d.ellipse([cx + sx * ex - er, cy + ey - er, cx + sx * ex + er, cy + ey + er], fill=eye_col)

    def brow(x0, y0, x1, y1):
        d.line([(cx + x0 * r, cy + y0 * r), (cx + x1 * r, cy + y1 * r)], fill=line_col, width=lw)

    if emo in ("determined", "angry"):
        brow(-0.62, -0.44, -0.12, -0.22)
        brow(0.62, -0.44, 0.12, -0.22)
    elif emo == "sad":
        brow(-0.60, -0.28, -0.18, -0.46)
        brow(0.60, -0.28, 0.18, -0.46)
    elif emo == "think":
        brow(0.14, -0.50, 0.58, -0.36)

    if talk:
        h = (0.10 + 0.24 * abs(math.sin(t * 14))) * r
        d.ellipse([cx - 0.18 * r, cy + 0.32 * r, cx + 0.18 * r, cy + 0.32 * r + h * 1.4], outline=line_col, width=lw)
    elif emo == "happy":
        d.arc([cx - 0.34 * r, cy + 0.12 * r, cx + 0.34 * r, cy + 0.56 * r], 15, 165, fill=line_col, width=lw)
    elif emo == "sad":
        d.arc([cx - 0.28 * r, cy + 0.44 * r, cx + 0.28 * r, cy + 0.78 * r], 195, 345, fill=line_col, width=lw)
    else:
        brow(-0.26, 0.44, 0.26, 0.44)


def draw_accessory(d, acc, T, pose, hc, r, w, ac, sec, bg, t, k, toward=1, aura_tier=1):
    n = T(pose["neck"])
    if acc == "scarf":
        # Multi-segment whip scarf (longer & sharper with hero aura_tier)
        tline(d, (n[0] - 48 * k, n[1] + 6 * k), (n[0] + 48 * k, n[1] + 6 * k), int(w * 1.15), ac)
        segs = 3 + min(2, aura_tier - 1)
        px, py = n[0] - toward * 24 * k, n[1] + 8 * k
        for i in range(1, segs + 1):
            nx = px - toward * (48 * k)
            ny = py + (28 + math.sin(t * 9.5 + i * 1.1) * 18) * k
            tline(d, (px, py), (nx, ny), max(4, int(w * (0.88 - i * 0.10))), ac)
            px, py = nx, ny
    elif acc == "crown":
        by = hc[1] - r * 0.86
        pts = [(hc[0] - r * 0.65, by), (hc[0] - r * 0.52, by - r * 0.68), (hc[0] - r * 0.2, by - r * 0.25),
               (hc[0], by - r * 0.92), (hc[0] + r * 0.2, by - r * 0.25), (hc[0] + r * 0.52, by - r * 0.68),
               (hc[0] + r * 0.65, by)]
        d.polygon(pts, fill=ac, outline=sec)
    elif acc == "horns":
        for sx in (-1, 1):
            pts = [(hc[0] + sx * r * 0.45, hc[1] - r * 0.65),
                   (hc[0] + sx * r * 1.15, hc[1] - r * 1.55),
                   (hc[0] + sx * r * 0.72, hc[1] - r * 0.35)]
            d.polygon(pts, fill=ac, outline=sec)
    elif acc == "clock_halo":
        R = r * 1.65
        d.ellipse([hc[0] - R, hc[1] - R, hc[0] + R, hc[1] + R], outline=ac, width=max(3, int(5 * k)))
        a1, a2 = t * 2.8, t * 0.45
        d.line([(hc[0], hc[1]), (hc[0] + math.sin(a1) * R * 0.82, hc[1] - math.cos(a1) * R * 0.82)], fill=sec, width=max(3, int(4 * k)))
        d.line([(hc[0], hc[1]), (hc[0] + math.sin(a2) * R * 0.52, hc[1] - math.cos(a2) * R * 0.52)], fill=ac, width=max(3, int(5 * k)))
    elif acc == "halo_rings":
        for j, rr in enumerate((1.5, 1.9)):
            R = r * rr
            dy = math.sin(t * 3 + j * 1.5) * 8 * k
            d.ellipse([hc[0] - R, hc[1] - R * 0.34 + dy, hc[0] + R, hc[1] + R * 0.34 + dy], outline=ac if j == 0 else sec, width=max(2, int(4 * k)))
    elif acc == "shards":
        for i in range(5):
            a = t * 1.9 + i * math.tau / 5
            sx, sy = hc[0] + math.cos(a) * r * 1.65, hc[1] + math.sin(a) * r * 1.15
            d.polygon([(sx, sy - 14 * k), (sx + 10 * k, sy), (sx, sy + 14 * k), (sx - 10 * k, sy)], fill=ac if i % 2 == 0 else sec)
    elif acc == "hood":
        d.pieslice([hc[0] - r * 1.25, hc[1] - r * 1.25, hc[0] + r * 1.25, hc[1] + r * 1.25], 165, 375, fill=mix(bg, ac, 0.35), outline=ac, width=max(3, int(5 * k)))
    elif acc == "blindfold":
        d.rectangle([hc[0] - r * 1.05, hc[1] - r * 0.28, hc[0] + r * 1.05, hc[1] + r * 0.08], fill=sec)
        tline(d, (hc[0] - toward * r, hc[1] - r * 0.1), (hc[0] - toward * r * 1.8, hc[1] + r * 0.45 + math.sin(t * 8) * 10 * k), max(3, int(6 * k)), sec)
    elif acc == "mask":
        d.polygon([(hc[0] - r * 0.72, hc[1] - r * 0.12), (hc[0] + r * 0.72, hc[1] - r * 0.12),
                   (hc[0] + r * 0.48, hc[1] + r * 0.78), (hc[0], hc[1] + r * 0.96), (hc[0] - r * 0.48, hc[1] + r * 0.78)],
                  fill=sec, outline=ac)
    elif acc == "cape":
        sw = math.sin(t * 5.0) * 28 * k
        d.polygon([n, (n[0] - toward * 165 * k + sw, n[1] + 295 * k), (n[0] - toward * 45 * k, n[1] + 255 * k)],
                  fill=mix(bg, ac, 0.45), outline=ac)
    elif acc == "chains":
        for off in (-35, 35):
            tline(d, (n[0] + off * k, n[1] + 15 * k), (n[0] - off * k, n[1] + 140 * k), max(3, int(6 * k)), sec)
    elif acc == "glasses":
        lw = max(3, w // 2)
        for sx in (-1, 1):
            x, y, rr = hc[0] + sx * 0.36 * r, hc[1] - 0.10 * r, 0.24 * r
            d.ellipse([x - rr, y - rr, x + rr, y + rr], outline=sec, width=lw)
        d.line([(hc[0] - 0.12 * r, hc[1] - 0.10 * r), (hc[0] + 0.12 * r, hc[1] - 0.10 * r)], fill=sec, width=lw)
    elif acc == "cap":
        d.pieslice([hc[0] - r, hc[1] - r, hc[0] + r, hc[1] + r], 180, 360, fill=ac)
        tline(d, (hc[0] - r * 0.1, hc[1] - r * 0.02), (hc[0] + r * 1.35, hc[1] - r * 0.02), max(5, int(w * 0.7)), ac)
    elif acc == "tie":
        d.polygon([(n[0] - 14 * k, n[1] + 8 * k), (n[0] + 14 * k, n[1] + 8 * k), (n[0] + 22 * k, n[1] + 95 * k),
                   (n[0], n[1] + 118 * k), (n[0] - 22 * k, n[1] + 95 * k)], fill=ac)


def draw_char(d, pose, cx, gy, k, body_col, rim_col, th, emo, t, acc, ac, sec, talk, toward=1, aura_tier=1, ghost=False):
    hero_cfg, pal = th["hero"], th["palette"]
    bg = hexc(pal["background"])
    bob = 0 if ghost else math.sin(t * math.tau * (3.0 if talk else 1.25)) * (12 if talk else 5) * k

    def T(p):
        return (cx + p[0] * k, gy - 260 * k + bob + p[1] * k)

    w = max(5, int(hero_cfg.get("stroke_width", 15) * k))
    r = hero_cfg.get("head_radius", 68) * k
    sh = T((0, -190))
    segs = [
        (T(pose["neck"]), T(pose["hip"])),
        (sh, T(pose["elbow_l"])), (T(pose["elbow_l"]), T(pose["hand_l"])),
        (sh, T(pose["elbow_r"])), (T(pose["elbow_r"]), T(pose["hand_r"])),
        (T(pose["hip"]), T(pose["knee_l"])), (T(pose["knee_l"]), T(pose["foot_l"])),
        (T(pose["hip"]), T(pose["knee_r"])), (T(pose["knee_r"]), T(pose["foot_r"])),
    ]
    hc = T(pose["head"])
    if ghost:
        gc = mix(bg, ac, 0.35)
        for a, b in segs:
            tline(d, a, b, max(3, int(w * 0.85)), gc)
        d.ellipse([hc[0] - r, hc[1] - r, hc[0] + r, hc[1] + r], outline=gc, width=max(3, int(w * 0.6)))
        return T, hc, r

    if hero_cfg.get("glow", True):
        outer_w = w + int((16 + aura_tier * 3) * k)
        for a, b in segs:
            tline(d, a, b, outer_w, rim_col)
        d.ellipse([hc[0] - r - 11, hc[1] - r - 11, hc[0] + r + 11, hc[1] + r + 11], fill=rim_col)
    for a, b in segs:
        tline(d, a, b, w, body_col)
    d.ellipse([hc[0] - r - w / 2, hc[1] - r - w / 2, hc[0] + r + w / 2, hc[1] + r + w / 2], fill=body_col)
    d.ellipse([hc[0] - r + w / 2, hc[1] - r + w / 2, hc[0] + r - w / 2, hc[1] - r + w / 2 + 2 * r - w], fill=bg)
    draw_face(d, hc, r, emo, sec, ac if body_col == (10, 10, 12) else ac, w, talk, t)
    draw_accessory(d, acc, T, pose, hc, r, w, ac, sec, bg, t, k, toward, aura_tier)
    return T, hc, r


# ---------- Manga-Ink Close-Up Cut-Ins (Red vs Black contrast spike!) ----------
def draw_closeup_face(d, hero_col, rival_col, lesson_hint, tl, t):
    bg = (14, 14, 18)
    d.rectangle([0, 0, W, H], fill=bg)
    # Dramatic diagonal manga ink speedlines
    rng = random.Random(int(t * 6))
    for i in range(44):
        y = (i / 44.0) * H
        col = (34, 36, 44) if i % 3 else mix(bg, rival_col, 0.28)
        d.line([(0, y + 60), (W, y - 90 + rng.randint(-15, 15))], fill=col, width=rng.randint(3, 12))
    # Dark panel frame box centered in upper-middle stage
    px0, py0, px1, py1 = int(W * 0.05), int(H * 0.14), int(W * 0.95), int(H * 0.62)
    d.rectangle([px0, py0, px1, py1], fill=(18, 19, 24), outline=(255, 255, 255), width=8)
    # Half-shadowed hero head silhouette
    cx, cy = (px0 + px1) // 2, int((py0 + py1) * 0.54)
    rad = int(min(px1 - px0, py1 - py0) * 0.42)
    # Glowing outer rim
    d.ellipse([cx - rad - 14, cy - rad - 14, cx + rad + 14, cy + rad + 14], outline=hero_col, width=10)
    d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(10, 10, 14), outline=hero_col, width=14)
    # Diagonal manga crosshatch shading across upper brow
    for s in range(-6, 7):
        hx = cx + s * (rad // 6)
        d.line([(hx - 35, cy - rad * 0.72), (hx + 22, cy - rad * 0.28)], fill=(48, 50, 62), width=3)
    # Intense glowing eye + determined brow slash
    ex_l, ex_r, ey = cx - int(rad * 0.36), cx + int(rad * 0.36), cy - int(rad * 0.06)
    pulse = 1.0 + 0.12 * math.sin(t * 16.0)
    for ex in (ex_l, ex_r):
        er = int(rad * 0.16 * pulse)
        d.ellipse([ex - er * 1.8, ey - er * 1.1, ex + er * 1.8, ey + er * 1.1], fill=mix((10, 10, 14), hero_col, 0.38))
        d.polygon([(ex - er * 1.1, ey), (ex, ey - er * 0.65), (ex + er * 1.1, ey), (ex, ey + er * 0.55)], fill=(255, 255, 255))
    # Fierce brow line
    d.line([(ex_l - rad * 0.24, ey - rad * 0.28), (ex_l + rad * 0.22, ey - rad * 0.10)], fill=hero_col, width=12)
    d.line([(ex_r + rad * 0.24, ey - rad * 0.28), (ex_r - rad * 0.22, ey - rad * 0.10)], fill=hero_col, width=12)
    # Battle crack/scuff mark on cheek
    d.line([(ex_r + rad * 0.05, ey + rad * 0.22), (ex_r + rad * 0.26, ey + rad * 0.42)], fill=rival_col, width=6)
    d.line([(ex_r + rad * 0.16, ey + rad * 0.24), (ex_r + rad * 0.34, ey + rad * 0.38)], fill=rival_col, width=4)
    # Subtle yellow glint spark across eye
    if tl < 0.8:
        gy_ = ey
        d.line([(px0 + 20, gy_), (px1 - 20, gy_)], fill=hero_col, width=max(2, int(6 * (1 - tl / 0.8))))
    # Scarf wrapping bottom of panel
    d.polygon([(px0 + 8, py1 - 8), (px1 - 8, py1 - 8), (px1 - 8, py1 - 110), (px0 + 8, py1 - 75)], fill=mix((10, 10, 14), hero_col, 0.85))


def draw_closeup_fist(d, hero_col, rival_col, tl, t):
    bg = (14, 14, 18)
    d.rectangle([0, 0, W, H], fill=bg)
    # Framed manga panel ending cleanly above the vertical caption band (0.68*H)
    px0, py0, px1, py1 = int(W * 0.05), int(H * 0.14), int(W * 0.95), int(H * 0.60)
    cx, cy = (px0 + px1) // 2, int(py0 + (py1 - py0) * 0.44)
    # Radial impact lines emanating from clenched fist
    r = random.Random(int(t * 10))
    for i in range(42):
        a = (i / 42.0) * math.tau
        in_r = r.randint(150, 240)
        d.line([(cx + math.cos(a) * in_r, cy + math.sin(a) * in_r),
                (cx + math.cos(a) * W, cy + math.sin(a) * H)],
               fill=mix(bg, hero_col, 0.32) if i % 4 == 0 else (38, 40, 48), width=r.randint(3, 10))
    # Dark framed panel interior
    d.rectangle([px0, py0, px1, py1], fill=(18, 19, 24), outline=(255, 255, 255), width=8)
    # Bandaged forearm entering from panel bottom (keeps clear of subtitles)
    fw = int(min(px1 - px0, py1 - py0) * 0.24)
    d.polygon([(cx - fw * 0.85, py1 - 6), (cx + fw * 0.85, py1 - 6),
               (cx + fw * 0.62, cy + 45), (cx - fw * 0.62, cy + 45)], fill=(26, 26, 32), outline=hero_col, width=10)
    # Bandage criss-cross straps inside panel bounds
    for by in range(cy + 78, py1 - 26, 48):
        d.line([(cx - fw * 0.72, by), (cx + fw * 0.72, min(py1 - 12, by + 20))], fill=(238, 238, 245), width=9)
    # Clenched geometric manga fist
    rr = int(min(px1 - px0, py1 - py0) * 0.22)
    d.rounded_rectangle([cx - rr, cy - rr * 0.82, cx + rr, cy + rr * 0.58], 36, fill=(14, 14, 18), outline=hero_col, width=14)
    # Knuckle segments
    for k in (-0.52, -0.18, 0.18, 0.52):
        kx = cx + k * rr
        d.line([(kx, cy - rr * 0.60), (kx, cy + rr * 0.10)], fill=hero_col, width=9)
    # Crackling neon energy arc around fist (clipped within panel)
    for i in range(6):
        a = t * 8 + i * math.tau / 6
        pts = [(cx + math.cos(a) * (rr + 16), cy + math.sin(a) * (rr + 16))]
        for s in range(1, 4):
            ang = a + r.uniform(-0.35, 0.35)
            rad_ = rr + 22 + s * 30
            nx = max(px0 + 12, min(px1 - 12, cx + math.cos(ang) * rad_))
            ny = max(py0 + 12, min(py1 - 12, cy + math.sin(ang) * rad_))
            pts.append((nx, ny))
        d.line(pts, fill=(255, 255, 255) if i % 2 == 0 else hero_col, width=5)

# ---------- HUD & Cards ----------
def draw_hud(d, hero_name, hero_lv, rival_name, hero_col, rival_col, prog, outcome, th):
    f_hud = font(34 if W < H else 30, th["captions"].get("font"))
    pad_x = int(W * 0.06)
    y = int(H * HUD_Y)
    bar_w = int(W * 0.34) if W < H else int(W * 0.32)
    bar_h = 16
    # Hero side momentum bar (drains late on loss_learn, surges on rematch_win)
    if outcome == "rematch_win":
        h_pct = max(0.35, 0.55 + 0.45 * prog)
        r_pct = max(0.05, 1.0 - prog * 0.92)
    else:
        h_pct = max(0.10, 1.0 - prog * 0.85) if prog < 0.78 else 0.14
        r_pct = max(0.55, 1.0 - prog * 0.25)

    d.text((pad_x, y - 28), f"{hero_name}  LV.{hero_lv}", font=f_hud, fill=hero_col, anchor="lm", stroke_width=4, stroke_fill=(0, 0, 0))
    d.rounded_rectangle([pad_x, y, pad_x + bar_w, y + bar_h], 6, fill=(32, 34, 42), outline=(220, 220, 225), width=2)
    d.rounded_rectangle([pad_x + 2, y + 2, pad_x + int((bar_w - 4) * h_pct), y + bar_h - 2], 4, fill=hero_col)

    rx = W - pad_x
    d.text((rx, y - 28), rival_name, font=f_hud, fill=rival_col, anchor="rm", stroke_width=4, stroke_fill=(0, 0, 0))
    d.rounded_rectangle([rx - bar_w, y, rx, y + bar_h], 6, fill=(32, 34, 42), outline=(220, 220, 225), width=2)
    fill_x0 = rx - int((bar_w - 4) * r_pct)
    d.rounded_rectangle([fill_x0, y + 2, rx - 2, y + bar_h - 2], 4, fill=rival_col)


def draw_skill_card(d, skill_name, lesson_text, tl, hero_col, bg, th):
    if not skill_name:
        return
    pop = ease_out(tl / 0.25)
    cw, ch = int(W * 0.82 * pop), int((210 if W < H else 185) * pop)
    if cw < 60 or ch < 40:
        return
    cx, cy = W // 2, int(H * (0.28 if W < H else 0.28))
    x0, y0, x1, y1 = cx - cw // 2, cy - ch // 2, cx + cw // 2, cy + ch // 2
    d.rounded_rectangle([x0, y0, x1, y1], 18, fill=(14, 15, 20), outline=hero_col, width=6)
    f_tag = font(max(14, int(30 * pop)), th["captions"].get("font"))
    f_skill = font(max(18, int(52 * pop)), th["captions"].get("font"))
    f_les = font(max(12, int(26 * pop)))
    d.text((cx, y0 + int(34 * pop)), "+ SKILL LEARNED", font=f_tag, fill=hero_col, anchor="mm")
    d.text((cx, y0 + int(92 * pop)), skill_name.upper()[:28], font=f_skill, fill=(255, 255, 255), anchor="mm",
           stroke_width=3, stroke_fill=(0, 0, 0))
    if lesson_text and pop > 0.6:
        lines = wrap(lesson_text, f_les, cw - 50)[:2]
        ly = y0 + int(146 * pop)
        for ln in lines:
            d.text((cx, ly), ln, font=f_les, fill=(210, 214, 222), anchor="mm")
            ly += int(30 * pop)


# ---------- text ----------
def wrap(text, f, maxw):
    lines, cur = [], ""
    for w in str(text).split():
        t_ = (cur + " " + w).strip()
        if f.getlength(t_) <= maxw:
            cur = t_
        else:
            if cur:
                lines.append(cur)
            cur = w
    return lines + [cur] if cur else lines


def make_chunks(words, n):
    chunks, cur = [], []
    for w in words:
        if cur and w.get("sc") != cur[-1].get("sc"):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if len(cur) >= n or str(w["w"]).rstrip().endswith((".", "?", "!", ",")):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def _safe_bounds(cap):
    """Horizontal safe bounds: Shorts dodges right-side UI buttons; 16:9 stays dead center."""
    if W >= H:
        return 0.06 * W, 0.94 * W
    zone = cap["safe_zone"]
    return zone["left"] * W, (1 - zone["right"]) * W


def draw_caption(d, chunks, t, th):
    cap = th["captions"]
    chunk = None
    for c in chunks:
        if c[0]["s"] <= t + 0.02:
            chunk = c
    if chunk is None or t > chunk[-1]["e"] + 0.55:
        return
    left, right = _safe_bounds(cap)
    avail = max(200, right - left)
    base_sz = int(cap["size"]) if W < H else int(cap["size"] * 0.78)
    ref_sz = max(1, int(cap["size"]))
    base_stroke = int(cap.get("stroke_px", 9))
    sz = base_sz
    f = font(sz, cap.get("font"))
    texts = [str(w["w"]).strip().upper() for w in chunk if str(w["w"]).strip()]
    if not texts:
        return

    def metrics(f_, cur_sz):
        st = max(4, round(base_stroke * (cur_sz / ref_sz)))
        # Ensure visible separation between adjacent words' black outlines at any font size
        gap = max(f_.getlength(" "), st * 2.0 + max(8.0, cur_sz * 0.14))
        total_w = sum(f_.getlength(tx) for tx in texts) + gap * max(0, len(texts) - 1) + st * 2
        return st, gap, total_w

    stroke_px, word_gap, total_w = metrics(f, sz)
    while total_w > avail and sz > 38:
        sz -= 4
        f = font(sz, cap.get("font"))
        stroke_px, word_gap, total_w = metrics(f, sz)

    inner_w = total_w - stroke_px * 2
    x = (left + right) / 2 - inner_w / 2
    cy_ratio = 0.89 if W >= H else float(cap.get("y_center", CAPTION_Y))
    y = max(0.35, min(0.92, cy_ratio)) * H
    cur_idx = max(i for i, w in enumerate(chunk) if w["s"] <= t + 0.02)
    cur_idx = min(cur_idx, len(texts) - 1)
    stroke_col = hexc(cap.get("stroke_color", "#000000"))
    for i, tx in enumerate(texts):
        colr = hexc(cap["highlight_color"] if i == cur_idx else cap["text_color"])
        d.text((x, y), tx, font=f, fill=colr, anchor="lm", stroke_width=stroke_px, stroke_fill=stroke_col)
        x += f.getlength(tx) + word_gap


def draw_title(d, text, tl, th, ac, bg):
    if not text:
        return
    s = 0.78 + 0.22 * ease_out(tl / 0.16)
    sz = int((76 if W < H else 62) * s)
    f = font(sz, th["captions"].get("font"))
    left, right = _safe_bounds(th["captions"])
    lines = wrap(text.upper(), f, max(200, right - left))[:2]
    cx = (left + right) / 2
    y = TITLE_Y * H
    for ln in lines:
        d.text((cx, y), ln, font=f, fill=ac, anchor="mm", stroke_width=8, stroke_fill=bg)
        y += sz + 10

# ---------- cast & frame rendering ----------
def prep_cast(sc, th):
    hero = get_hero()
    rival = get_rival(sc.get("rival_id"))
    hero_st = story().get("hero") or {}
    return {
        "hero": {
            "name": hero["name"], "acc": hero["accessory"], "color": hexc(hero["color"]),
            "secondary": (255, 255, 255), "fill_mode": "solid", "weapon": "none",
            "order": 0, "level": int(hero_st.get("level", 1)), "aura_tier": int(hero_st.get("aura_tier", 1)),
        },
        rival["id"]: {
            "name": rival["name"], "acc": rival.get("accessory", "crown"), "color": hexc(rival["color"]),
            "secondary": hexc(rival.get("secondary", "#FFFFFF")), "fill_mode": rival.get("fill_mode", "solid"),
            "weapon": rival.get("weapon", "katana"), "order": 1, "level": rival.get("difficulty", 1), "aura_tier": 2,
        },
    }


def _beat_pulse(beats, t):
    if not beats:
        return 0.0
    # binary-free tiny scan (beats list < 180 items)
    for b in beats:
        d = t - b
        if 0.0 <= d < 0.14:
            return 1.0 - d / 0.14
        if b > t:
            break
    return 0.0


def render_frame(fr, t, s, prev, cast, arena, sc, th, chunks, beats, crack_state):
    sak = th.get("sakuga") or {}
    pal = th["palette"]
    bg = hexc(pal["background"])
    hero_info = cast["hero"]
    rival_id = sc.get("rival_id")
    rival_info = cast.get(rival_id) or list(cast.values())[-1]

    tl = max(0.0, t - s["start"])
    dur = max(0.05, s["end"] - s["start"])
    prog = min(1.0, t / max(1.0, sc.get("total_dur", 42.0)))

    # 3-frame hitstop freeze: freeze character animation slightly after strike contact!
    hitstop_n = int(sak.get("hitstop_frames", 3))
    flash_n = int(sak.get("impact_flash_frames", 2))
    is_impact_scene = bool(s.get("impact_flash"))
    pose_tl = 0.08 if (is_impact_scene and 0.06 <= tl <= 0.06 + hitstop_n / FPS) else tl

    chars = s.get("chars") or [{"id": "hero", "pose": "idle", "emotion": "determined"}]
    closeup = next((c["pose"] for c in chars if c.get("pose") in ("closeup_face", "closeup_fist")), None)

    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)

    if closeup == "closeup_face":
        draw_closeup_face(d, hero_info["color"], rival_info["color"], sc.get("lesson", ""), pose_tl, t)
    elif closeup == "closeup_fist":
        draw_closeup_fist(d, hero_info["color"], rival_info["color"], pose_tl, t)
    else:
        n = min(2, len(chars))
        bp = _beat_pulse(beats, t)
        z, dx, dy = camera(s.get("camera", "static"), tl, dur, random.Random(fr), n, bp)
        arenas.draw(d, arena, W, H, GROUND_Y, dx, t, crack_state.get("x"), crack_state.get("strength", 0.0))
        gy = GROUND_Y + dy
        prev_by_id = {c["id"]: c for c in (prev.get("chars") or [])} if prev else {}
        speaking = tl < s.get("speech", dur)

        for i, ch in enumerate(chars[:2]):
            info = cast.get(ch["id"], hero_info)
            ac = info["color"]
            sec = info["secondary"]
            is_shadow = info.get("fill_mode") == "shadow_core"
            body_col = (10, 10, 12) if is_shadow else ac
            rim_col = ac if is_shadow else mix(bg, ac, 0.34)
            cx = CX + (SLOTS_X[n][i] - CX) * z + dx
            k = BASE_SCALE[n] * z
            left = n == 1 or SLOTS_X[n][i] <= CX
            toward = 1 if left else -1

            pname = ch.get("pose", "idle")
            pose = pose_at(pname, t)
            if not left:
                pose = mirror(pose)

            # Snappy combat lunge & recoil physics
            if pname in ATTACKS or pname == "dash":
                lunge = (120 if pname == "dash" else 88) * k * ease_out(pose_tl / 0.11)
                cx += toward * lunge
            elif pname in ("hit", "knockback"):
                cx -= toward * (115 if pname == "knockback" else 78) * k * ease_out(pose_tl / 0.18)
            elif pname == "crater_down":
                cx -= toward * 65 * k
                crack_state["x"] = cx
                crack_state["strength"] = max(crack_state.get("strength", 0.0), 0.9)

            lift = 0.0
            if pname == "jump":
                lift = 140 * k * math.sin(math.pi * min(1.0, pose_tl / max(dur, 0.01)))
            elif pname == "knockback":
                lift = 110 * k * math.sin(math.pi * min(1.0, pose_tl / max(dur, 0.01)))

            pc = prev_by_id.get(ch["id"])
            if pc is not None:
                was = pose_at(pc.get("pose", "idle"), s["start"])
                pose = blend(was if left else mirror(was), pose, ease_out(pose_tl / 0.09))

            # Dash / high-speed ghost afterimages
            if sak.get("afterimages", True) and pname in ("dash", "combo_flurry", "roundhouse", "slash"):
                for g in (2, 1):
                    gx = cx - toward * (42 * g * k)
                    draw_char(d, pose, gx, gy - lift, k * 0.98, body_col, rim_col, th, "neutral", t,
                              info["acc"], ac, sec, False, toward, info.get("aura_tier", 1), ghost=True)

            if pname in ("power", "blast", "beam_clash") or (ch["id"] == "hero" and info.get("aura_tier", 1) >= 3 and pname in ATTACKS):
                draw_aura(d, cx, gy, k, ac, bg, t, info.get("aura_tier", 1))
            if pname in ATTACKS and pose_tl < 0.28:
                draw_speed_lines(d, cx, gy - 250 * k, toward, k, (235, 235, 240), fr)

            talk = speaking and s.get("speaker") == ch["id"]
            T, hc, r = draw_char(
                d, pose, cx, gy - lift, k, body_col, rim_col, th,
                ch.get("emotion", "determined"), t, info["acc"], ac, sec, talk, toward, info.get("aura_tier", 1),
            )
            # Hand-attached weapon
            draw_weapon(d, info.get("weapon"), T, pose, toward, k, ac, sec, t)

            # Smear arcs on fast combat strikes
            if sak.get("smear_arcs", True) and pname in ("slash", "punch", "uppercut", "roundhouse", "kick", "combo_flurry") and pose_tl < 0.24:
                ox, oy = T((38 if left else -38, -170))
                rad = (235 if pname == "slash" else 195) * k
                draw_smear_arc(d, ox, oy, rad, toward, k, ac, 125)

            # Beams & beam clashes
            if pname in ("blast", "beam_clash"):
                bx, by = T(pose["hand_r"])
                draw_beam(d, bx, by, toward, pose_tl, k, ac, clash_mode=(pname == "beam_clash"))

            # Impact burst sparks at contact point
            if (pname in ATTACKS or s.get("weapon_clash")) and pose_tl < 0.30:
                contact = pose["foot_r" if pname in ("kick", "roundhouse") else "hand_r"]
                bx, by = T(contact)
                draw_impact_star(d, bx, by, pose_tl, k, ac)

            if n > 1 and info["name"]:
                d.text((cx, gy + 44), info["name"], font=font(30 if W < H else 28, th["captions"].get("font")),
                       fill=ac if talk else mix(bg, (230, 230, 235), 0.65), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0))

        # 2-frame pure B&W radial speedline impact flash!
        if is_impact_scene and tl < (flash_n / FPS):
            img = make_impact_flash(img, int(W * 0.5), int(GROUND_Y - 190), fr)
            d = ImageDraw.Draw(img)

    # Top Versus HUD (skip only during full-screen impact flash frame)
    if not (is_impact_scene and closeup is None and tl < (flash_n / FPS)):
        draw_hud(d, hero_info["name"], hero_info["level"], rival_info["name"],
                 hero_info["color"], rival_info["color"], prog, sc.get("outcome", "loss_learn"), th)

    if s.get("skill_card") and sak.get("skill_card", True):
        draw_skill_card(d, sc.get("skill_unlocked", ""), sc.get("lesson", ""), tl, hero_info["color"], bg, th)
    else:
        draw_title(d, s.get("overlay_text"), tl, th, hero_info["color"], bg)

    draw_caption(d, chunks, t, th)
    return img


def run(item):
    wd = workdir(item["id"])
    sc, tm, th = jload(wd / "script.json"), jload(wd / "timing.json"), theme()
    if W < H:
        set_layout(landscape=False)
    beats_data = jload(wd / "beats.json", {}) or {}
    beats = beats_data.get("beats") or []

    cast = prep_cast(sc, th)
    arena = arenas.pick(sc.get("arena"), str(item["id"]).removeprefix("long-"))
    sc["total_dur"] = float(tm["video_duration"])

    scenes = [{**s, **t} for s, t in zip(sc["scenes"], tm["scenes"])]
    chunks = make_chunks(tm["words"], th["captions"]["max_words_per_line"])
    total = int(math.ceil(tm["video_duration"] * FPS))
    out = wd / "visual.mp4"
    errlog = open(wd / "ffmpeg_visual.log", "w", encoding="utf-8")
    ff = subprocess.Popen(
        [
            "ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out),
        ],
        stdin=subprocess.PIPE,
        stderr=errlog,
    )
    si = 0
    crack_state = {"x": None, "strength": 0.0}
    try:
        for fr in range(total):
            t = fr / FPS
            while si < len(scenes) - 1 and t >= scenes[si + 1]["start"]:
                si += 1
            s = scenes[si]
            prev = scenes[si - 1] if si > 0 else None
            img = render_frame(fr, t, s, prev, cast, arena, sc, th, chunks, beats, crack_state)
            ff.stdin.write(img.tobytes())
            if fr and fr % 300 == 0:
                log(f"motion: frame {fr}/{total}")
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError("ffmpeg encode failed, see ffmpeg_visual.log")
    except BrokenPipeError:
        raise RuntimeError("ffmpeg pipe closed early:\n" + Path(wd / "ffmpeg_visual.log").read_text()[-1200:])
    finally:
        errlog.close()
    log(f"motion: rendered {out.name} ({total} frames, arena={arena}, rival={sc.get('rival_id')})")


if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
