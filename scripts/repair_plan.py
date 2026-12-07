"""Reset failed slots to pending and make sure at least 3 slots are due in the next 48 h (re-plans if not)."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agents.common import DATA, jload, jsave, now_utc, parse_iso, local_tz

sched = jload(DATA / "weekly_schedule.json", {"items": []})
reset = 0
for it in sched["items"]:
    if it["status"] in ("failed", "rendering"):
        it.update(status="pending", attempts=0, error=None)
        reset += 1
lo, hi = now_utc() + dt.timedelta(minutes=30), now_utc() + dt.timedelta(hours=48)
usable = [i for i in sched["items"] if i["status"] == "pending" and lo <= parse_iso(i["publish_at"]) <= hi]
jsave(DATA / "weekly_schedule.json", sched)
print(f"reset {reset} failed slot(s); {len(usable)} usable slot(s) in the next 48 h")
if len(usable) < 3:
    print("Not enough upcoming slots -> building a fresh plan starting tomorrow")
    os.environ.setdefault("PLAN_START", (dt.datetime.now(local_tz()).date() + dt.timedelta(days=1)).isoformat())
    from agents import trend_scheduler
    trend_scheduler.main()
