"""Phase 2 - weekly trend research + 21-slot content calendar.

Writes data/weekly_schedule.json and reserves topics in data/completed_topics.json.
"""
import datetime as dt
import difflib
import os

import requests

from .common import (CONFIG, DATA, channel_cfg, iso_z, jload, jsave, local_tz, log, posting,
                     slugify)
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
SYSTEM = ("You are a head writer for a viral FUNNY stickman comedy Shorts channel. "
          "Return ONLY valid JSON.")


def ask_topics(cfg, trends, n, avoid):
    prompt = f"""Niche: {cfg.get('niche')}
Audience: {cfg.get('audience')} | Language: {cfg.get('language')}

TRENDING SIGNALS (last 7 days)
YouTube stickman Shorts by views/hour: {trends['yt']}
Google Trends: {trends['gt']}
Reddit hot: {trends['reddit']}

Already used or planned topics - NEVER repeat or closely paraphrase: {avoid[-200:]}

Create {n} NEW FUNNY skit ideas for a 35-50 second animated stickman comedy Short (NOT facts, NOT explainers).
Each idea is a comedic SCENARIO with a premise and a built-in punchline: relatable everyday situations, awkward
conversations (up to 3 characters: the hero plus e.g. a friend, boss, mom), 3 AM overthinking, tech/money/dating/work
absurdity, 'expectation vs reality'. Use trending topics only as a comedic hook when they fit.
Spread emotions: mostly humor and relatability, some shock, a little curiosity: {EMOTIONS}.
Each idea: {{"topic": short funny skit title, "angle": one-sentence premise INCLUDING the joke/twist,
 "emotion": one of {EMOTIONS}, "keywords": 4-6 SEO keywords (e.g. funny, relatable, comedy), "seo_cluster": 2-3 word cluster}}
Output: {{"items": [...]}}"""
    return generate_json(SYSTEM, prompt, temperature=0.9).get("items", [])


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
    need = 7 * len(slots)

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
            if it.get("topic") and not is_dup(it["topic"], known + [c["topic"] for c in chosen]):
                chosen.append(it)
        if len(chosen) >= need:
            break
    chosen = chosen[:need]
    if len(chosen) < need:
        log(f"WARNING: only {len(chosen)} unique topics found; remaining slots left empty")

    start = plan_start_date(tz)
    items, k = [], 0
    for d in range(7):
        day = start + dt.timedelta(days=d)
        for s in slots:
            if k >= len(chosen):
                break
            h, m = map(int, s["local_time"].split(":"))
            local = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
            c = chosen[k]
            k += 1
            items.append({
                "id": f"{day.isoformat()}-s{s['slot']}-{slugify(c['topic'], 28)}",
                "date": day.isoformat(),
                "slot": s["slot"],
                "local_time": s["local_time"],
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

    jsave(DATA / "weekly_schedule.json", {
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
