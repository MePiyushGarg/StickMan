"""Saturday: re-render this week's fights in 16:9, join them, schedule the video for Sunday."""
import datetime as dt
import os
import shutil

from . import audio_agent, composer_qa, hook_agent, motion_agent, script_agent, publisher_agent, voice_agent
from .common import DATA, iso_z, jload, jsave, local_tz, log, now_utc, posting, probe_duration, run as sh, workdir


def render(item_id, script):
    item = {"id": "long-" + item_id}
    jsave(workdir(item["id"]) / "script.json", script)
    voice_agent.run(item)
    motion_agent.run(item)
    audio_agent.run(item)
    composer_qa.compose(item)
    return workdir(item["id"]) / "final.mp4"


def main():
    sched = jload(DATA / "weekly_schedule.json")
    week = sched["week_start"]
    done = jload(DATA / "longform.json", {})
    if week in done:
        return log("long video for this week already uploaded")
    motion_agent.set_layout(landscape=True)
    parts = []
    for it in sorted(sched["items"], key=lambda i: i["publish_at"]):
        p = DATA / "scripts" / f"{it['id']}.json"
        if p.exists():
            parts.append(render(it["id"], jload(p)))
    if len(parts) < 6:
        raise SystemExit(f"only {len(parts)} saved fights; need 6+ for a long video")
    for boss in sched.get("dungeon", []):  # new Sunday-only scenes
        try:
            hook_agent.run(boss)
            parts.append(render(boss["id"], script_agent.run(boss)))
        except Exception as e:
            log("dungeon part skipped:", str(e)[:200])
    wd = workdir("long-" + week)
    (wd / "list.txt").write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    final = wd / "final.mp4"
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", wd / "list.txt", "-c", "copy", final])
    log(f"long video: {probe_duration(final) / 60:.1f} min from {len(parts)} fights")

    day = dt.date.fromisoformat(week)
    day += dt.timedelta(days=(6 - day.weekday()) % 7)
    h, m = map(int, posting()["slots"][0]["local_time"].split(":"))
    when = max(dt.datetime(day.year, day.month, day.day, h, m, tzinfo=local_tz()),
               now_utc() + dt.timedelta(hours=1))
    n = (day.day - 1) // 7 + 1
    meta = {"title": f"Aren's Journey: Full Week + Sunday Dungeon ({day:%b} #{n})",
            "description": "This week's whole stickman rivalry, start to finish.\n\n#stickman #animation",
            "tags": ["stickman", "stickman fight", "animation"]}
    if os.getenv("DRY_RUN"):
        return log("DRY_RUN: not uploading", final)
    done[week] = publisher_agent.upload(meta, final, iso_z(when))
    jsave(DATA / "longform.json", done)
    for p in parts:
        shutil.rmtree(p.parent, ignore_errors=True)


if __name__ == "__main__":
    main()
