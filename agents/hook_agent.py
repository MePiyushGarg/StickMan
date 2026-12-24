"""Agent 1 - Hook Agent (funny skits). Output: work/<id>/hook.json"""
import sys

from .common import channel_cfg, jload, jsave, log, workdir
from .llm import generate_json

POSES = ["idle", "point", "shock", "think", "shrug", "celebrate", "sad", "wave", "facepalm", "run",
         "punch", "kick", "slash", "block", "jump", "hit", "down", "power", "blast"]
EMOTIONS = ["neutral", "happy", "sad", "shock", "angry", "think"]
PROPS = ["money", "phone", "clock", "question", "exclaim", "bulb", "heart", "chart_up", "chart_down"]

SYSTEM = ("You write scroll-stopping openers for animated stickman FIGHT Shorts. "
          "Return ONLY valid JSON.")


def run(item):
    cfg = channel_cfg()
    prompt = f"""Fight idea: {item['topic']}
Premise: {item['angle']}
Target emotion: {item['emotion']}
Audience/language: {cfg.get('audience')} / {cfg.get('language')}
Channel style: {cfg.get('niche')}

Write 3 opening lines for a stickman fight scene, each spoken in 1.5-2.5 seconds (MAX 8 words).
They must be spoken BY a character (a complaint, a confession, an absurd statement, a relatable thought),
not a narrator announcing a fact. Use a different trigger for each: challenge, threat,
shock reveal, or mid-battle interrupt.
It must read as the START of a sentence that the last line of the skit can flow back into (loop-friendly).
Score each 1-10 on stop-scroll power AND tension (be critical, avoid ties).
Frame-1 visual direction is for the main character on screen.

Output: {{"hooks": [{{"text": str, "trigger": str, "score": number,
  "frame1": {{"pose": one of {POSES}, "emotion": one of {EMOTIONS}, "prop": one of {PROPS} or null,
              "camera": "zoom_in"|"shake"|"zoom_out", "overlay_text": str (max 4 words, a catchy label like "3 AM THOUGHTS", NOT a number or filler)}}}}]}}"""
    hooks = generate_json(SYSTEM, prompt, temperature=0.95)["hooks"]
    ok = [h for h in hooks if len(h["text"].split()) <= 10] or hooks
    win = max(ok, key=lambda h: float(h.get("score", 0)))
    out = {"id": item["id"], "hooks": hooks, "winner": win}
    jsave(workdir(item["id"]) / "hook.json", out)
    log(f"hook: {win['text']!r} (score {win.get('score')})")
    return out


if __name__ == "__main__":
    from .common import DATA
    sched = jload(DATA / "weekly_schedule.json")
    run(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
