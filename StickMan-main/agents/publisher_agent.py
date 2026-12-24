"""Agent 7 - SEO Publisher & RPG Hero Progression Updater.

Uploads final.mp4 as private + publishAt, archives to INDEX.md and completed_topics.json,
and updates config/story.json (XP, level, aura_tier, wins/losses, unlocked_moves, learned_from).
"""
import os
import sys


from .common import CONFIG, DATA, channel_cfg, jload, jsave, log, posting, story, workdir
from .llm import generate_json

SYSTEM = (
    "You are a YouTube Shorts SEO copywriter for Stick Riot — an anime-style stickman martial-arts "
    "and stoic self-discipline motivation channel. Return ONLY valid JSON."
)


def build_meta(item, script):
    cfg = channel_cfg()
    rival = str(script.get("rival_id") or item.get("rival_id") or "ego").upper()
    lesson = script.get("lesson") or item.get("lesson") or ""
    skill = script.get("skill_unlocked") or item.get("skill_unlocked") or ""
    prompt = f"""Topic: {item['topic']} | Rival Weakness: {rival} | Skill Learned: {skill}
Lesson: {lesson}
Hook: {script.get('hook', '')}
Audience: {cfg.get('audience')} / {cfg.get('language')}
Return JSON:
{{"title": punchy curiosity/discipline title UNDER 58 chars (no hashtags, e.g. "He Lost to Ego... Until He Learned This"),
 "description": 2-3 gripping sentences tying the stickman fight to real-life self-improvement + 1 question asking which weakness RIOT should fight next (no hashtags),
 "niche_tags": exactly 3 single-word hashtags WITHOUT '#',
 "tags": 8-12 YouTube search tags}}"""
    m = generate_json(SYSTEM, prompt, temperature=0.7)
    title = m["title"].strip()
    if len(title) >= 59:
        title = title[:56].rstrip() + "..."
    niche = [t.lstrip("#").replace(" ", "") for t in (m.get("niche_tags") or [])][:3]
    hashtags = " ".join(["#shorts", "#stickman", "#motivation"] + [f"#{t}" for t in niche])
    return {
        "title": title,
        "description": f"{m['description'].strip()}\n\n{hashtags}",
        "tags": (m.get("tags") or [])[:12] + ["shorts", "stickman", "motivation"],
        "hashtags": hashtags,
    }


def upload(meta, video, publish_at):
    from googleapiclient.http import MediaFileUpload
    from .yt_auth import youtube
    yt = youtube()
    body = {
        "snippet": {
            "title": meta["title"],
            "description": meta["description"],
            "tags": meta["tags"],
            "categoryId": "24",
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_at,
            "selfDeclaredMadeForKids": False,
        },
    }
    req = yt.videos().insert(
        part="snippet,status",
        body=body,
        media_body=MediaFileUpload(str(video), chunksize=-1, resumable=True, mimetype="video/mp4"),
    )
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def update_hero_progression(item, script, persist=True):
    """Advance RIOT's persistent RPG stats after a battle."""
    st = story()
    hero = st.setdefault("hero", {
        "name": "RIOT", "hex_color": "#FFE600", "record": {"wins": 0, "losses": 0},
        "level": 1, "xp": 0, "aura_tier": 1, "weapon_unlocked": None,
        "unlocked_moves": [], "learned_from": [], "defeated_rivals": [],
    })
    rec = hero.setdefault("record", {"wins": 0, "losses": 0})
    rid = str(script.get("rival_id") or item.get("rival_id") or "ego").lower()
    outcome = script.get("outcome") or item.get("outcome") or "loss_learn"
    skill = (script.get("skill_unlocked") or item.get("skill_unlocked") or "").strip()
    lesson = (script.get("lesson") or item.get("lesson") or "").strip()

    if outcome == "rematch_win":
        rec["wins"] = int(rec.get("wins", 0)) + 1
        hero["xp"] = int(hero.get("xp", 0)) + 150
        if rid not in hero.setdefault("defeated_rivals", []):
            hero["defeated_rivals"].append(rid)
    else:
        rec["losses"] = int(rec.get("losses", 0)) + 1
        hero["xp"] = int(hero.get("xp", 0)) + 65

    hero["level"] = 1 + int(hero["xp"]) // 100
    hero["aura_tier"] = min(5, 1 + (hero["level"] - 1) // 3)
    if rid and rid not in hero.setdefault("learned_from", []):
        hero["learned_from"].append(rid)
    if skill:
        existing_names = {m["name"] if isinstance(m, dict) else str(m) for m in hero.setdefault("unlocked_moves", [])}
        if skill not in existing_names:
            hero["unlocked_moves"].append({"name": skill, "learned_from": rid, "lesson": lesson})

    arc = st.setdefault("active_arc", {})
    arc["episodes_completed"] = int(arc.get("episodes_completed", 0)) + 1
    arc["current_rival_id"] = rid
    arc["rematch_ready_on_sunday"] = (arc["episodes_completed"] % 6 == 0)

    if persist:
        jsave(CONFIG / "story.json", st)
        slog = jload(DATA / "story_log.json", []) or []
        slog.append({
            "episode": item.get("episode", arc["episodes_completed"]),
            "rival_id": rid,
            "outcome": outcome,
            "skill_unlocked": skill,
            "summary": f"{item.get('topic', '')}: {lesson}",
        })
        jsave(DATA / "story_log.json", slog[-300:])
    return st


def archive(item, meta, video_id, hook):
    row = (
        f"| {item['publish_at']} | {video_id} | {meta['title'].replace('|', '/')} | "
        f"{item['topic'].replace('|', '/')} | {item.get('emotion', 'discipline')} | {hook.replace('|', '/')} |\n"
    )
    with open(DATA / "INDEX.md", "a", encoding="utf-8") as f:
        f.write(row)
    led = jload(DATA / "completed_topics.json", {"topics": []})
    for t in led["topics"]:
        if t["topic"] == item["topic"]:
            t.update(status="published", video_id=video_id)
            break
    else:
        led["topics"].append({"topic": item["topic"], "status": "published", "video_id": video_id, "planned_for": item["publish_at"]})
    jsave(DATA / "completed_topics.json", led)


def run_agent(item):
    wd = workdir(item["id"])
    script = jload(wd / "script.json")
    meta = build_meta(item, script)
    if isinstance(item.get("episode"), int):
        meta["title"] = f"Day {item['episode']}: {meta['title']}"[:99]
    jsave(wd / "metadata.json", meta)
    if os.getenv("DRY_RUN"):
        log("DRY_RUN: skipping upload & RPG save;", meta["title"])
        return None
    vid = upload(meta, wd / "final.mp4", item["publish_at"])
    archive(item, meta, vid, script.get("hook", ""))
    update_hero_progression(item, script, persist=True)
    ps = posting()
    if not ps.get("first_publish_date"):
        ps["first_publish_date"] = item["date"]
        jsave(CONFIG / "posting_schedule.json", ps)
    log(f"uploaded {vid} -> {item['publish_at']} | {meta['title']}")
    return vid


run = run_agent

if __name__ == "__main__":
    sched = jload(DATA / "weekly_schedule.json")
    run_agent(next(i for i in sched["items"] if i["id"] == sys.argv[1]))
