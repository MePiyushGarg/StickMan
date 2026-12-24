"""Agent 7 - SEO & Publisher Agent.

Generates metadata, uploads final.mp4 as PRIVATE with publishAt, archives to data/INDEX.md,
flips the topic ledger to 'published'. Set DRY_RUN=1 to skip the upload.
"""
import os
import sys

from googleapiclient.http import MediaFileUpload

from .common import DATA, CONFIG, channel_cfg, jload, jsave, log, parse_iso, posting, workdir
from .llm import generate_json

SYSTEM = "You are a YouTube Shorts SEO copywriter for a original stickman FIGHT channel. Return ONLY valid JSON."


def build_meta(item, script):
    cfg = channel_cfg()
    prompt = f"""Topic: {item['topic']} | Angle: {item['angle']} | Emotion: {item['emotion']}
Keywords: {item['keywords']} | Cluster: {item.get('seo_cluster')}
Hook: {script['hook']}
Audience/language: {cfg.get('audience')} / {cfg.get('language')}
Return {{"title": tense, curiosity-driven title UNDER 60 characters that teases the fight without spoiling the ending (no hashtags),
 "description": 2-3 keyword-rich sentences about the fight (no hashtags),
 "niche_tags": exactly 3 niche hashtags as single words WITHOUT '#',
 "tags": 8-12 YouTube search tags}}"""
    m = generate_json(SYSTEM, prompt, temperature=0.7)
    title = m["title"].strip()
    if len(title) >= 60:
        title = title[:57].rstrip() + "..."
    niche = [t.lstrip("#").replace(" ", "") for t in m.get("niche_tags", [])][:3]
    hashtags = " ".join(["#shorts", "#stickman"] + [f"#{t}" for t in niche])
    return {"title": title, "description": f"{m['description'].strip()}\n\n{hashtags}",
            "tags": (m.get("tags") or [])[:12] + ["shorts", "stickman"], "hashtags": hashtags}


def upload(meta, video, publish_at):
    from .yt_auth import youtube
    yt = youtube()
    body = {"snippet": {"title": meta["title"], "description": meta["description"],
                        "tags": meta["tags"], "categoryId": "24"},
            "status": {"privacyStatus": "private", "publishAt": publish_at,
                       "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), chunksize=-1, resumable=True,
                                                        mimetype="video/mp4"))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def archive(item, meta, video_id, hook):
    row = (f"| {item['publish_at']} | {video_id} | {meta['title'].replace('|', '/')} | "
           f"{item['topic'].replace('|', '/')} | {item['emotion']} | {hook.replace('|', '/')} |\n")
    with open(DATA / "INDEX.md", "a", encoding="utf-8") as f:
        f.write(row)
    led = jload(DATA / "completed_topics.json", {"topics": []})
    for t in led["topics"]:
        if t["topic"] == item["topic"]:
            t.update(status="published", video_id=video_id)
            break
    else:
        led["topics"].append({"topic": item["topic"], "status": "published", "video_id": video_id,
                              "planned_for": item["publish_at"]})
    jsave(DATA / "completed_topics.json", led)


def run_agent(item):
    wd = workdir(item["id"])
    script = jload(wd / "script.json")
    meta = build_meta(item, script)
    if isinstance(item.get("episode"), int):
        meta["title"] = f"Ep {item['episode']}: {meta['title']}"[:99]
    jsave(wd / "metadata.json", meta)
    if os.getenv("DRY_RUN"):
        log("DRY_RUN: skipping upload;", meta["title"])
        return None
    vid = upload(meta, wd / "final.mp4", item["publish_at"])
    archive(item, meta, vid, script["hook"])
    ps = posting()
    if not ps.get("first_publish_date"):
        ps["first_publish_date"] = item["date"]
        jsave(CONFIG / "posting_schedule.json", ps)
    log(f"uploaded {vid} -> publishAt {item['publish_at']} | {meta['title']}")
    return vid


run = run_agent

if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run_agent(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
