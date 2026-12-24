"""Orchestrator: hook -> script -> voice -> motion -> audio -> compose+QA -> publish.

(Voice runs before Motion because the animation needs word-level timestamps.)
Processes pending slots whose publishAt is 30 min - 48 h away. Env: MAX_VIDEOS (default 3), DRY_RUN.
QA failure policy: retry 1 re-renders visuals/audio; retry 2 rewrites the script too; then log + mark failed.
"""
import datetime as dt
import os
import re
import shutil
import traceback

from agents import (audio_agent, composer_qa, hook_agent, motion_agent, publisher_agent, script_agent,
                    voice_agent)
from agents.common import DATA, jload, jsave, log, now_utc, parse_iso, workdir

MAX_RETRIES = 2
SECRET_ENV = ["LLM_API_KEY", "TTS_API_KEY", "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"]


def redact(s):
    """Strip secrets from text before it is written to committed files (GitHub blocks pushes that contain them)."""
    s = re.sub(r"(key|token|secret)=[^&\s'\"]+", r"\1=***", str(s), flags=re.I)
    for k in SECRET_ENV:
        v = os.getenv(k, "")
        if len(v) > 6:
            s = s.replace(v, "***")
    return s


def due(items):
    lo, hi = now_utc() + dt.timedelta(minutes=30), now_utc() + dt.timedelta(hours=48)
    c = [i for i in items if i["status"] in ("pending", "failed") and i.get("attempts", 0) < 3
         and lo <= parse_iso(i["publish_at"]) <= hi]
    return sorted(c, key=lambda i: i["publish_at"])[:int(os.getenv("MAX_VIDEOS", "3"))]


def produce(item, attempt):
    wd = workdir(item["id"])
    if attempt == MAX_RETRIES:  # last retry: rewrite hook + script from scratch
        for f in ("hook.json", "script.json"):
            (wd / f).unlink(missing_ok=True)
    if not (wd / "hook.json").exists():
        hook_agent.run(item)
    if not (wd / "script.json").exists():
        script_agent.run(item)
    voice_agent.run(item)
    motion_agent.run(item)
    audio_agent.run(item)
    return composer_qa.run(item)


def main():
    sched = jload(DATA / "weekly_schedule.json")
    todo = due(sched["items"])
    log(f"{len(todo)} slot(s) to produce")
    for it in todo:
        live = next(i for i in sched["items"] if i["id"] == it["id"])
        live["status"], live["attempts"] = "rendering", live.get("attempts", 0) + 1
        err = None
        try:
            for attempt in range(MAX_RETRIES + 1):
                res = produce(live, attempt)
                if res["passed"]:
                    vid = publisher_agent.run(live)
                    live["status"] = "scheduled" if vid else "pending"
                    live["video_id"], live["error"] = vid, None
                    if vid:  # kept for the Sunday long video
                        jsave(DATA / "scripts" / f"{live['id']}.json", jload(workdir(live["id"]) / "script.json"))
                    break
                err = "QA failed: " + ", ".join(k for k, v in res["checks"].items() if not v["ok"])
                log(f"{live['id']} {err} (attempt {attempt + 1}/{MAX_RETRIES + 1})")
            else:
                live["status"], live["error"] = "failed", redact(err)
        except Exception as e:
            traceback.print_exc()
            live["status"], live["error"] = "failed", redact(f"{type(e).__name__}: {e}")[:400]
        if live["status"] == "failed":
            with open(DATA / "errors.log", "a", encoding="utf-8") as f:
                f.write(f"{now_utc().isoformat()} {live['id']} {redact(live['error'])}\n")
        jsave(DATA / "weekly_schedule.json", sched)  # persist after every video
        if live["status"] == "scheduled":
            shutil.rmtree(workdir(live["id"]), ignore_errors=True)


if __name__ == "__main__":
    main()
