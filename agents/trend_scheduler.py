"""Phase 2 - weekly trend research + 21-slot content calendar.

Writes data/weekly_schedule.json and reserves topics in data/completed_topics.json.
"""
import datetime as dt
import difflib
import os

import requests

from .common import (CONFIG, DATA, channel_cfg, iso_z, jload, jsave, local_tz, log, posting,
                     slugify)
from .fighters import FIGHTERS, is_original
from .llm import generate_json

EMOTIONS = ["humor", "relatability", "shock", "curiosity"]


# ---------- trend sources (each is best-effort) ----------
def yt_trends(cfg):
    out = []
    try:
        from .yt_auth import youtube
        yt = youtube()
        since = iso_z(dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7))
        for q in cfg.get("trend_seed_queries", ["stickman shorts"])[:4]:
            res = yt.search().list(part="snippet", q=q, type="video", order="viewCount",
                                   publishedAfter=since, videoDuration="short",
                                   maxResults=15).execute()
            ids = [i["id"]["videoId"] for i in res.get("items", [])]
            if not ids:
                continue
            vs = yt.videos().list(part="snippet,statistics", id=",".join(ids)).execute()["items"]
            now = dt.datetime.now(dt.timezone.utc)
            for v in vs:
                age_h = max(1.0, (now - dt.datetime.fromisoformat(
                    v["snippet"]["publishedAt"].replace("Z", "+00:00"))).total_seconds() / 3600)
                views = int(v["statistics"].get("viewCount", 0))
                out.append({"title": v["snippet"]["title"], "views": views,
                            "views_per_hour": round(views / age_h, 1)})
        out.sort(key=lambda x: x["views_per_hour"], reverse=True)
    except Exception as e:
        log("YouTube trends skipped:", str(e)[:200])
    return out[:25]


def google_trends():
    try:
        from pytrends.request import TrendReq
        df = TrendReq(hl="en-US", tz=0).trending_searches(pn="united_states")
        return [str(x) for x in df[0].tolist()[:20]]
    except Exception as e:
        log("Google Trends skipped:", str(e)[:200])
        return []


def reddit_hot(subs):
    out = []
    for s in subs:
        try:
            r = requests.get(f"https://www.reddit.com/r/{s}/hot.json?limit=10",
                             headers={"User-Agent": "stickman-factory/1.0"}, timeout=20)
            r.raise_for_status()
            out += [f"[{s}] {c['data']['title']}" for c in r.json()["data"]["children"]
                    if not c["data"].get("stickied")]
        except Exception as e:
            log(f"Reddit r/{s} skipped:", str(e)[:100])
    return out[:50]


# ---------- ledger ----------
def ledger():
    return jload(DATA / "completed_topics.json", {"topics": []})


def is_dup(topic, known):
    t = topic.lower()
    return any(difflib.SequenceMatcher(None, t, k.lower()).ratio() > 0.78 for k in known)


# ---------- planning ----------
SYSTEM = ("You are a head writer for an never-ending original stickman adventure series. "
          "Return ONLY valid JSON.")


def ask_topics(cfg, trends, n, avoid):
    story = jload(CONFIG / "story.json", {})
    past = jload(DATA / "story_log.json", [])
    prompt = f"""SERIES: {story.get('title')}. {story.get('premise')}
Opening arc (only if nothing has happened yet): {story.get('opening_arc')}
CAST: {FIGHTERS}
EPISODES SO FAR: {past[-40:] or 'none'}
TRENDING THEMES (mood only, never names or scenes): {trends['yt']}

Write the next {n} episodes, IN ORDER, as one continuous story. Each follows directly from the one before and ends
on a cliffhanger. Aren grows slowly: experience, levels, new skills, allies. Three episodes per day.
Each: {{"topic": short title, "angle": 1-2 sentences of what happens and the cliffhanger,
 "unlock": new skill or ally, or "", "emotion": one of {EMOTIONS}, "keywords": 4-6 words, "seo_cluster": 2-3 words}}
Output: {{"items": [...]}}"""
    return generate_json(SYSTEM, prompt, temperature=0.9).get("items", [])


def dungeon(items):
    """Sunday-only high-risk mission that follows the week's last episode."""
    prompt = f"""The week's episodes: {[(i['topic'], i['angle']) for i in items]}
CAST: {FIGHTERS}
Write a 6-part SUNDAY DUNGEON: a far more dangerous mission with traps, stronger monsters, a boss, real risk of
losing, and one new power. Each part follows the one before.
Each: {{"topic": short title, "angle": what happens, "unlock": "", "emotion": "shock"}}
Output: {{"items": [...]}}"""
    return generate_json(SYSTEM, prompt, temperature=0.9).get("items", [])[:6]


def plan_start_date(tz):
    env = os.getenv("PLAN_START")
    if env:
        return dt.date.fromisoformat(env)
    return dt.datetime.now(tz).date() + dt.timedelta(days=1)


def main():
    cfg = channel_cfg()
    ps = posting()
    tz = local_tz()
    slots = ps["slots"]
    need = 6 * len(slots)   # Monday-Saturday; Sunday is the long video only

    led = ledger()
    known = [t["topic"] for t in led["topics"]]
    prev = jload(DATA / "weekly_schedule.json", {"items": []})
    known += [i["topic"] for i in prev.get("items", []) if i.get("status") != "failed"]

    trends = {"yt": yt_trends(cfg), "gt": google_trends(), "reddit": reddit_hot(cfg.get("reddit_subs", []))}

    chosen = []
    for attempt in range(4):
        raw = ask_topics(cfg, trends, need - len(chosen) + 4, known + [c["topic"] for c in chosen])
        for it in raw:
            if it.get("emotion") not in EMOTIONS:
                it["emotion"] = EMOTIONS[len(chosen) % 4]
            if it.get("topic") and is_original(str(it)) and not is_dup(it["topic"], known + [c["topic"] for c in chosen]):
                chosen.append(it)
        if len(chosen) >= need:
            break
    chosen = chosen[:need]
    if len(chosen) < need:
        log(f"WARNING: only {len(chosen)} unique topics found; remaining slots left empty")

    start = plan_start_date(tz)
    items, k = [], 0
    # test a different hour offset each week of the first month, so there is something to compare
    exp = dt.date.fromisoformat(ps.get("experiment_start", start.isoformat()))
    week = (start - exp).days // 7
    shift = [0, 1, -1, 2][week] if 0 <= week < 4 else 0
    days = [start + dt.timedelta(days=d) for d in range(7)]
    for day in (d for d in days if d.weekday() != 6):
        for s in slots:
            if k >= len(chosen):
                break
            h, m = map(int, s["local_time"].split(":"))
            h = (h + shift) % 24
            local = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
            c = chosen[k]
            k += 1
            items.append({
                "id": f"{day.isoformat()}-s{s['slot']}-{slugify(c['topic'], 28)}",
                "date": day.isoformat(),
                "slot": s["slot"],
                "local_time": f"{h:02d}:{m:02d}",
                "publish_at": iso_z(local),
                "topic": c["topic"],
                "angle": c.get("angle", ""),
                "emotion": c["emotion"],
                "keywords": c.get("keywords", [])[:8],
                "seo_cluster": c.get("seo_cluster", ""),
                "status": "pending",
                "attempts": 0,
                "video_id": None,
                "error": None,
            })

    past = jload(DATA / "story_log.json", [])
    first_ep = past[-1]["episode"] + 1 if past else 1
    previous = past[-1]["summary"] if past else "This is the very first episode."
    for n, (it, c) in enumerate(zip(items, chosen)):
        it.update(episode=first_ep + n, unlock=c.get("unlock", ""), previous=previous)
        previous = f"{it['topic']}: {it['angle']}"
    boss = [{"id": f"{start.isoformat()}-dungeon{n}", "topic": c.get("topic", "Dungeon"), "angle": c.get("angle", ""),
             "emotion": "shock", "unlock": c.get("unlock", ""), "episode": f"Sunday dungeon part {n}",
             "previous": previous} for n, c in enumerate(dungeon(items), 1)]
    for a, b in zip(boss, boss[1:]):
        b["previous"] = f"{a['topic']}: {a['angle']}"
    past += [{"episode": it["episode"], "summary": f"{it['topic']}: {it['angle']}"} for it in items]
    if boss and items:
        past[-1]["summary"] += " Then in the Sunday dungeon: " + " ".join(b["angle"] for b in boss)
    jsave(DATA / "story_log.json", past[-200:])
    jsave(DATA / "weekly_schedule.json", {
        "dungeon": boss,
        "week_start": start.isoformat(),
        "timezone": ps["timezone"],
        "generated_at": iso_z(dt.datetime.now(dt.timezone.utc)),
        "phase": ps.get("phase", "A"),
        "items": items,
    })
    for it in items:
        led["topics"].append({"topic": it["topic"], "status": "planned",
                              "planned_for": it["publish_at"], "video_id": None})
    jsave(DATA / "completed_topics.json", led)
    log(f"Planned {len(items)} Shorts starting {start}")


if __name__ == "__main__":
    main()
