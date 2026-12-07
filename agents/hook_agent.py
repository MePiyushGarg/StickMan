"""Agent 1 - Hook Agent. Output: work/<id>/hook.json"""
import sys

from .common import channel_cfg, jload, jsave, log, workdir
from .llm import generate_json

POSES = ["idle", "point", "shock", "think", "shrug", "celebrate", "sad", "wave", "facepalm", "run"]
EMOTIONS = ["neutral", "happy", "sad", "shock", "angry", "think"]
PROPS = ["money", "phone", "clock", "question", "exclaim", "bulb", "heart", "chart_up", "chart_down"]

SYSTEM = ("You are a retention-obsessed YouTube Shorts hook writer. "
          "Return ONLY valid JSON.")


def run(item):
    cfg = channel_cfg()
    prompt = f"""Topic: {item['topic']}
Angle: {item['angle']}
Target emotion: {item['emotion']}
Audience/language: {cfg.get('audience')} / {cfg.get('language')}

Write 3 scroll-stopping opening hooks, each spoken in 1.5-2.5 seconds (MAX 8 words).
Use a different retention trigger for each: curiosity gap, bold number, pattern interrupt, or a 'You decide' premise.
The hook must read as the START of a sentence that a final line can flow back into (loop-friendly).
Score each 1-10 on stop-scroll power (be critical, avoid ties).
For the winner-to-be also give frame-1 visual direction.

Output: {{"hooks": [{{"text": str, "trigger": str, "score": number,
  "frame1": {{"pose": one of {POSES}, "emotion": one of {EMOTIONS}, "prop": one of {PROPS} or null,
              "camera": "zoom_in"|"shake"|"zoom_out", "overlay_text": str (max 4 words)}}}}]}}"""
    hooks = generate_json(SYSTEM, prompt, temperature=0.9)["hooks"]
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
