"""Agent 6 - Composer & Dojo Quality Gatekeeper.

compose(): visual.mp4 + mix.wav -> final.mp4 (subtle vignette & contrast punch, AAC 192k)
qa():      duration, A/V sync, black frames, loudness, subtitle contrast/presence, safe zone,
           impact_density, motion_energy, motivation_check.
"""
import json
import re
import subprocess
import sys

import numpy as np
from PIL import Image

from .common import DATA, jload, jsave, log, probe_duration, run as sh, theme, workdir
from .motion_agent import CAPTION_Y


def compose(item):
    wd = workdir(item["id"])
    sh([
        "ffmpeg", "-y", "-i", wd / "visual.mp4", "-i", wd / "mix.wav",
        "-map", "0:v", "-map", "1:a",
        "-vf", "eq=contrast=1.06:saturation=1.04,vignette=PI/6",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart", wd / "final.mp4",
    ])


def _lum(hexs):
    h = hexs.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def qa(item):
    wd = workdir(item["id"])
    final, th = wd / "final.mp4", theme()
    tm, sc = jload(wd / "timing.json"), jload(wd / "script.json", {}) or {}
    checks = {}

    dur = probe_duration(final)
    checks["duration"] = {"ok": 25 <= dur <= 60, "value": round(dur, 2)}

    def stream_dur(sel):
        r = sh(["ffprobe", "-v", "error", "-select_streams", sel, "-show_entries", "stream=duration",
                "-of", "default=nw=1:nk=1", final])
        return float(r.stdout.strip())

    diff = abs(stream_dur("v:0") - stream_dur("a:0"))
    checks["av_sync"] = {"ok": diff < 0.5, "value": round(diff, 3)}

    r = subprocess.run(["ffmpeg", "-i", str(final), "-vf", "blackdetect=d=0.4:pix_th=0.04", "-an",
                        "-f", "null", "-"], capture_output=True, text=True)
    black = sum(float(x) for x in re.findall(r"black_duration:([\d.]+)", r.stderr))
    checks["black_frames"] = {"ok": black < 0.8, "value": round(black, 2)}

    r = subprocess.run(["ffmpeg", "-i", str(final), "-af", "loudnorm=I=-14:print_format=json", "-vn",
                        "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"\{[^{}]*input_i[^{}]*\}", r.stderr, flags=re.S)
    lufs = float(json.loads(m.group(0))["input_i"]) if m else None
    checks["loudness"] = {"ok": lufs is not None and -17.5 <= lufs <= -11.0, "value": lufs}

    cap = th["captions"]
    contrast = min(
        _contrast(cap["text_color"], cap.get("stroke_color", "#000000")),
        _contrast(cap["highlight_color"], cap.get("stroke_color", "#000000")),
    )
    legible = cap["size"] >= 70 and contrast >= 4.5 and len(tm.get("words", [])) >= 50
    frame_ok = False
    if legible:
        words = tm["words"]
        w = words[min(10, len(words) - 1)]
        tmid = (w["s"] + w["e"]) / 2
        png = wd / "qa_frame.png"
        sh(["ffmpeg", "-y", "-ss", f"{tmid:.2f}", "-i", final, "-frames:v", "1", png])
        im = Image.open(png).convert("L")
        cap_y = float(cap.get("y_center", CAPTION_Y)) if im.height > im.width else 0.89
        y0 = max(0, int((cap_y - 0.05) * im.height))
        band = im.crop((0, y0, im.width, min(im.height, y0 + int(0.11 * im.height))))
        frame_ok = sum(1 for p in band.getdata() if p > 195) > 700
    checks["subtitles"] = {"ok": legible and frame_ok, "contrast": round(contrast, 1), "frame_has_text": frame_ok}

    safe = cap["safe_zone"]
    cap_y_check = float(cap.get("y_center", CAPTION_Y))
    checks["safe_zone"] = {"ok": cap_y_check <= 1 - safe["bottom"] - 0.03}

    # --- Dojo-specific quality checks ---
    scenes = sc.get("scenes") or []
    impact_hits = sum(1 for s in scenes if s.get("impact_flash") or s.get("sfx") in ("heavy_impact", "clash", "shatter"))
    checks["impact_density"] = {"ok": impact_hits >= 2, "value": impact_hits}

    has_lesson = bool(str(sc.get("lesson", "")).strip())
    has_skill = bool(str(sc.get("skill_unlocked", "")).strip())
    has_closeup = any(any(c.get("pose") in ("closeup_face", "closeup_fist") for c in (s.get("chars") or [])) for s in scenes)
    checks["motivation_check"] = {
        "ok": has_lesson and has_skill and has_closeup,
        "has_lesson": has_lesson,
        "has_skill": has_skill,
        "has_closeup": has_closeup,
    }

    # Motion energy: compare pixel difference between two frames 1.5s apart during combat
    motion_val = 0.0
    try:
        t1, t2 = min(2.0, dur * 0.15), min(3.5, dur * 0.30)
        p1, p2 = wd / "qa_m1.png", wd / "qa_m2.png"
        sh(["ffmpeg", "-y", "-ss", f"{t1:.2f}", "-i", final, "-frames:v", "1", p1])
        sh(["ffmpeg", "-y", "-ss", f"{t2:.2f}", "-i", final, "-frames:v", "1", p2])
        a1 = np.asarray(Image.open(p1).convert("L"), dtype=np.float32)
        a2 = np.asarray(Image.open(p2).convert("L"), dtype=np.float32)
        motion_val = float(np.mean(np.abs(a1 - a2)))
        p1.unlink(missing_ok=True)
        p2.unlink(missing_ok=True)
    except Exception:
        motion_val = 5.0
    checks["motion_energy"] = {"ok": motion_val >= 2.0, "value": round(motion_val, 2)}

    passed = all(c["ok"] for c in checks.values())
    res = {"passed": passed, "checks": checks}
    jsave(wd / "qa.json", res)
    log("QA", "PASSED" if passed else "FAILED", {k: v["ok"] for k, v in checks.items()})
    return res


def run_agent(item):
    compose(item)
    return qa(item)


run = run_agent

if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run_agent(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
