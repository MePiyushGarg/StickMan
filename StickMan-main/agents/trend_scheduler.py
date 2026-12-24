"""Weekly Dojo Arc Planner — progresses through config/rivals.json + viewer votes -> weekly_schedule.json."""
import datetime as dt
import os

from .common import CONFIG, DATA, channel_cfg, iso_z, jload, jsave, local_tz, log, posting, rivals_db, slugify, story
from .fighters import is_original
from .llm import generate_json

EMOTIONS = ["discipline", "resolve", "shock", "defeat"]
SYSTEM = (
    "You are the showrunner for Stick Riot: Rise From Defeat — an original stickman martial-arts and "
    "stoic motivation YouTube Shorts series. Return ONLY valid JSON."
)


def _select_week_rivals(need, rv_db, votes_data, hero_st):
    """Prioritize viewer-voted weaknesses, then un-learned rivals, then higher-difficulty rematches."""
    votes = (votes_data or {}).get("votes") or {}
    learned = {str(x).lower() for x in (hero_st.get("learned_from") or [])}
    voted = [rid for rid, cnt in sorted(votes.items(), key=lambda kv: -kv[1]) if rid in rv_db and cnt > 0]
    unlearned = [rid for rid in rv_db if rid not in learned and rid not in voted]
    # Difficulty ramp across the remaining pool
    unlearned.sort(key=lambda r: rv_db[r].get("difficulty", 1))
    pool = voted[:5] + unlearned + list(rv_db.keys())
    out = []
    i = 0
    while len(out) < need:
        out.append(pool[i % len(pool)])
        i += 1
    return out[:need]


def plan_start_date(tz):
    env = os.getenv("PLAN_START")
    if env:
        return dt.date.fromisoformat(env)
    return dt.datetime.now(tz).date() + dt.timedelta(days=1)


def _ai_polish_week(rival_ids, rv_db, st, cfg):
    entries = [
        {"slot_idx": idx, "rival_id": rid, "name": rv_db[rid]["name"],
         "signature_move": rv_db[rid]["signature_move"], "lesson": rv_db[rid]["lesson"],
         "skill_unlocked": rv_db[rid]["skill_unlocked"]}
        for idx, rid in enumerate(rival_ids)
    ]
    prompt = f"""SERIES: {st.get('title')}
HERO LEVEL: {(st.get('hero') or {}).get('level', 1)} | PREVIOUS UNLOCKS: {(st.get('hero') or {}).get('unlocked_moves', [])[-6:]}
AUDIENCE: {cfg.get('audience')}

Create dramatic, curiosity-driven episode titles and 1-sentence fight premises for these {len(entries)} daily Shorts:
{entries}
Rules:
- Each Short ends with RIOT losing to the weakness, discovering the real-life flaw, and unlocking its skill.
- Never repeat the exact same title phrasing. 100% original (no franchise names).
Output: {{"episodes": [{{"slot_idx": int, "topic": str (<=55 chars), "angle": str, "emotion": one of {EMOTIONS}}}]}}"""
    try:
        res = generate_json(SYSTEM, prompt, temperature=0.85)
        return {int(e["slot_idx"]): e for e in (res.get("episodes") or []) if is_original(str(e))}
    except Exception as e:
        log("AI episode naming skipped (using structured fallback):", str(e)[:140])
        return {}


def main():
    cfg = channel_cfg()
    ps = posting()
    tz = local_tz()
    st = story()
    rv_db = rivals_db()
    votes = jload(DATA / "rival_votes.json", {"votes": {}})
    slots = ps["slots"]
    need = 6 * len(slots)  # Mon-Sat; Sunday is the 16:9 Rematch Finale

    chosen_rids = _select_week_rivals(need, rv_db, votes, st.get("hero") or {})
    polished = _ai_polish_week(chosen_rids, rv_db, st, cfg)
    past = jload(DATA / "story_log.json", [])
    first_ep = (past[-1]["episode"] + 1) if past else 1

    start = plan_start_date(tz)
    days = [d for d in (start + dt.timedelta(days=x) for x in range(7)) if d.weekday() != 6]
    items, k = [], 0
    prev_summary = past[-1]["summary"] if past else "Season 1 begins: RIOT enters the Dojo."
    for day in days:
        for s in slots:
            if k >= len(chosen_rids):
                break
            rid = chosen_rids[k]
            rv = rv_db[rid]
            ai_ep = polished.get(k) or {}
            topic = str(ai_ep.get("topic") or f"RIOT vs {rv['name']}: Round {first_ep + k}")[:65]
            angle = str(ai_ep.get("angle") or f"RIOT clashes with {rv['name']} in {rv['arena']} and falls to {rv['signature_move']}, unlocking {rv['skill_unlocked']}.")
            emo = ai_ep.get("emotion") if ai_ep.get("emotion") in EMOTIONS else EMOTIONS[k % len(EMOTIONS)]
            h, m = map(int, s["local_time"].split(":"))
            loc_dt = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
            items.append({
                "id": f"{day.isoformat()}-s{s['slot']}-{slugify(rid + '-' + topic, 26)}",
                "date": day.isoformat(),
                "slot": s["slot"],
                "local_time": s["local_time"],
                "publish_at": iso_z(loc_dt),
                "episode": first_ep + k,
                "rival_id": rid,
                "topic": topic,
                "angle": angle,
                "emotion": emo,
                "outcome": "loss_learn",
                "skill_unlocked": rv["skill_unlocked"],
                "unlock": rv["skill_unlocked"],
                "lesson": rv["lesson"],
                "keywords": [rv["name"].lower(), "stickman fight", "discipline", "motivation", "self improvement"],
                "seo_cluster": f"stickman vs {rid}",
                "previous": prev_summary,
                "status": "pending",
                "attempts": 0,
                "video_id": None,
                "error": None,
            })
            prev_summary = f"Ep {first_ep + k}: fought {rv['name']}, learned {rv['skill_unlocked']}."
            k += 1

    # Pick toughest rival featured this week for Sunday's 16:9 Rematch Finale
    boss_rid = max(set(chosen_rids), key=lambda r: rv_db[r].get("difficulty", 1))
    boss = rv_db[boss_rid]
    sunday_date = start + dt.timedelta(days=(6 - start.weekday()) % 7)
    rematch = {
        "id": f"{sunday_date.isoformat()}-rematch-{boss_rid}",
        "rival_id": boss_rid,
        "topic": f"Sunday Boss Rematch: RIOT vs {boss['name']}",
        "angle": f"RIOT chains every skill learned this week in a 16:9 rematch against {boss['name']} ({boss['title']}).",
        "emotion": "resolve",
        "outcome": "rematch_win",
        "parts": [
            {"id": f"{sunday_date.isoformat()}-rematch-p1", "rival_id": boss_rid,
             "topic": f"Rematch Round 1: {boss['name']}", "angle": f"{boss['name']} unleashes {boss['signature_move']} early.",
             "emotion": "shock", "outcome": "loss_learn", "skill_unlocked": "", "lesson": boss["lesson"], "episode": "Rematch Part 1"},
            {"id": f"{sunday_date.isoformat()}-rematch-p2", "rival_id": boss_rid,
             "topic": f"Rematch Finale: Shattering {boss['name']}", "angle": f"RIOT applies the week's lessons and breaks {boss['name']}.",
             "emotion": "resolve", "outcome": "rematch_win", "skill_unlocked": f"Mastered {boss['skill_unlocked']}",
             "lesson": boss["lesson"], "episode": "Rematch Part 2"},
        ],
    }

    jsave(DATA / "weekly_schedule.json", {
        "week_start": start.isoformat(),
        "timezone": ps["timezone"],
        "generated_at": iso_z(dt.datetime.now(dt.timezone.utc)),
        "phase": ps.get("phase", "A"),
        "rematch": rematch,
        "items": items,
    })

    led = jload(DATA / "completed_topics.json", {"topics": []})
    for it in items:
        led["topics"].append({"topic": it["topic"], "status": "planned", "planned_for": it["publish_at"], "video_id": None})
    jsave(DATA / "completed_topics.json", led)
    log(f"Planned {len(items)} Dojo episodes starting {start}; Sunday Rematch vs {boss['name']}")


if __name__ == "__main__":
    main()
