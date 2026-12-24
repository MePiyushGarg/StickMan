"""Saturday build -> Sunday 16:9 Rematch Boss Finale compilation.

Re-renders this week's daily fights in 1920x1080 landscape with crisp chapter cards,
appends the Sunday rematch finale, concatenates safely, and schedules for Sunday.
"""
import datetime as dt
import os
import shutil

from PIL import Image, ImageDraw

from . import audio_agent, beat_mapper, composer_qa, hook_agent, motion_agent, publisher_agent, script_agent, voice_agent
from .common import DATA, iso_z, jload, jsave, local_tz, log, now_utc, posting, probe_duration, run as sh, theme, workdir


def _chapter_card(out_mp4, title_text, subtitle_text, dur=2.2):
    th = theme()
    ac = motion_agent.hexc((th.get("palette") or {}).get("accent", "#FFE600"))
    img = Image.new("RGB", (1920, 1080), (12, 13, 17))
    d = ImageDraw.Draw(img)
    d.rectangle([60, 60, 1860, 1020], outline=ac, width=6)
    f1 = motion_agent.font(88, th["captions"].get("font"))
    f2 = motion_agent.font(40)
    d.text((960, 480), title_text.upper()[:34], font=f1, fill=ac, anchor="mm", stroke_width=4, stroke_fill=(0, 0, 0))
    d.text((960, 600), subtitle_text[:68], font=f2, fill=(225, 228, 236), anchor="mm")
    png = out_mp4.with_suffix(".png")
    img.save(png)
    sh([
        "ffmpeg", "-y", "-loop", "1", "-t", str(dur), "-i", png,
        "-f", "lavfi", "-t", str(dur), "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest", out_mp4,
    ])
    png.unlink(missing_ok=True)
    return out_mp4


def render(item_id, script):
    item = {"id": "long-" + item_id}
    jsave(workdir(item["id"]) / "script.json", script)
    voice_agent.run(item)
    beat_mapper.run(item)
    motion_agent.run(item)
    audio_agent.run(item)
    composer_qa.compose(item)
    return workdir(item["id"]) / "final.mp4"


def main():
    sched = jload(DATA / "weekly_schedule.json", {}) or {}
    week = sched.get("week_start") or dt.date.today().isoformat()
    done = jload(DATA / "longform.json", {}) or {}
    if week in done and not os.getenv("DRY_RUN"):
        return log("Sunday rematch finale already scheduled for", week)

    motion_agent.set_layout(landscape=True)
    wd = workdir("long-" + week)
    parts = []
    min_fights = 1 if os.getenv("DRY_RUN") else 4
    saved = [it for it in sorted(sched.get("items", []), key=lambda i: i["publish_at"])
             if (DATA / "scripts" / f"{it['id']}.json").exists()]
    if len(saved) < min_fights:
        raise SystemExit(f"Only {len(saved)} saved fights; need {min_fights}+ for Sunday compilation")

    for idx, it in enumerate(saved, 1):
        card = _chapter_card(wd / f"ch_{idx:02d}.mp4", f"ROUND {idx}: {it.get('rival_id', 'RIVAL').upper()}", it.get("topic", ""))
        parts.append(card)
        parts.append(render(it["id"], jload(DATA / "scripts" / f"{it['id']}.json")))

    rematch = sched.get("rematch") or {}
    for p_idx, part in enumerate(rematch.get("parts") or [], 1):
        try:
            card = _chapter_card(wd / f"rm_{p_idx:02d}.mp4", "SUNDAY BOSS REMATCH", part.get("topic", ""))
            parts.append(card)
            hook_agent.run(part)
            parts.append(render(part["id"], script_agent.run(part)))
        except Exception as e:
            log("rematch part skipped:", str(e)[:180])

    lst = wd / "list.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts), encoding="utf-8")
    final = wd / "final.mp4"
    # Safe re-encode guarantees zero codec/sample-rate glitches across chapter cards and fights
    sh([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", final,
    ])
    log(f"Sunday rematch finale built: {probe_duration(final) / 60:.1f} min from {len(parts)} clips")

    day = dt.date.fromisoformat(week)
    day += dt.timedelta(days=(6 - day.weekday()) % 7)
    h, m = map(int, posting()["slots"][0]["local_time"].split(":"))
    when = max(dt.datetime(day.year, day.month, day.day, h, m, tzinfo=local_tz()), now_utc() + dt.timedelta(hours=1))
    boss_name = str((rematch.get("rival_id") or "EGO")).upper()
    meta = {
        "title": f"RIOT Lost Every Fight... Then Rematched {boss_name} (Full Arc)",
        "description": (
            f"Watch RIOT battle this week's weaknesses, lose, learn the hard lessons, and return stronger "
            f"for Sunday's full rematch against {boss_name}.\n\n#stickman #motivation #discipline #animation"
        ),
        "tags": ["stickman", "stickman fight", "motivation", "discipline", "animation", "self improvement"],
    }
    if os.getenv("DRY_RUN"):
        return log("DRY_RUN: skipping upload ->", final)
    vid = publisher_agent.upload(meta, final, iso_z(when))
    done[week] = vid
    jsave(DATA / "longform.json", done)
    log(f"Sunday finale scheduled: {vid} @ {iso_z(when)}")
    for p in parts:
        if "long-" in str(p.parent.name):
            shutil.rmtree(p.parent, ignore_errors=True)


if __name__ == "__main__":
    main()
