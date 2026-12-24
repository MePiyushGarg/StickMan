"""Agent 2 - Dojo Fight & Motivation Script Agent.

Input : hook.json, config/story.json, config/rivals.json, skills/*.md
Output: work/<id>/script.json

4-beat episode arc (40-52 s, ~95-135 words, 14-22 tight beats):
  1. Cold Open Clash -> 2. Escalating Fight (using past unlocked moves) ->
  3. Rival Counter & Defeat (silence_drop) -> 4. Manga Close-Up Lesson + Skill Unlock + Rise Up.
"""
import sys

from .arenas import ARENAS
from .common import DATA, channel_cfg, jload, jsave, log, story, workdir
from .fighters import get_hero, get_rival, is_original
from .hook_agent import EMOTIONS, POSES, PROPS
from .llm import generate_json
from .skills_loader import load_skills

CAMERAS = ["zoom_in", "zoom_out", "shake", "pan", "static", "dutch_shake"]
SFX = [
    "whoosh", "light_hit", "heavy_impact", "slash", "clash",
    "power_up", "sub_drop", "shatter", "heartbeat", "unlock",
]
MOODS = ["tense", "dark", "uplifting"]
WPS = 2.65
CLICHES = ("believe in yourself", "never give up", "you got this", "work hard play hard")

SYSTEM = (
    "You are the lead fight choreographer and stoic motivation writer for Stick Riot — an anime-inspired "
    "stickman martial-arts Shorts series. Every episode fuses fast kinetic combat choreography with a razor-sharp "
    "behavioral insight earned through defeat. Return ONLY valid JSON."
)


def _validate(sc):
    errs = []
    scenes = sc.get("scenes") or []
    words = sum(len(str(s.get("narration", "")).split()) for s in scenes)
    if not 80 <= words <= 155:
        errs.append(f"word count {words} (need 85-145)")
    if not 13 <= len(scenes) <= 24:
        errs.append(f"{len(scenes)} scenes (need 14-22)")
    txt = str(sc).lower()
    if not is_original(txt):
        errs.append("contains banned franchise/character name")
    for cl in CLICHES:
        if cl in txt:
            errs.append(f"avoid generic cliche: '{cl}'")
            break
    if not any((s.get("silence_drop") for s in scenes)):
        errs.append("missing silence_drop on defeat/realization beat")
    if not any(any(c.get("pose") in ("closeup_face", "closeup_fist") for c in (s.get("chars") or [])) for s in scenes):
        errs.append("missing closeup_face or closeup_fist realization cut-in")
    return errs, words


def normalise(sc, hook, item):
    hero = get_hero()
    rival = get_rival(item.get("rival_id") or sc.get("rival_id"))
    rid = rival["id"]
    outcome = item.get("outcome") or sc.get("outcome") or "loss_learn"
    skill_name = (item.get("skill_unlocked") or sc.get("skill_unlocked") or rival["skill_unlocked"])[:32]
    lesson_text = (item.get("lesson") or sc.get("lesson") or rival["lesson"])[:140]

    # Always lock cast to hero + rival (strict 1v1 clarity)
    cast = [
        {"id": "hero", "name": hero["name"], "accessory": hero["accessory"], "color": hero["color"], "weapon": "none", "voice": "hero"},
        {"id": rid, "name": rival["name"], "accessory": rival["accessory"], "color": rival["color"],
         "secondary": rival.get("secondary", "#FFFFFF"), "fill_mode": rival.get("fill_mode", "solid"),
         "weapon": rival.get("weapon", "katana"), "voice": rival.get("voice", "rival_deep")},
    ]
    valid_ids = {"hero", rid}

    raw_scenes = sc.get("scenes") or []
    scenes = []
    for i, s in enumerate(raw_scenes[:24]):
        spk = str(s.get("speaker", "hero")).lower()
        if spk not in valid_ids:
            spk = rid if ("rival" in spk or spk in ("foe", "enemy", "boss", rival["name"].lower())) else "hero"
        narr = str(s.get("narration", "")).strip()
        if not narr:
            continue
        chars = []
        for ch in (s.get("chars") or []):
            cid = str(ch.get("id", "hero")).lower()
            if cid not in valid_ids:
                cid = rid if cid != "hero" else "hero"
            if cid not in [x["id"] for x in chars]:
                pose = ch.get("pose") if ch.get("pose") in POSES else "idle"
                emo = ch.get("emotion") if ch.get("emotion") in EMOTIONS else "determined"
                prop = ch.get("prop") if ch.get("prop") in PROPS else None
                chars.append({"id": cid, "pose": pose, "emotion": emo, "prop": prop})
        if spk not in [x["id"] for x in chars]:
            chars.append({"id": spk, "pose": "guard", "emotion": "determined", "prop": None})
        # Ensure both fighters are visible during normal combat beats
        if len(chars) == 1 and not any(c["pose"] in ("closeup_face", "closeup_fist") for c in chars):
            other = rid if chars[0]["id"] == "hero" else "hero"
            chars.append({"id": other, "pose": "guard", "emotion": "determined", "prop": None})
        chars = sorted(chars[:2], key=lambda c: 0 if c["id"] == "hero" else 1)

        cam = s.get("camera") if s.get("camera") in CAMERAS else "static"
        sfx = s.get("sfx") if s.get("sfx") in SFX else None
        is_heavy = any(c["pose"] in ("clash", "heavy_impact", "blast", "beam_clash", "crater_down", "uppercut", "roundhouse") for c in chars)
        scenes.append({
            "speaker": spk,
            "narration": narr,
            "chars": chars,
            "camera": cam,
            "overlay_text": str(s.get("overlay_text") or "")[:32],
            "sfx": sfx,
            "impact_flash": bool(s.get("impact_flash", sfx in ("heavy_impact", "clash", "shatter", "sub_drop") or is_heavy)),
            "silence_drop": bool(s.get("silence_drop", False)),
            "skill_card": bool(s.get("skill_card", False)),
            "weapon_clash": bool(s.get("weapon_clash", sfx == "clash" or any(c["pose"] == "clash" for c in chars))),
            "beat_role": str(s.get("beat_role") or "fight"),
        })

    if not scenes:
        raise RuntimeError("Script returned 0 usable scenes")

    # Lock frame-1 hook + clash energy
    f0 = scenes[0]
    f0["speaker"] = "hero"
    if not f0["narration"].lower().startswith(hook["text"].lower()[:10]):
        f0["narration"] = hook["text"]
    f1 = hook.get("frame1") or {}
    h0 = next((c for c in f0["chars"] if c["id"] == "hero"), None)
    if h0 is None:
        h0 = {"id": "hero", "pose": "clash", "emotion": "determined", "prop": None}
        f0["chars"].insert(0, h0)
    if f1.get("pose") in POSES:
        h0["pose"] = f1["pose"]
    if f1.get("emotion") in EMOTIONS:
        h0["emotion"] = f1["emotion"]
    if f1.get("camera") in CAMERAS:
        f0["camera"] = f1["camera"]
    f0["overlay_text"] = (f1.get("overlay_text") or f"VS {rival['name']}")[:32]
    f0["impact_flash"] = True
    f0["sfx"] = f0["sfx"] or "clash"

    # Guarantee silence_drop + closeup cut-in exist near climax (~70-85%)
    if not any(s["silence_drop"] for s in scenes):
        idx = max(1, int(len(scenes) * 0.72))
        scenes[idx]["silence_drop"] = True
        scenes[idx]["sfx"] = "heartbeat"
        scenes[idx]["camera"] = "zoom_in"
    if not any(any(c["pose"] in ("closeup_face", "closeup_fist") for c in s["chars"]) for s in scenes):
        idx = max(1, int(len(scenes) * 0.76))
        scenes[idx]["chars"] = [{"id": "hero", "pose": "closeup_face", "emotion": "determined", "prop": None}]
        scenes[idx]["silence_drop"] = True
        scenes[idx]["camera"] = "zoom_in"
        scenes[idx]["beat_role"] = "realization"

    # Guarantee skill unlock card appears near the end on loss_learn or skill episodes
    if skill_name and not any(s["skill_card"] for s in scenes):
        idx = max(0, len(scenes) - 2)
        scenes[idx]["skill_card"] = True
        scenes[idx]["sfx"] = "unlock"
        scenes[idx]["beat_role"] = "unlock"

    # End on loop-friendly rise_up / guard stance
    last = scenes[-1]
    hero_last = next((c for c in last["chars"] if c["id"] == "hero"), None)
    if hero_last and hero_last["pose"] in ("down", "crater_down", "hit", "sad"):
        hero_last["pose"] = "rise_up"
        hero_last["emotion"] = "determined"

    # Provisional timestamps (voice_agent replaces with exact audio durations)
    t = 0.0
    for i, s in enumerate(scenes):
        s["n"] = i + 1
        d = max(1.1, len(s["narration"].split()) / WPS)
        s["t_start"], s["t_end"] = round(t, 2), round(t + d, 2)
        t += d

    arena = sc.get("arena") if sc.get("arena") in ARENAS else rival.get("arena", "dojo_monolith")
    mood = sc.get("mood") if sc.get("mood") in MOODS else ("tense" if outcome == "loss_learn" else "uplifting")

    return {
        "working_title": str(sc.get("working_title") or item.get("topic") or f"RIOT vs {rival['name']}")[:72],
        "rival_id": rid,
        "arena": arena,
        "mood": mood,
        "outcome": outcome,
        "skill_unlocked": skill_name,
        "lesson": lesson_text,
        "cast": cast,
        "scenes": scenes,
        "est_duration": round(t, 1),
    }


def run(item):
    cfg = channel_cfg()
    st = story()
    hero_st = st.get("hero") or {}
    rival = get_rival(item.get("rival_id"))
    hook = jload(workdir(item["id"]) / "hook.json")["winner"]
    skills_txt = load_skills(["beat_sync_choreography", "sakuga_impact_rules", "motivation_storytelling"])
    unlocked = [m["name"] if isinstance(m, dict) else str(m) for m in (hero_st.get("unlocked_moves") or [])]

    feedback, sc, errs = "", None, []
    for attempt in range(3):
        prompt = f"""SKILL RULEBOOKS:
{skills_txt}

EPISODE: {item.get('topic')} (Episode {item.get('episode', 1)})
PREMISE: {item.get('angle')}
OUTCOME: {item.get('outcome', 'loss_learn')}  ("loss_learn" = RIOT fights hard, loses, studies flaw, learns skill)
RIVAL: {rival['id']} ({rival['name']} — {rival['title']}), weapon={rival['weapon']}, signature_move={rival['signature_move']}
FIGHT STYLE: {rival['style']}
RIOT'S PREVIOUSLY UNLOCKED MOVES: {unlocked or ['None yet — Day 1 basics']}
SKILL TO UNLOCK: {item.get('skill_unlocked') or rival['skill_unlocked']}
CORE LESSON TO EARN: {item.get('lesson') or rival['lesson']}
ARENA: {rival.get('arena')} (options: {ARENAS})
OPENING LINE (Scene 1 spoken by hero, MUST begin with this): "{hook['text']}"
CONTINUITY: {item.get('previous', 'Opening clash of Season 1.')}
AUDIENCE: {cfg.get('audience')} / {cfg.get('language')}

Write a 40-50 second stickman martial-arts + motivation Short: **95-135 words TOTAL**, **14-20 scenes** (2-3s each).
MANDATORY 4-BEAT STRUCTURE:
1. Scenes 1-2 (Cold Open Clash): Instant collision, high energy, stakes named.
2. Scenes 3-9 (Escalating Fight): Fast trades using poses like dash, punch, kick, roundhouse, uppercut, slash, combo_flurry, parry, clash, block, beam_clash. If RIOT has unlocked moves, mention trying one.
3. Scenes 10-13 (Rival Counter & Defeat): {rival['name']} triggers "{rival['signature_move']}" -> RIOT gets hit/knockback -> crater_down / down.
4. Scenes 14-18 (Realization + Skill Unlock + Rise Up):
   - Trigger `"silence_drop": true` on the turning-point realization beat with `"sfx": "heartbeat"`.
   - Cut to `"chars": [{{"id": "hero", "pose": "closeup_face", "emotion": "determined"}}]` (or `"closeup_fist"`).
   - Deliver the stoic lesson cleanly (no clichés).
   - Trigger `"skill_card": true` with `"sfx": "unlock"` on the unlock beat.
   - Final scene: hero uses `"rise_up"` (loop-ready back into the next battle).

SPEAKERS: Only `"hero"` or `"{rival['id']}"`. Keep lines sharp (3-9 words each).
OVERLAY_TEXT: <= 4 words, use on at most 5 scenes (e.g. "VS {rival['name']}", "{rival['signature_move'].upper()}", "LESSON LEARNED"), else "".
CAMERAS: {CAMERAS}
SFX: {SFX} or null.
MOOD: {MOODS}
{feedback}

Output JSON:
{{"working_title": str, "mood": str, "arena": str, "rival_id": "{rival['id']}",
 "outcome": "{item.get('outcome', 'loss_learn')}", "skill_unlocked": "{item.get('skill_unlocked') or rival['skill_unlocked']}",
 "lesson": str,
 "scenes": [{{"speaker": "hero"|"{rival['id']}", "narration": str, "beat_role": "hook"|"fight"|"counter"|"defeat"|"realization"|"unlock"|"outro",
   "chars": [{{"id": "hero"|"{rival['id']}", "pose": one of {POSES}, "emotion": one of {EMOTIONS}, "prop": one of {PROPS} or null}}],
   "camera": str, "overlay_text": str, "sfx": str|null, "impact_flash": bool, "silence_drop": bool, "skill_card": bool, "weapon_clash": bool}}]}}"""

        sc = generate_json(SYSTEM, prompt, temperature=0.88)
        errs, _ = _validate(sc)
        if not errs:
            break
        log(f"script attempt {attempt + 1} flagged: {errs}")
        feedback = "PREVIOUS ATTEMPT FAILED: " + "; ".join(errs) + ". Fix all of these."

    out = normalise(sc, hook, item)
    out.update({
        "id": item["id"],
        "hook": hook["text"],
        "words": sum(len(s["narration"].split()) for s in out["scenes"]),
        "validation_errors": errs,
    })
    jsave(workdir(item["id"]) / "script.json", out)
    log(f"script: {out['words']} words, {len(out['scenes'])} scenes, rival={out['rival_id']}, skill={out['skill_unlocked']!r}, ~{out['est_duration']}s")
    return out


if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
