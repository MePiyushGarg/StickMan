"""Agent 1 - Dojo Hook Agent. Output: work/<id>/hook.json"""
import sys

from .common import DATA, channel_cfg, jload, jsave, log, story, workdir
from .fighters import get_hero, get_rival, is_original
from .llm import generate_json
from .skills_loader import load_skills

POSES = [
    "idle", "guard", "dash", "run", "jump",
    "punch", "uppercut", "kick", "roundhouse", "slash", "combo_flurry",
    "clash", "parry", "block", "power", "blast", "beam_clash",
    "hit", "knockback", "crater_down", "down", "rise_up",
    "closeup_face", "closeup_fist",
    "think", "point", "shock", "sad", "celebrate", "shrug", "wave", "facepalm",
]
EMOTIONS = ["neutral", "determined", "angry", "shock", "sad", "think", "happy"]
PROPS = ["clock", "question", "exclaim", "bulb", "heart", "phone", "money", "chart_up", "chart_down"]

SYSTEM = (
    "You write ruthless, scroll-stopping frame-1 openers for Stick Riot — an anime-style stickman "
    "martial-arts & stoic motivation YouTube Shorts series where RIOT fights human weaknesses. "
    "Return ONLY valid JSON."
)


def run(item):
    cfg = channel_cfg()
    st = story()
    hero = get_hero()
    rival = get_rival(item.get("rival_id"))
    hero_st = st.get("hero") or {}
    rec = hero_st.get("record") or {"wins": 0, "losses": 0}
    day_num = item.get("episode", rec.get("losses", 0) + 1)
    skill_rules = load_skills(["beat_sync_choreography", "motivation_storytelling"])

    prompt = f"""SKILL RULES:
{skill_rules}

EPISODE: {item.get('topic')} (Episode {day_num})
OUTCOME: {item.get('outcome', 'loss_learn')}
HERO: {hero['name']} (Lv.{hero_st.get('level', 1)}, record {rec.get('wins', 0)}W-{rec.get('losses', 0)}L)
RIVAL WEAKNESS: {rival['name']} — {rival['title']} ({rival['style']})
SIGNATURE MOVE: {rival['signature_move']}
LESSON TARGET: {item.get('lesson') or rival['lesson']}
PREMISE: {item.get('angle')}
AUDIENCE: {cfg.get('audience')} / {cfg.get('language')}

Write 3 punchy cold-open spoken lines (MAX 8 words each, 1.5-2.5 seconds spoken).
Each line drops straight INTO a fight clash — no slow intros like "Welcome back" or "Today we learn".
Use 3 different triggers: direct_challenge, mid_clash_taunt, defeat_hook.
Score each 1-10 on stop-scroll tension AND emotional resonance. No clichés. 100% original.

Output:
{{"hooks": [{{"text": str, "trigger": str, "score": number,
  "frame1": {{"pose": one of {POSES}, "emotion": one of {EMOTIONS}, "prop": null,
              "camera": "shake"|"zoom_in"|"zoom_out",
              "overlay_text": str (max 4 words, e.g. "DAY {day_num}: VS {rival['name']}" or "{rival['name']} STRIKES")}}}}]}}"""

    data = generate_json(SYSTEM, prompt, temperature=0.9)
    hooks = data.get("hooks") or []
    ok = [h for h in hooks if h.get("text") and len(h["text"].split()) <= 10 and is_original(h["text"])] or hooks
    if not ok:
        ok = [{"text": f"{rival['name']} hits faster than I thought.", "trigger": "mid_clash_taunt", "score": 8,
               "frame1": {"pose": "clash", "emotion": "determined", "prop": None,
                          "camera": "shake", "overlay_text": f"VS {rival['name']}"}}]
    win = max(ok, key=lambda h: float(h.get("score", 0)))
    out = {"id": item["id"], "hooks": hooks, "winner": win}
    jsave(workdir(item["id"]) / "hook.json", out)
    log(f"hook: {win['text']!r} (score {win.get('score')})")
    return out


if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
