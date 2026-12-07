"""Agent 2 - Script Agent. Input: hook.json. Output: work/<id>/script.json (storyboard)."""
import sys

from .common import DATA, channel_cfg, jload, jsave, log, workdir
from .hook_agent import EMOTIONS, POSES, PROPS
from .llm import generate_json

CAMERAS = ["zoom_in", "zoom_out", "shake", "pan", "static"]
SFX = ["whoosh", "pop", "vine_boom", "ding", "scribble"]
MOODS = ["lofi", "tense", "funny", "curious", "uplifting", "dark"]
WPS = 2.7  # provisional words per second; voice agent replaces with real timings

SYSTEM = "You are a punchy Shorts scriptwriter and storyboarder. Return ONLY valid JSON."


def validate(sc, hook):
    errs = []
    scenes = sc.get("scenes", [])
    words = sum(len(s["narration"].split()) for s in scenes)
    if not 90 <= words <= 125:
        errs.append(f"word count {words} (need 90-125)")
    if not 12 <= len(scenes) <= 22:
        errs.append(f"{len(scenes)} scenes (need 12-22, one beat per 2-3 s)")
    last = scenes[-1]["narration"].strip() if scenes else ""
    if last.endswith((".", "!", "?")):
        errs.append("last line must NOT end with terminal punctuation - it must flow into the hook")
    return errs, words


def normalise(sc, hook):
    for s in sc["scenes"]:
        s["pose"] = s.get("pose") if s.get("pose") in POSES else "idle"
        s["emotion"] = s.get("emotion") if s.get("emotion") in EMOTIONS else "neutral"
        s["prop"] = s.get("prop") if s.get("prop") in PROPS else None
        s["camera"] = s.get("camera") if s.get("camera") in CAMERAS else "static"
        s["sfx"] = s.get("sfx") if s.get("sfx") in SFX else None
        s["overlay_text"] = (s.get("overlay_text") or "")[:28]
    if sc.get("mood") not in MOODS:
        sc["mood"] = "lofi"
    first = sc["scenes"][0]
    if not first["narration"].lower().startswith(hook["text"].lower()[:12]):
        first["narration"] = hook["text"]
    f1 = hook.get("frame1") or {}
    for k in ("pose", "emotion", "prop", "camera", "overlay_text"):
        if f1.get(k) and (k not in ("pose", "emotion", "prop", "camera") or f1[k] in
                          {"pose": POSES, "emotion": EMOTIONS, "prop": PROPS, "camera": CAMERAS}[k]):
            first[k] = f1[k]
    t = 0.0
    for i, s in enumerate(sc["scenes"]):
        s["n"] = i + 1
        d = len(s["narration"].split()) / WPS
        s["t_start"], s["t_end"] = round(t, 2), round(t + d, 2)
        t += d
    sc["est_duration"] = round(t, 1)
    return sc


def run(item):
    cfg = channel_cfg()
    hook = jload(workdir(item["id"]) / "hook.json")["winner"]
    feedback, sc = "", None
    for attempt in range(3):
        prompt = f"""Topic: {item['topic']} | Angle: {item['angle']} | Emotion: {item['emotion']}
Audience/language: {cfg.get('audience')} / {cfg.get('language')}
Opening hook (scene 1 MUST begin with exactly this): "{hook['text']}"

Write a 35-50 second narration: 90-125 words TOTAL, zero fluff, conversational, vivid.
Rules:
- New visual beat every 2-3 seconds: 12-22 scenes of ~5-9 words each.
- SEAMLESS LOOP: the final scene must END WITHOUT terminal punctuation, as an unfinished clause that
  grammatically flows into the hook when the video restarts (e.g. last line "...and that is the real reason" -> hook "nobody talks about this").
- End the story with a payoff in the second-to-last scene; keep the last scene as the loop bridge.
{feedback}
Per scene choose visuals: pose in {POSES}; emotion in {EMOTIONS}; prop in {PROPS} or null;
camera in {CAMERAS} (use 'shake' on shocking punchlines); overlay_text <=4 words or "";
sfx in {SFX} or null (use on punchlines/reveals).
Also choose "mood" for background music from {MOODS} and a "working_title".
Output: {{"working_title": str, "mood": str, "scenes": [{{"narration": str, "pose": str, "emotion": str,
 "prop": str|null, "camera": str, "overlay_text": str, "sfx": str|null}}]}}"""
        sc = generate_json(SYSTEM, prompt, temperature=0.8)
        errs, words = validate(sc, hook)
        if not errs:
            break
        log(f"script attempt {attempt + 1} rejected: {errs}")
        feedback = "PREVIOUS ATTEMPT FAILED: " + "; ".join(errs) + ". Fix all of these."
    sc = normalise(sc, hook)
    sc.update({"id": item["id"], "hook": hook["text"], "words": sum(len(s['narration'].split()) for s in sc['scenes']),
               "validation_errors": errs})
    jsave(workdir(item["id"]) / "script.json", sc)
    log(f"script: {sc['words']} words, {len(sc['scenes'])} scenes, ~{sc['est_duration']}s")
    return sc


if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
