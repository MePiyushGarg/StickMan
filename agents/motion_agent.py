"""Agent 3 - Motion Graphics & Stickman Animation Agent (Pillow renderer -> FFmpeg pipe).

Input : script.json (cast + scenes), timing.json, config/brand_theme.json
Output: work/<id>/visual.mp4  (1080x1920, 30 fps, silent, kinetic captions baked in)

Layout (Shorts-safe, top to bottom):
  title / overlay text ........ ~14 % of the height, ABOVE the characters' heads
  characters .................. feet stand on one ground line (y = GROUND_Y)
  name tags (2+ characters) ... just under the feet
  kinetic subtitles ........... CAPTION_Y, BELOW the feet, above the Shorts bottom UI
Up to 3 characters per scene; the one who is speaking bounces and moves its mouth.
"""
import functools
import math
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .common import DATA, ROOT, jload, log, theme, workdir
from .fighters import FIGHTERS
from . import arenas

W, H, FPS = 1080, 1920, 30
GROUND_Y = 1110
TITLE_Y = 0.14
CAPTION_Y = 0.68
CX = 500                                   # horizontal centre of the stage (keeps clear of right-side Shorts buttons)
BASE_SCALE = {1: 0.92, 2: 0.78, 3: 0.60}
SLOTS_X = {1: [500], 2: [300, 700], 3: [195, 490, 785]}
ZOOM_RANGE = {1: 0.18, 2: 0.12, 3: 0.06}   # max extra zoom per character count


def set_layout(landscape=False):
    """Vertical 9:16 for Shorts, 16:9 for the Sunday long video."""
    global W, H, GROUND_Y, TITLE_Y, CAPTION_Y, CX, BASE_SCALE, SLOTS_X
    if landscape:
        W, H, GROUND_Y, TITLE_Y, CAPTION_Y, CX = 1920, 1080, 800, 0.12, 0.89, 960
        BASE_SCALE = {1: 0.88, 2: 0.82, 3: 0.72}
        SLOTS_X = {1: [960], 2: [600, 1320], 3: [430, 960, 1490]}
    else:
        W, H, GROUND_Y, TITLE_Y, CAPTION_Y, CX = 1080, 1920, 1110, 0.14, 0.68, 500
        BASE_SCALE = {1: 0.92, 2: 0.78, 3: 0.60}
        SLOTS_X = {1: [500], 2: [300, 700], 3: [195, 490, 785]}


# ---------- small utils ----------
def hexc(s):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def ease(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def lerp(a, b, t):
    return a + (b - a) * t


FONT_FALLBACKS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                  "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                  "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"]


@functools.lru_cache(maxsize=96)
def font(size, path=None):
    cands = ([str(ROOT / path)] if path else []) + FONT_FALLBACKS
    for c in cands:
        if Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


# ---------- poses (units: hip = origin, y down; feet stand at y = 260) ----------
BASE = dict(neck=(0, -210), head=(0, -290), hip=(0, 0),
            elbow_l=(-70, -130), hand_l=(-90, -50), elbow_r=(70, -130), hand_r=(90, -50),
            knee_l=(-35, 130), foot_l=(-45, 260), knee_r=(35, 130), foot_r=(45, 260))


def P(**kw):
    d = dict(BASE)
    d.update(kw)
    return d


_run_a = P(knee_l=(75, 85), foot_l=(15, 215), knee_r=(-55, 135), foot_r=(-120, 245),
           elbow_l=(70, -140), hand_l=(120, -85), elbow_r=(-70, -140), hand_r=(-120, -85))
_swap = {"l": "r", "r": "l"}
_run_b = {(k[:-1] + _swap[k[-1]] if k[-1] in "lr" else k): v for k, v in _run_a.items()}
_up = dict(head=(0, -300), elbow_l=(-110, -230), hand_l=(-135, -345),
           elbow_r=(110, -230), hand_r=(135, -345))
POSES = {
    "idle": P(),
    "point": P(elbow_r=(100, -170), hand_r=(200, -215)),
    "shock": P(**_up, knee_l=(-50, 130), foot_l=(-70, 260), knee_r=(50, 130), foot_r=(70, 260)),
    "celebrate": P(**_up, knee_l=(-65, 125), foot_l=(-105, 255), knee_r=(65, 125), foot_r=(105, 255)),
    "think": P(elbow_r=(60, -150), hand_r=(25, -255), elbow_l=(-30, -120), hand_l=(40, -130)),
    "shrug": P(elbow_l=(-115, -150), hand_l=(-160, -205), elbow_r=(115, -150), hand_r=(160, -205)),
    "sad": P(head=(0, -272), neck=(0, -205), elbow_l=(-60, -100), hand_l=(-55, -20),
             elbow_r=(60, -100), hand_r=(55, -20)),
    "facepalm": P(elbow_r=(85, -165), hand_r=(15, -290)),
    "wave": P(elbow_r=(110, -200), hand_r=(150, -290)),
    "run_a": _run_a, "run_b": _run_b,
    # fight poses (drawn facing right, mirrored for fighters on the right)
    "punch": P(neck=(35, -200), head=(55, -275), elbow_r=(140, -185), hand_r=(250, -195), elbow_l=(-60, -150),
               hand_l=(-10, -220), foot_l=(-110, 260), knee_r=(70, 130), foot_r=(95, 260)),
    "kick": P(neck=(-45, -195), head=(-70, -270), knee_r=(110, -10), foot_r=(235, -60), foot_l=(-40, 260),
              hand_l=(-140, -170), hand_r=(40, -200)),
    "slash": P(neck=(30, -200), head=(45, -278), elbow_r=(120, -140), hand_r=(175, -60), foot_l=(-105, 260),
               foot_r=(100, 260)),
    "block": P(elbow_l=(70, -150), hand_l=(60, -270), elbow_r=(100, -140), hand_r=(75, -260),
               foot_l=(-90, 260), foot_r=(70, 260)),
    "jump": P(knee_l=(-90, 60), foot_l=(-40, 150), knee_r=(80, 50), foot_r=(60, 160), hand_l=(-150, -250),
              hand_r=(150, -250)),
    "hit": P(neck=(-75, -190), head=(-120, -250), elbow_l=(-140, -200), hand_l=(-190, -260),
             elbow_r=(20, -230), hand_r=(70, -300), knee_r=(75, 100), foot_r=(130, 200)),
    "down": P(hip=(0, 215), neck=(-170, 200), head=(-250, 190), elbow_l=(-150, 250), hand_l=(-90, 258),
              elbow_r=(-110, 160), hand_r=(-40, 190), knee_l=(90, 180), foot_l=(180, 258), knee_r=(80, 250),
              foot_r=(190, 260)),
}
ATTACKS = ("punch", "kick", "slash")
POSES["power"] = P(head=(0, -300), elbow_l=(-120, -110), hand_l=(-150, -20), elbow_r=(120, -110), hand_r=(150, -20),
                   knee_l=(-80, 125), foot_l=(-130, 260), knee_r=(80, 125), foot_r=(130, 260))
POSES["blast"] = P(neck=(20, -205), head=(30, -285), elbow_r=(110, -180), hand_r=(200, -185), elbow_l=(40, -140),
                   hand_l=(180, -160), foot_l=(-110, 260), knee_r=(75, 125), foot_r=(100, 260))


def aura(d, x, gy, k, col, bg, t):
    """Rising energy flames and a ground ring behind a powering-up fighter."""
    for i in range(16):
        ph = (t * 1.8 + i * 0.37) % 1.0
        px, py = x + math.sin(i * 2.4) * 150 * k * (1 - ph * .4), gy - ph * 620 * k
        d.line([(px, py), (px, py - 90 * k * (1 - ph))], fill=mix(bg, col, 1 - ph * .6), width=max(4, int(14 * k)))
    r = (170 + 25 * math.sin(t * 18)) * k
    d.ellipse([x - r, gy - r * .22, x + r, gy + r * .22], outline=col, width=max(4, int(10 * k)))


def beam(d, x, y, toward, tl, k, col):
    end = x + toward * min(W, 2600 * tl)
    for width, c in ((110, mix((0, 0, 0), col, .6)), (70, col), (28, (255, 255, 255))):
        tline(d, (x, y), (end, y), max(4, int(width * k * (1 + .12 * math.sin(tl * 70)))), c)


def speed_lines(d, x, y, toward, k, col, fr):
    r = random.Random(fr)
    for _ in range(9):
        sx, sy = x - toward * r.randint(90, 280) * k, y + r.randint(-260, 200) * k
        d.line([(sx, sy), (sx - toward * r.randint(60, 190) * k, sy)], fill=col, width=max(3, int(6 * k)))


def mirror(p):
    return {j: (-x, y) for j, (x, y) in p.items()}


def impact(d, x, y, tl, k, col):
    if tl > 0.3:
        return
    r = (60 + 500 * tl) * k
    for i in range(10):
        a = i * math.tau / 10
        d.line([(x + math.cos(a) * r * .45, y + math.sin(a) * r * .45),
                (x + math.cos(a) * r, y + math.sin(a) * r)], fill=col, width=max(4, int(12 * k)))


def pose_at(name, t):
    if name == "run":
        k = (math.sin(t * math.tau / 0.4) + 1) / 2
        a, b = POSES["run_a"], POSES["run_b"]
        return {j: (lerp(a[j][0], b[j][0], k), lerp(a[j][1], b[j][1], k)) for j in a}
    p = dict(POSES.get(name, POSES["idle"]))
    if name == "wave":
        p["hand_r"] = (150 + 35 * math.sin(t * 11), -290)
    return p


def blend(a, b, k):
    return {j: (lerp(a[j][0], b[j][0], k), lerp(a[j][1], b[j][1], k)) for j in a}


# ---------- camera ----------
def camera(kind, tl, dur, rng, n):
    p = tl / max(dur, 0.01)
    zr = ZOOM_RANGE[n]
    if kind == "zoom_in":
        return 1.0 + zr * ease(p), 0, 0
    if kind == "zoom_out":
        return 1.0 + zr * (1 - ease(p)), 0, 0
    if kind == "shake":
        amp = 28 * max(0.0, 1 - tl / 0.4)
        return 1.0 + zr * 0.45, rng.uniform(-amp, amp), rng.uniform(-amp, amp)
    if kind == "pan":
        return 1.0 + zr * 0.4, -60 + 120 * ease(p), 0
    return 1.0, 0, 0


# ---------- drawing primitives ----------
def tline(d, a, b, w, col):
    d.line([a, b], fill=col, width=w)
    r = w / 2
    for x, y in (a, b):
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)


def draw_face(d, c, r, emo, col, ac, w, glow_eyes, talk, t):
    cx, cy = c
    ec = ac if glow_eyes else col
    ex, ey, er = 0.36 * r, -0.10 * r, max(3, 0.10 * r)
    lw = max(3, w // 2)
    if glow_eyes:
        halo = mix(hexc("#000000"), ac, 0.3)
        for kk in (2.6, 1.8):
            for sx in (-1, 1):
                d.ellipse([cx + sx * ex - er * kk, cy + ey - er * kk, cx + sx * ex + er * kk, cy + ey + er * kk], fill=halo)

    def dots():
        for sx in (-1, 1):
            d.ellipse([cx + sx * ex - er, cy + ey - er, cx + sx * ex + er, cy + ey + er], fill=ec)

    def talk_mouth():
        h = (0.12 + 0.28 * abs(math.sin(t * 13))) * r
        d.ellipse([cx - 0.2 * r, cy + 0.32 * r, cx + 0.2 * r, cy + 0.32 * r + h * 1.4], outline=col, width=lw)

    def brow(x0, y0, x1, y1):
        d.line([(cx + x0 * r, cy + y0 * r), (cx + x1 * r, cy + y1 * r)], fill=col, width=lw)

    if emo == "shock":
        for sx in (-1, 1):
            R = 0.2 * r
            d.ellipse([cx + sx * ex - R, cy + ey - R, cx + sx * ex + R, cy + ey + R], outline=ec, width=lw)
            d.ellipse([cx + sx * ex - er * .6, cy + ey - er * .6, cx + sx * ex + er * .6, cy + ey + er * .6], fill=ec)
        d.ellipse([cx - 0.14 * r, cy + 0.28 * r, cx + 0.14 * r, cy + 0.66 * r], outline=col, width=lw)
        return
    dots()
    if emo == "happy":
        if talk:
            talk_mouth()
        else:
            d.arc([cx - 0.38 * r, cy + 0.10 * r, cx + 0.38 * r, cy + 0.58 * r], 15, 165, fill=col, width=lw)
    elif emo == "sad":
        brow(-0.6, -0.3, -0.2, -0.45)
        brow(0.6, -0.3, 0.2, -0.45)
        if talk:
            talk_mouth()
        else:
            d.arc([cx - 0.3 * r, cy + 0.42 * r, cx + 0.3 * r, cy + 0.80 * r], 195, 345, fill=col, width=lw)
    elif emo == "angry":
        brow(-0.6, -0.45, -0.15, -0.22)
        brow(0.6, -0.45, 0.15, -0.22)
        if talk:
            talk_mouth()
        else:
            brow(-0.3, 0.5, 0.3, 0.5)
    elif emo == "think":
        brow(0.15, -0.5, 0.6, -0.38)
        if talk:
            talk_mouth()
        else:
            brow(-0.2, 0.5, 0.25, 0.42)
    else:
        if talk:
            talk_mouth()
        else:
            brow(-0.3, 0.45, 0.3, 0.45)


def draw_accessory(d, acc, T, pose, hc, r, w, ac, bg, t, k):
    n = T(pose["neck"])
    if acc == "scarf":
        sway = math.sin(t * 5) * 10 * k
        tline(d, (n[0] - 52 * k, n[1] + 8 * k), (n[0] + 52 * k, n[1] + 8 * k), int(w * 1.1), ac)
        tline(d, (n[0] + 34 * k, n[1] + 12 * k), (n[0] + 56 * k + sway, n[1] + 95 * k), int(w * .8), ac)
        tline(d, (n[0] + 56 * k + sway, n[1] + 95 * k), (n[0] + 38 * k + sway * 1.4, n[1] + 150 * k), int(w * .8), ac)
    elif acc == "cap":
        d.pieslice([hc[0] - r, hc[1] - r, hc[0] + r, hc[1] + r], 180, 360, fill=ac)
        tline(d, (hc[0] - r * .1, hc[1] - r * .02), (hc[0] + r * 1.35, hc[1] - r * .02), max(5, int(w * .7)), ac)
    elif acc == "glasses":
        lw = max(3, w // 2)
        for sx in (-1, 1):
            x, y, rr = hc[0] + sx * 0.36 * r, hc[1] - 0.10 * r, 0.24 * r
            d.ellipse([x - rr, y - rr, x + rr, y + rr], outline=ac, width=lw)
        d.line([(hc[0] - 0.12 * r, hc[1] - 0.10 * r), (hc[0] + 0.12 * r, hc[1] - 0.10 * r)], fill=ac, width=lw)
    elif acc == "tie":
        d.polygon([(n[0] - 14 * k, n[1] + 8 * k), (n[0] + 14 * k, n[1] + 8 * k), (n[0] + 22 * k, n[1] + 95 * k),
                   (n[0], n[1] + 118 * k), (n[0] - 22 * k, n[1] + 95 * k)], fill=ac)
    elif acc == "hair":
        for i in (-1, 0, 1):
            tline(d, (hc[0] + i * 0.3 * r, hc[1] - r), (hc[0] + i * 0.5 * r, hc[1] - 1.45 * r), max(4, int(w * .55)), ac)
    elif acc == "tophat":
        by = hc[1] - 0.85 * r
        d.rectangle([hc[0] - 0.62 * r, by - 1.0 * r, hc[0] + 0.62 * r, by], fill=ac)
        tline(d, (hc[0] - 1.1 * r, by), (hc[0] + 1.1 * r, by), max(5, int(w * .7)), ac)


def draw_char(d, pose, cx, gy, k, col, glow_col, th, emo, t, acc, ac, talk):
    hero, pal = th["hero"], th["palette"]
    bg = hexc(pal["background"])
    bob = math.sin(t * math.tau * (3.2 if talk else 1.2)) * (14 if talk else 6) * k

    def T(p):
        return (cx + p[0] * k, gy - 260 * k + bob + p[1] * k)

    w = max(5, int(hero["stroke_width"] * k))
    r = hero["head_radius"] * k
    sh = T((0, -190))
    segs = [(T(pose["neck"]), T(pose["hip"])), (sh, T(pose["elbow_l"])), (T(pose["elbow_l"]), T(pose["hand_l"])),
            (sh, T(pose["elbow_r"])), (T(pose["elbow_r"]), T(pose["hand_r"])),
            (T(pose["hip"]), T(pose["knee_l"])), (T(pose["knee_l"]), T(pose["foot_l"])),
            (T(pose["hip"]), T(pose["knee_r"])), (T(pose["knee_r"]), T(pose["foot_r"]))]
    hc = T(pose["head"])
    if hero.get("glow", True):
        for a, b in segs:
            tline(d, a, b, w + 18, glow_col)
        d.ellipse([hc[0] - r - 9, hc[1] - r - 9, hc[0] + r + 9, hc[1] + r + 9], fill=glow_col)
    for a, b in segs:
        tline(d, a, b, w, col)
    d.ellipse([hc[0] - r - w / 2, hc[1] - r - w / 2, hc[0] + r + w / 2, hc[1] + r + w / 2], fill=col)
    d.ellipse([hc[0] - r + w / 2, hc[1] - r + w / 2, hc[0] + r - w / 2, hc[1] + r - w / 2], fill=bg)
    draw_face(d, hc, r, emo, col, ac, w, acc == "glow_eyes", talk, t)
    draw_accessory(d, acc, T, pose, hc, r, w, ac, bg, t, k)
    return T, hc, r


def draw_prop(d, kind, anchor, k, t, tl, col, ac, bg):
    s = ease(tl / 0.2) * k * 1.1
    if s <= 0.05:
        return
    x, y = anchor
    lw = max(4, int(7 * s))
    if kind == "money":
        d.rounded_rectangle([x - 70 * s, y - 40 * s, x + 70 * s, y + 40 * s], 8, fill=bg, outline=col, width=lw)
        d.text((x, y), "$", font=font(max(12, int(70 * s))), fill=ac, anchor="mm")
    elif kind == "phone":
        d.rounded_rectangle([x - 34 * s, y - 62 * s, x + 34 * s, y + 62 * s], 12, fill=bg, outline=col, width=lw)
        d.rectangle([x - 24 * s, y - 46 * s, x + 24 * s, y + 38 * s], fill=mix(bg, ac, .35))
    elif kind == "clock":
        d.ellipse([x - 60 * s, y - 60 * s, x + 60 * s, y + 60 * s], fill=bg, outline=col, width=lw)
        a = t * 3
        d.line([(x, y), (x + 45 * s * math.sin(a), y - 45 * s * math.cos(a))], fill=ac, width=lw)
        d.line([(x, y), (x + 28 * s * math.sin(a / 12), y - 28 * s * math.cos(a / 12))], fill=col, width=lw)
    elif kind in ("question", "exclaim"):
        d.text((x, y + math.sin(t * 6) * 8 * s), "?" if kind == "question" else "!", font=font(max(12, int(170 * s))),
               fill=ac, anchor="mm", stroke_width=max(2, int(6 * s)), stroke_fill=bg)
    elif kind == "bulb":
        d.ellipse([x - 48 * s, y - 60 * s, x + 48 * s, y + 36 * s], fill=mix(bg, ac, .5), outline=ac, width=lw)
        d.rectangle([x - 22 * s, y + 36 * s, x + 22 * s, y + 66 * s], outline=col, width=lw)
    elif kind == "heart":
        d.text((x, y), "♥", font=font(max(12, int(160 * s))), fill=ac, anchor="mm")
    elif kind in ("chart_up", "chart_down"):
        pts = [(-80, 50), (-30, 10), (10, 30), (70, -50)] if kind == "chart_up" else [(-80, -50), (-30, -10), (10, -30), (70, 50)]
        d.line([(x + a * s, y + b * s) for a, b in pts], fill=ac if kind == "chart_up" else col, width=lw + 3, joint="curve")
        d.line([(x - 90 * s, y + 70 * s), (x + 90 * s, y + 70 * s)], fill=col, width=lw)


# ---------- text ----------
def wrap(text, f, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if f.getlength(t) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + [cur] if cur else lines


def make_chunks(words, n):
    chunks, cur = [], []
    for w in words:
        if cur and w.get("sc") != cur[-1].get("sc"):     # never mix two speakers in one caption line
            chunks.append(cur)
            cur = []
        cur.append(w)
        if len(cur) >= n or w["w"].rstrip().endswith((".", "?", "!", ",")):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def draw_caption(d, chunks, t, th):
    cap = th["captions"]
    chunk = None
    for c in chunks:
        if c[0]["s"] <= t + 0.02:
            chunk = c
    if chunk is None or t > chunk[-1]["e"] + 0.5:
        return
    zone = cap["safe_zone"]
    left, right = zone["left"] * W, (1 - zone["right"]) * W
    avail = right - left
    sz = cap["size"]
    f = font(sz, cap.get("font"))
    texts = [w["w"].upper() for w in chunk]

    def width(f_):
        return sum(f_.getlength(x) for x in texts) + f_.getlength(" ") * (len(texts) - 1)

    while width(f) > avail and sz > 40:
        sz -= 4
        f = font(sz, cap.get("font"))
    space = f.getlength(" ")
    x = (left + right) / 2 - width(f) / 2
    y = CAPTION_Y * H
    cur_idx = max(i for i, w in enumerate(chunk) if w["s"] <= t + 0.02)
    for i, tx in enumerate(texts):
        colr = hexc(cap["highlight_color"] if i == cur_idx else cap["text_color"])
        d.text((x, y), tx, font=f, fill=colr, anchor="lm",
               stroke_width=cap.get("stroke_px", 8), stroke_fill=hexc(cap.get("stroke_color", "#000000")))
        x += f.getlength(tx) + space


def draw_title(d, text, tl, th, ac, bg):
    if not text:
        return
    s = 0.78 + 0.22 * ease(tl / 0.18)
    f = font(int(92 * s), th["captions"].get("font"))
    zone = th["captions"]["safe_zone"]
    lines = wrap(text.upper(), f, (1 - zone["left"] - zone["right"]) * W)[:2]
    cx = (zone["left"] * W + (1 - zone["right"]) * W) / 2
    y = TITLE_Y * H
    for ln in lines:
        d.text((cx, y), ln, font=f, fill=ac, anchor="mm", stroke_width=8, stroke_fill=bg)
        y += 100


def draw_bg(d, th, z, dx, scroll):
    pal = th["palette"]
    d.rectangle([0, 0, W, H], fill=hexc(pal["background"]))
    gc = hexc(pal.get("grid") or "#1F242C")
    if th.get("grid", True):
        gz = 1 + (z - 1) * 0.5
        sp = 90 * gz
        x = -sp + ((scroll - dx * 0.5) % sp)
        while x < W + sp:
            d.line([(x, 0), (x, H)], fill=gc, width=2)
            x += sp
        yy = (GROUND_Y % sp) - sp * 30
        while yy < H + sp:
            d.line([(0, yy), (W, yy)], fill=gc, width=2)
            yy += sp
    d.line([(0, GROUND_Y + 8), (W, GROUND_Y + 8)], fill=mix(hexc(pal["background"]), hexc(pal["stroke"]), 0.35), width=4)


# ---------- cast / scene preparation ----------
def prep_cast(sc, th):
    out = {}
    for i, c in enumerate((sc.get("cast") or [{"id": "hero"}])[:3]):
        cid = "hero" if i == 0 else c["id"]
        f = FIGHTERS.get(cid, FIGHTERS["blue"])
        out[cid] = {"name": f["name"], "acc": f["accessory"], "color": hexc(f["color"]), "order": i}
    return out


def scene_chars(s, cast):
    chars = s.get("chars")
    if not chars:  # old single-character script format
        chars = [{"id": "hero", "pose": s.get("pose", "idle"), "emotion": s.get("emotion", "neutral"),
                  "prop": s.get("prop")}]
    chars = [c for c in chars if c.get("id") in cast][:3]
    if not chars:
        chars = [{"id": "hero", "pose": "idle", "emotion": "neutral", "prop": None}]
    return sorted(chars, key=lambda c: cast[c["id"]]["order"])


# ---------- main ----------
def run(item):
    wd = workdir(item["id"])
    sc, tm, th = jload(wd / "script.json"), jload(wd / "timing.json"), theme()
    pal = th["palette"]
    bg, stroke = hexc(pal["background"]), hexc(pal["stroke"])
    cast = prep_cast(sc, th)
    arena = arenas.pick(sc.get("arena"), item["id"].removeprefix("long-"))
    scenes = []
    for s, t in zip(sc["scenes"], tm["scenes"]):
        s = {**s, **t}
        s["chars"] = scene_chars(s, cast)
        scenes.append(s)
    chunks = make_chunks(tm["words"], th["captions"]["max_words_per_line"])
    total = int(math.ceil(tm["video_duration"] * FPS))
    out = wd / "visual.mp4"
    errlog = open(wd / "ffmpeg_visual.log", "w")
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE, stderr=errlog)
    si, scroll = 0, 0.0
    try:
        for fr in range(total):
            t = fr / FPS
            while si < len(scenes) - 1 and t >= scenes[si + 1]["start"]:
                si += 1
            s = scenes[si]
            prev = scenes[si - 1] if si > 0 else None
            prev_by_id = {c["id"]: c for c in prev["chars"]} if prev else {}
            tl, dur = t - s["start"], s["end"] - s["start"]
            n = len(s["chars"])
            z, dx, dy = camera(s["camera"], tl, dur, random.Random(fr), n)
            if any(c["pose"] == "run" for c in s["chars"]):
                scroll += 420 / FPS
            speaking = tl < s.get("speech", dur) and s.get("speaker") in cast
            img = Image.new("RGB", (W, H))
            d = ImageDraw.Draw(img)
            arenas.draw(d, arena, W, H, GROUND_Y, dx, t)
            gy = GROUND_Y + dy
            for i, ch in enumerate(s["chars"]):
                info = cast[ch["id"]]
                ac = info["color"]
                glow = mix(bg, ac, 0.28)
                cx = CX + (SLOTS_X[n][i] - CX) * z + dx
                k = BASE_SCALE[n] * z
                pose = pose_at(ch["pose"], t)
                left = n == 1 or SLOTS_X[n][i] <= CX
                if not left:
                    pose = mirror(pose)
                toward = 1 if left else -1
                burst = max(0.0, 1 - tl / 0.35)
                if ch["pose"] in ATTACKS:
                    cx += toward * 90 * k * ease(tl / 0.12)
                elif ch["pose"] in ("hit", "down"):
                    cx -= toward * 80 * k * ease(tl / 0.2)
                lift = 130 * k * math.sin(math.pi * min(1.0, tl / max(dur, 0.01))) if ch["pose"] == "jump" else 0
                pc = prev_by_id.get(ch["id"])
                if pc is not None:
                    was = pose_at(pc["pose"], s["start"])
                    pose = blend(was if left else mirror(was), pose, ease(tl / 0.1))
                elif prev is not None:
                    k *= 0.6 + 0.4 * ease(tl / 0.25)  # new character pops in
                emo = ch.get("emotion", "neutral")
                col = ac
                if ch["id"] == "black":
                    col, glow = (0, 0, 0), ac
                talk = speaking and s["speaker"] == ch["id"]
                if ch["pose"] in ("power", "blast"):
                    aura(d, cx, gy, k, ac, bg, t)
                if ch["pose"] in ATTACKS and tl < 0.25:
                    speed_lines(d, cx, gy - 260 * k, toward, k, stroke, fr)
                T, hc, r = draw_char(d, pose, cx, gy - lift, k, col, glow, th, emo, t, info["acc"], ac, talk)
                if ch["pose"] == "blast":
                    bx, by = T(pose["hand_r"])
                    beam(d, bx, by, toward, tl, k, ac)
                if ch["pose"] == "slash" and tl < 0.3:
                    ox, oy = T((40, -170))
                    a0 = -75 if toward > 0 else 135
                    for rad, c, wd_ in ((290, ac, 34), (265, (255, 255, 255), 12)):
                        d.arc([ox - rad * k, oy - rad * k, ox + rad * k, oy + rad * k], a0, a0 + 120,
                              fill=c, width=max(4, int(wd_ * k)))
                if ch["pose"] == "slash":
                    hx, hy = T(pose["hand_r"])
                    tline(d, (hx, hy), (hx + toward * 190 * k, hy - 130 * k), max(4, int(10 * k)), stroke)
                if ch["pose"] in ATTACKS and burst:
                    bx, by = T(pose["foot_r" if ch["pose"] == "kick" else "hand_r"])
                    impact(d, bx, by, tl, k, hexc(pal["accent"]))
                if ch.get("prop"):
                    if ch["prop"] in ("question", "exclaim", "bulb", "heart"):
                        anchor = (hc[0] + 1.9 * r, hc[1] - 0.5 * r)   # beside the head, never over the title
                    else:
                        ax, ay = T(pose["hand_r"])
                        anchor = (ax, ay - 70 * k)
                    draw_prop(d, ch["prop"], anchor, k, t, tl, stroke, ac, bg)
                if n > 1 and info["name"]:
                    d.text((cx, gy + 52), info["name"], font=font(40, th["captions"].get("font")),
                           fill=ac if talk else mix(bg, stroke, 0.6), anchor="mm")
            if tl < 0.07 and any(c["pose"] in ("blast", "hit") for c in s["chars"]):
                img = Image.blend(img, Image.new("RGB", img.size, (255, 255, 255)), 0.45)  # impact flash
                d = ImageDraw.Draw(img)
            title_col = hexc(pal["accent"])
            draw_title(d, s.get("overlay_text"), tl, th, title_col, bg)
            draw_caption(d, chunks, t, th)
            ff.stdin.write(img.tobytes())
            if fr and fr % 300 == 0:
                log(f"motion: frame {fr}/{total}")
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError("ffmpeg encode failed, see ffmpeg_visual.log")
    except BrokenPipeError:
        raise RuntimeError("ffmpeg pipe closed early:\n" + Path(wd / "ffmpeg_visual.log").read_text()[-1200:])
    log(f"motion: rendered {out.name} ({total} frames, cast={len(cast)})")


if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
