"""Archive pending slots from any prior arc and build a fresh Season 1 Dojo schedule."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agents.common import DATA, jload, jsave, local_tz

sched = jload(DATA / "weekly_schedule.json", {"items": []})
kept = [i for i in sched.get("items", []) if i.get("status") == "scheduled"]
backup_path = DATA / "weekly_schedule_prev_backup.json"
jsave(backup_path, sched)

os.environ["PLAN_START"] = (dt.datetime.now(local_tz()).date() + dt.timedelta(days=1)).isoformat()
from agents import trend_scheduler
trend_scheduler.main()

new = jload(DATA / "weekly_schedule.json")
taken = {i["publish_at"] for i in kept}
items = sorted(kept + [i for i in new["items"] if i["publish_at"] not in taken], key=lambda i: i["publish_at"])
new["items"] = items
jsave(DATA / "weekly_schedule.json", new)
print(f"Re-planned Dojo Season arc: kept {len(kept)} scheduled, total {len(items)} items.")
