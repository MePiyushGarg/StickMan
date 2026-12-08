"""Agent 2 - Script Agent (funny multi-character skits).
Input : hook.json.  Output: work/<id>/script.json  (cast + timestamped scene storyboard)

script.json = {"cast": [{"id","name","accessory","voice"}], "mood", "scenes": [
   {"speaker": id, "narration": str, "chars": [{"id","pose","emotion","prop"}],
    "camera", "overlay_text", "sfx"}]}
Up to 3 characters. cast[0] is always id "hero" (the channel's recurring stickman).
"""
import sys

from .common import DATA, channel_cfg, jload, jsave, log, workdir
from .hook_agent import EMOTIONS, POSES, PROPS
from .llm import generate_json

CAMERAS = ["zoom_in", "zoom_out", "shake", "pan", "static"]
SFX = ["whoosh", "pop", "vine_boom", "ding", "scribble"]
MOODS = ["lofi", "tense", "funny", "curious", "uplifting", "dark"]
ACCESSORIES = ["none", "glasses", "cap", "tie", "hair", "tophat"]
VOICES = ["hero", "male_deep", "male_young", "female", "female_young", "old_man"]
WPS = 2.7  # provisional words per second; the voice agent replaces this with real timings

SYSTEM = ("You are a comedy writer for viral animated stickman Shorts: sharp, relatable, escalating, "
          "with a real punchline. Return ONLY valid JSON.")


def validate(sc):
    errs = []
    scenes = sc.get("scenes", [])
    words = sum(len(s["narration"].split()) for s in scenes)
    if not 90 <= words <= 125:
        errs.append(f"word count {words} (need 90-125)")
    if not 12 <= len(scenes) <= 22:
        errs.append(f"{len(scenes)} scenes (need 12-22, one beat per 2-3 seconds)")
    if scenes and scenes[-1]["narration"].strip().endswith((".", "!", "?")):
        errs.append("last line must NOT end with terminal punctuation - it must flow into the hook")
    ids = {c.get("id") for c in sc.get("cast", [])}
    if not 1 <= len(ids) <= 3:
        errs.append("cast must have 1-3 characters")
    bad = [s.get("speaker") for s in scenes if s.get("speaker") not in ids]
    if bad:
        errs.append(f"speaker not in cast: {set(bad)}")
    return errs, words


def normalise(sc, hook):
    cast = sc["cast"][:3]
    old_first = cast[0]["id"]
    ren = {old_first: "hero"}
    cast[0]["id"] = "hero"
    cast[0]["voice"] = "hero"
    for c in cast[1:]:
        c["id"] = "".join(ch for ch in c["id"].lower() if ch.isalnum()) or "friend"
        if c["id"] == "hero":
            c["id"] = "friend"
        c["accessory"] = c.get("accessory") if c.get("accessory") in ACCESSORIES else "glasses"
        c["voice"] = c.get("voice") if c.get("voice") in VOICES[1:] else "male_young"
    for c in cast:
        c["name"] = (c.get("name") or c["id"]).upper()[:10]
    sc["cast"] = cast
    ids = {c["id"] for c in cast}
    for s in sc["scenes"]:
        s["speaker"] = ren.get(s.get("speaker"), s.get("speaker"))
        if s["speaker"] not in ids:
            s["speaker"] = "hero"
        chars = []
        for ch in s.get("chars") or []:
            cid = ren.get(ch.get("id"), ch.get("id"))
            if cid in ids and cid not in [x["id"] for x in chars]:
                chars.append({"id": cid,
                              "pose": ch.get("pose") if ch.get("pose") in POSES else "idle",
                              "emotion": ch.get("emotion") if ch.get("emotion") in EMOTIONS else "neutral",
                              "prop": ch.get("prop") if ch.get("prop") in PROPS else None})
        if s["speaker"] not in [x["id"] for x in chars]:
            chars = (chars[:2] if len(chars) >= 3 else chars) + [
                {"id": s["speaker"], "pose": "idle", "emotion": "neutral", "prop": None}]
        s["chars"] = chars[:3]
        s["camera"] = s.get("camera") if s.get("camera") in CAMERAS else "static"
        s["sfx"] = s.get("sfx") if s.get("sfx") in SFX else None
        s["overlay_text"] = (s.get("overlay_text") or "")[:30]
    if sc.get("mood") not in MOODS:
        sc["mood"] = "funny"
    first = sc["scenes"][0]
    first["speaker"] = "hero"
    if not first["narration"].lower().startswith(hook["text"].lower()[:12]):
        first["narration"] = hook["text"]
    if "hero" not in [c["id"] for c in first["chars"]]:
        first["chars"] = [{"id": "hero", "pose": "idle", "emotion": "neutral", "prop": None}] + first["chars"][:2]
    f1 = hook.get("frame1") or {}
    hc = next(c for c in first["chars"] if c["id"] == "hero")
    if f1.get("pose") in POSES:
        hc["pose"] = f1["pose"]
    if f1.get("emotion") in EMOTIONS:
        hc["emotion"] = f1["emotion"]
    if f1.get("prop") in PROPS:
        hc["prop"] = f1["prop"]
    if f1.get("camera") in CAMERAS:
        first["camera"] = f1["camera"]
    if f1.get("overlay_text"):
        first["overlay_text"] = f1["overlay_text"][:30]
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
    feedback, sc, errs = "", None, []
    for attempt in range(3):
        prompt = f"""Skit idea: {item['topic']}
Premise: {item['angle']} | Target emotion: {item['emotion']}
Audience/language: {cfg.get('audience')} / {cfg.get('language')} | Style: {cfg.get('niche')}
Opening line (scene 1, spoken by the hero, must begin with exactly this): "{hook['text']}"

Write a FUNNY 35-50 second stickman comedy skit, 90-125 words TOTAL, all spoken as dialogue/monologue by characters.
COMEDY RULES: relatable setup in 2 beats -> escalate absurdly -> a clear punchline in the second-to-last scene.
Specific, visual, surprising. No facts, no lecture, no narrator voice. Jokes must work in English for a global audience.
CAST: 1 to 3 characters.
- cast[0] is the hero (id "hero"), the channel's recurring stickman. Use extra characters (friend, boss, mom, cat-owner...)
  ONLY if the joke needs a second voice; solo monologues are fine.
- Each extra character: id (one lowercase word), name (<=8 letters), accessory in {ACCESSORIES}, voice in {VOICES[1:]}.
SCENES: 12-22 scenes of ~4-9 words, a new visual beat every 2-3 seconds. Each scene has one "speaker" (a cast id) and a
"chars" list of EVERY character visible in that scene (1-3, must include the speaker) with pose in {POSES},
emotion in {EMOTIONS}, prop in {PROPS} or null. Non-speakers should react (shock, facepalm, think...).
SEAMLESS LOOP: the final scene must END WITHOUT terminal punctuation, an unfinished clause that grammatically flows
into the opening line when the video restarts. Final scene is spoken by the hero.
camera in {CAMERAS} ('shake' on punchlines); overlay_text = a SHORT title shown above the characters (<=4 words,
like "3 AM THOUGHTS" or "THE NEXT DAY"), use it on at most 5 scenes, otherwise "";
sfx in {SFX} or null (use vine_boom/ding/pop on punchlines).
"mood" from {MOODS}. Also "working_title".
{feedback}
Output: {{"working_title": str, "mood": str,
 "cast": [{{"id": "hero", "name": str, "accessory": str, "voice": "hero"}}, ...],
 "scenes": [{{"speaker": str, "narration": str, "chars": [{{"id": str, "pose": str, "emotion": str, "prop": str|null}}],
              "camera": str, "overlay_text": str, "sfx": str|null}}]}}"""
        sc = generate_json(SYSTEM, prompt, temperature=0.9)
        errs, words = validate(sc)
        if not errs:
            break
        log(f"script attempt {attempt + 1} rejected: {errs}")
        feedback = "PREVIOUS ATTEMPT FAILED: " + "; ".join(errs) + ". Fix all of these."
    sc = normalise(sc, hook)
    sc.update({"id": item["id"], "hook": hook["text"],
               "words": sum(len(s['narration'].split()) for s in sc['scenes']), "validation_errors": errs})
    jsave(workdir(item["id"]) / "script.json", sc)
    log(f"script: {sc['words']} words, {len(sc['scenes'])} scenes, cast={[c['id'] for c in sc['cast']]}, ~{sc['est_duration']}s")
    return sc


if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
