"""Switch the channel to funny-skit mode and re-plan every slot that is not already uploaded.

- keeps items with status 'scheduled' (already on YouTube)
- drops pending/failed items and their 'planned' ledger entries
- builds a fresh 7-day plan from tomorrow, skipping times that already have a scheduled upload
Run once (the Bootstrap v3 workflow does it for you). Safe to re-run.
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agents.common import CONFIG, DATA, jload, jsave, local_tz  # noqa: E402

cfg = jload(CONFIG / "channel_config.json", {})
cfg["niche"] = "Funny relatable stickman comedy skits (up to 3 characters, punchline endings)"
cfg["reddit_subs"] = ["funny", "Jokes", "meirl", "AskReddit", "TIFU"]
cfg["trend_seed_queries"] = ["funny stickman shorts", "stickman comedy", "relatable stickman skit", "funny animation shorts"]
cfg.setdefault("reply_style", "witty, warm, short, playful; the voice of the stickman hero; 1-2 emojis max")
jsave(CONFIG / "channel_config.json", cfg)

sched = jload(DATA / "weekly_schedule.json", {"items": []})
kept = [i for i in sched.get("items", []) if i.get("status") == "scheduled"]
led = jload(DATA / "completed_topics.json", {"topics": []})
led["topics"] = [t for t in led["topics"] if t.get("status") != "planned"]
jsave(DATA / "completed_topics.json", led)
jsave(DATA / "weekly_schedule.json", {**sched, "items": []})

os.environ["PLAN_START"] = (dt.datetime.now(local_tz()).date() + dt.timedelta(days=1)).isoformat()
from agents import trend_scheduler  # noqa: E402
trend_scheduler.main()

new = jload(DATA / "weekly_schedule.json")
taken = {i["publish_at"] for i in kept}
items = kept + [i for i in new["items"] if i["publish_at"] not in taken]
items.sort(key=lambda i: i["publish_at"])
new["items"] = items
jsave(DATA / "weekly_schedule.json", new)
print(f"kept {len(kept)} scheduled, total {len(items)} slots; funny-mode plan ready")
