"""Agent 3 - Motion Graphics & Stickman Animation Agent (Pillow renderer -> FFmpeg pipe).

Input : script.json, timing.json, config/brand_theme.json
Output: work/<id>/visual.mp4  (1080x1920, 30 fps, silent, kinetic captions baked in)

Camera zoom / pan / impact shake are applied per frame in the renderer so they are frame-exact;
the composer adds an FFmpeg vignette pass on top.
"""
import functools
import math
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .common import ASSETS, DATA, ROOT, jload, log, theme, workdir

W, H, FPS = 1080, 1920, 30
HERO_CX, HERO_HIP_Y, BASE_SCALE = 540, 1030, 1.25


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


@functools.lru_cache(maxsize=64)
def font(size, path=None):
    cands = ([str(ROOT / path)] if path else []) + FONT_FALLBACKS
    for c in cands:
        if Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


# ---------- poses (units: hip = origin, y down) ----------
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
}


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
def camera(kind, tl, dur, rng):
    p = tl / max(dur, 0.01)
    if kind == "zoom_in":
        return 1.0 + 0.28 * ease(p), 0, 0
    if kind == "zoom_out":
        return 1.28 - 0.28 * ease(p), 0, 0
    if kind == "shake":
        amp = 30 * max(0.0, 1 - tl / 0.4)
        return 1.12, rng.uniform(-amp, amp), rng.uniform(-amp, amp)
    if kind == "pan":
        return 1.08, -70 + 140 * ease(p), 0
    return 1.0, 0, 0


# ---------- drawing primitives ----------
def tline(d, a, b, w, col):
    d.line([a, b], fill=col, width=w)
    r = w / 2
    for x, y in (a, b):
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)


def draw_face(d, c, r, emo, col, accent, w, glow_eyes):
    cx, cy = c
    ec = accent if glow_eyes else col
    ex, ey, er = 0.36 * r, -0.10 * r, max(3, 0.10 * r)
    lw = max(3, w // 2)
    if glow_eyes:
        for k in (2.6, 1.8):
            hc = mix(accent, hexc("#000000"), 0.7)
            for sx in (-1, 1):
                d.ellipse([cx + sx * ex - er * k, cy + ey - er * k, cx + sx * ex + er * k, cy + ey + er * k], fill=hc)

    def eyes_dots():
        for sx in (-1, 1):
            d.ellipse([cx + sx * ex - er, cy + ey - er, cx + sx * ex + er, cy + ey + er], fill=ec)

    if emo == "shock":
        for sx in (-1, 1):
            R = 0.2 * r
            d.ellipse([cx + sx * ex - R, cy + ey - R, cx + sx * ex + R, cy + ey + R], outline=ec, width=lw)
            d.ellipse([cx + sx * ex - er * .6, cy + ey - er * .6, cx + sx * ex + er * .6, cy + ey + er * .6], fill=ec)
        d.ellipse([cx - 0.14 * r, cy + 0.28 * r, cx + 0.14 * r, cy + 0.66 * r], outline=col, width=lw)
    elif emo == "happy":
        eyes_dots()
        d.arc([cx - 0.38 * r, cy + 0.10 * r, cx + 0.38 * r, cy + 0.58 * r], 15, 165, fill=col, width=lw)
    elif emo == "sad":
        eyes_dots()
        d.arc([cx - 0.3 * r, cy + 0.42 * r, cx + 0.3 * r, cy + 0.80 * r], 195, 345, fill=col, width=lw)
        d.line([(cx - 0.6 * r, cy - 0.3 * r), (cx - 0.2 * r, cy - 0.45 * r)], fill=col, width=lw)
        d.line([(cx + 0.6 * r, cy - 0.3 * r), (cx + 0.2 * r, cy - 0.45 * r)], fill=col, width=lw)
    elif emo == "angry":
        eyes_dots()
        d.line([(cx - 0.6 * r, cy - 0.45 * r), (cx - 0.15 * r, cy - 0.22 * r)], fill=col, width=lw)
        d.line([(cx + 0.6 * r, cy - 0.45 * r), (cx + 0.15 * r, cy - 0.22 * r)], fill=col, width=lw)
        d.line([(cx - 0.3 * r, cy + 0.5 * r), (cx + 0.3 * r, cy + 0.5 * r)], fill=col, width=lw)
    elif emo == "think":
        eyes_dots()
        d.line([(cx + 0.15 * r, cy - 0.5 * r), (cx + 0.6 * r, cy - 0.38 * r)], fill=col, width=lw)
        d.line([(cx - 0.2 * r, cy + 0.5 * r), (cx + 0.25 * r, cy + 0.42 * r)], fill=col, width=lw)
    else:
        eyes_dots()
        d.line([(cx - 0.3 * r, cy + 0.45 * r), (cx + 0.3 * r, cy + 0.45 * r)], fill=col, width=lw)


def draw_hero(d, pose, cam, col, glow_col, th, emo, t):
    z, dx, dy = cam
    k = BASE_SCALE * z
    bob = math.sin(t * math.tau * 1.2) * 6 * k
    hero = th["hero"]
    pal = th["palette"]
    accent, bg = hexc(pal["accent"]), hexc(pal["background"])

    def T(p):
        return (HERO_CX + dx + p[0] * k, HERO_HIP_Y + dy + bob + p[1] * k)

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
    acc = hero["accessory"]
    draw_face(d, hc, r, emo, col, accent, w, acc == "glow_eyes")
    if acc == "scarf":
        n = T(pose["neck"])
        sway = math.sin(t * 5) * 10 * k
        tline(d, (n[0] - 52 * k, n[1] + 8 * k), (n[0] + 52 * k, n[1] + 8 * k), int(w * 1.1), accent)
        tline(d, (n[0] + 34 * k, n[1] + 12 * k), (n[0] + 56 * k + sway, n[1] + 95 * k), int(w * .8), accent)
        tline(d, (n[0] + 56 * k + sway, n[1] + 95 * k), (n[0] + 38 * k + sway * 1.4, n[1] + 150 * k), int(w * .8), accent)
    elif acc == "cap":
        d.pieslice([hc[0] - r, hc[1] - r, hc[0] + r, hc[1] + r], 180, 360, fill=accent)
        tline(d, (hc[0] - r * .1, hc[1] - r * .02), (hc[0] + r * 1.35, hc[1] - r * .02), max(5, int(w * .7)), accent)
    return T


def draw_prop(d, kind, anchor, k, t, tl, col, accent, bg):
    s = ease(tl / 0.2) * k
    if s <= 0.05:
        return
    x, y = anchor
    lw = max(4, int(7 * s))
    if kind == "money":
        d.rounded_rectangle([x - 70 * s, y - 40 * s, x + 70 * s, y + 40 * s], 8, fill=bg, outline=col, width=lw)
        d.text((x, y), "$", font=font(int(70 * s)), fill=accent, anchor="mm")
    elif kind == "phone":
        d.rounded_rectangle([x - 34 * s, y - 62 * s, x + 34 * s, y + 62 * s], 12, fill=bg, outline=col, width=lw)
        d.rectangle([x - 24 * s, y - 46 * s, x + 24 * s, y + 38 * s], fill=mix(bg, accent, .35))
    elif kind == "clock":
        d.ellipse([x - 60 * s, y - 60 * s, x + 60 * s, y + 60 * s], fill=bg, outline=col, width=lw)
        a = t * 3
        d.line([(x, y), (x + 45 * s * math.sin(a), y - 45 * s * math.cos(a))], fill=accent, width=lw)
        d.line([(x, y), (x + 28 * s * math.sin(a / 12), y - 28 * s * math.cos(a / 12))], fill=col, width=lw)
    elif kind in ("question", "exclaim"):
        d.text((x, y + math.sin(t * 6) * 8 * s), "?" if kind == "question" else "!", font=font(int(170 * s)),
               fill=accent, anchor="mm", stroke_width=int(6 * s), stroke_fill=bg)
    elif kind == "bulb":
        d.ellipse([x - 48 * s, y - 60 * s, x + 48 * s, y + 36 * s], fill=mix(bg, accent, .5), outline=accent, width=lw)
        d.rectangle([x - 22 * s, y + 36 * s, x + 22 * s, y + 66 * s], outline=col, width=lw)
    elif kind == "heart":
        d.text((x, y), "♥", font=font(int(160 * s)), fill=accent, anchor="mm")
    elif kind in ("chart_up", "chart_down"):
        pts = [(-80, 50), (-30, 10), (10, 30), (70, -50)] if kind == "chart_up" else [(-80, -50), (-30, -10), (10, -30), (70, 50)]
        d.line([(x + a * s, y + b * s) for a, b in pts], fill=accent if kind == "chart_up" else col, width=lw + 3, joint="curve")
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
    if chunk is None or t > chunk[-1]["e"] + 0.6:
        return
    sz = cap["size"]
    sz_zone = cap["safe_zone"]
    left, right = sz_zone["left"] * W, (1 - sz_zone["right"]) * W
    avail = right - left
    f = font(sz, cap.get("font"))
    texts = [w["w"].upper() for w in chunk]
    space = f.getlength(" ")
    total = sum(f.getlength(x) for x in texts) + space * (len(texts) - 1)
    while total > avail and sz > 40:
        sz -= 4
        f = font(sz, cap.get("font"))
        space = f.getlength(" ")
        total = sum(f.getlength(x) for x in texts) + space * (len(texts) - 1)
    x = (left + right) / 2 - total / 2
    y = cap["y_center"] * H
    cur_idx = max(i for i, w in enumerate(chunk) if w["s"] <= t + 0.02)
    for i, tx in enumerate(texts):
        colr = hexc(cap["highlight_color"] if i == cur_idx else cap["text_color"])
        d.text((x, y), tx, font=f, fill=colr, anchor="lm",
               stroke_width=cap.get("stroke_px", 8), stroke_fill=hexc(cap.get("stroke_color", "#000000")))
        x += f.getlength(tx) + space


def draw_overlay(d, text, tl, th, bg):
    if not text:
        return
    s = 0.75 + 0.25 * ease(tl / 0.18)
    f = font(int(104 * s), th["captions"].get("font"))
    sz = th["captions"]["safe_zone"]
    maxw = (1 - sz["left"] - sz["right"]) * W
    lines = wrap(text.upper(), f, maxw)
    y = H * 0.20
    for ln in lines:
        d.text(((sz["left"] * W + (1 - sz["right"]) * W) / 2, y), ln, font=f, fill=hexc(th["palette"]["accent"]),
               anchor="mm", stroke_width=8, stroke_fill=bg)
        y += 116


def draw_bg(d, th, z, dx, scroll):
    pal = th["palette"]
    d.rectangle([0, 0, W, H], fill=hexc(pal["background"]))
    if not th.get("grid", True):
        return
    gc = hexc(pal.get("grid") or "#1F242C")
    gz = 1 + (z - 1) * 0.5
    sp = 90 * gz
    ox = (scroll - dx * 0.5) % sp
    x = -sp + ox
    while x < W + sp:
        d.line([(x, 0), (x, H)], fill=gc, width=2)
        x += sp
    y = (HERO_HIP_Y + 260 * BASE_SCALE * gz) % sp
    yy = y - sp * 30
    while yy < H + sp:
        d.line([(0, yy), (W, yy)], fill=gc, width=2)
        yy += sp


# ---------- main ----------
def run(item):
    wd = workdir(item["id"])
    sc, tm, th = jload(wd / "script.json"), jload(wd / "timing.json"), theme()
    pal = th["palette"]
    bg, stroke, accent = hexc(pal["background"]), hexc(pal["stroke"]), hexc(pal["accent"])
    glow = mix(bg, accent, 0.28)
    scenes = [{**s, **t} for s, t in zip(sc["scenes"], tm["scenes"])]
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
            tl, dur = t - s["start"], s["end"] - s["start"]
            rng = random.Random(fr)
            cam = camera(s["camera"], tl, dur, rng)
            if s["pose"] == "run":
                scroll += 420 / FPS
            cur = pose_at(s["pose"], t)
            if si > 0:
                prev = pose_at(scenes[si - 1]["pose"], s["start"])
                cur = blend(prev, cur, ease(tl / 0.22))
            emo = s["emotion"]
            col = accent if emo in ("shock", "angry") and tl < 0.9 else stroke
            img = Image.new("RGB", (W, H))
            d = ImageDraw.Draw(img)
            draw_bg(d, th, cam[0], cam[1], scroll)
            T = draw_hero(d, cur, cam, col, glow, th, emo, t)
            if s.get("prop"):
                k = BASE_SCALE * cam[0]
                if s["prop"] in ("question", "exclaim", "bulb", "heart"):
                    anchor = (T(cur["head"])[0] + 150 * k, T(cur["head"])[1] - 140 * k)
                else:
                    ax, ay = T(cur["hand_r"])
                    anchor = (ax, ay - 70 * k)
                draw_prop(d, s["prop"], anchor, k, t, tl, stroke, accent, bg)
            draw_overlay(d, s.get("overlay_text"), tl, th, bg)
            draw_caption(d, chunks, t, th)
            ff.stdin.write(img.tobytes())
            if fr and fr % 300 == 0:
                log(f"motion: frame {fr}/{total}")
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError("ffmpeg encode failed, see ffmpeg_visual.log")
    except BrokenPipeError:
        raise RuntimeError("ffmpeg pipe closed early:\n" + Path(wd / "ffmpeg_visual.log").read_text()[-1200:])
    log(f"motion: rendered {out.name} ({total} frames)")


if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
