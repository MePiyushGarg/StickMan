"""Agent 8 - Comment Reply & Rival Voting Agent.

Replies in Stick Riot's calm warrior-mentor voice AND scans viewer comments against
config/rivals.json vote_aliases to tally next week's community-chosen opponents in data/rival_votes.json.
"""
import os
import re


from .common import DATA, channel_cfg, iso_z, jload, jsave, log, now_utc, parse_iso, rivals_db
from .llm import generate_json

LEDGER = DATA / "replied_comments.json"
VOTES_FILE = DATA / "rival_votes.json"
SYSTEM = (
    "You run the comment section for Stick Riot, a stoic anime-style stickman martial-arts and "
    "self-discipline channel. Calm, grounded, respectful, encouraging. Return ONLY valid JSON."
)
LINK = re.compile(r"(https?://|www\.|\.com\b|t\.me/|whatsapp|telegram|subscribe to my|check my channel)", re.I)


def scrub(s):
    return re.sub(r"(key|token|secret)=[^&\s'\"]+", r"\1=***", str(s), flags=re.I)


def detect_rival_votes(text, rv_db=None):
    """Return matching rival_ids mentioned in a viewer comment."""
    db = rv_db if rv_db is not None else rivals_db()
    low = str(text or "").lower()
    hits = []
    for rid, info in db.items():
        terms = [rid.replace("_", " "), info.get("name", "").lower()] + [a.lower() for a in (info.get("vote_aliases") or [])]
        for term in terms:
            if term and re.search(rf"\b{re.escape(term)}\b", low):
                hits.append(rid)
                break
    return hits


def tally_votes(comments, votes_data=None, rv_db=None):
    vd = dict(votes_data or jload(VOTES_FILE, {"votes": {}, "counted_comment_ids": []}))
    counts = dict(vd.get("votes") or {})
    counted = set(vd.get("counted_comment_ids") or [])
    new_hits = 0
    for c in comments:
        tid = c.get("thread_id")
        if tid in counted:
            continue
        for rid in detect_rival_votes(c.get("text", ""), rv_db):
            counts[rid] = int(counts.get(rid, 0)) + 1
            new_hits += 1
        if tid:
            counted.add(tid)
    vd["votes"] = counts
    vd["counted_comment_ids"] = sorted(counted)[-3000:]
    vd["updated_at"] = iso_z(now_utc())
    return vd, new_hits


def recent_videos(yt, days):
    ch = yt.channels().list(part="contentDetails,snippet", mine=True).execute()["items"][0]
    pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    cutoff = now_utc().timestamp() - days * 86400
    ids = [i["contentDetails"]["videoId"]
           for i in yt.playlistItems().list(part="contentDetails", playlistId=pl, maxResults=50).execute()["items"]]
    vids = []
    for k in range(0, len(ids), 50):
        for v in yt.videos().list(part="snippet,status,statistics", id=",".join(ids[k:k + 50])).execute()["items"]:
            if v["status"].get("privacyStatus") == "public" and parse_iso(v["snippet"]["publishedAt"]).timestamp() >= cutoff:
                vids.append({"id": v["id"], "title": v["snippet"]["title"]})
    return ch["id"], vids


def candidates(yt, own_id, vids, done):
    out = []
    for v in vids:
        try:
            r = yt.commentThreads().list(part="snippet", videoId=v["id"], order="time", maxResults=50,
                                         textFormat="plainText").execute()
        except Exception as e:
            if type(e).__name__ != 'HttpError': raise
            if getattr(getattr(e, 'resp', None), 'status', 0) == 403 and "commentsDisabled" in str(e):
                continue
            raise
        for th in r.get("items", []):
            sn = th["snippet"]
            top = sn["topLevelComment"]["snippet"]
            author = (top.get("authorChannelId") or {}).get("value")
            if author == own_id or th["id"] in done or sn.get("totalReplyCount", 0) > 0:
                continue
            text = top.get("textDisplay", "").strip()
            if not text or LINK.search(text):
                continue
            out.append({"thread_id": th["id"], "video": v["title"], "author": top.get("authorDisplayName", ""), "text": text[:500]})
    return out


def write_replies(cfg, cands):
    prompt = f"""Channel: {cfg.get('niche')} | Audience: {cfg.get('audience')}
Reply style: {cfg.get('reply_style')}

Rules:
- 4 to 20 words, calm, grounded, motivating — sound like RIOT's dojo mentor. 0-1 emoji max.
- If a viewer suggests a weakness (like Procrastination, Ego, Fear, Doubt), tell them it's logged for the next battle.
- No links, no asking to subscribe, no spammy hype.
- Return "reply": null for spam, abuse, hate, politics, self-harm, or unsafe content.
Comments: {[{'id': c['thread_id'], 'video': c['video'], 'author': c['author'], 'comment': c['text']} for c in cands]}
Output: {{"replies": [{{"id": str, "reply": str|null}}]}}"""
    return {r["id"]: r.get("reply") for r in generate_json(SYSTEM, prompt, temperature=0.8).get("replies", [])}


def main():
    from .yt_auth import youtube
    yt = youtube()
    cfg = channel_cfg()
    dry = bool(os.getenv("COMMENT_DRY_RUN"))
    limit = int(os.getenv("MAX_REPLIES", "20"))
    led = jload(LEDGER, {"ids": []})
    done = set(led["ids"])

    try:
        own_id, vids = recent_videos(yt, int(os.getenv("COMMENT_DAYS", "14")))
        cands = candidates(yt, own_id, vids, done)[:limit * 2]
    except Exception as e:
        if type(e).__name__ != 'HttpError': raise
        if getattr(getattr(e, 'resp', None), 'status', 0) in (401, 403):
            log("Comment agent skipped (missing youtube.force-ssl scope or expired token):", scrub(e)[:200])
            return
        raise
    log(f"{len(vids)} recent video(s), {len(cands)} new comment(s)")
    if not cands:
        return

    vd, new_votes = tally_votes(cands)
    if new_votes:
        log(f"Tallied {new_votes} viewer rival vote(s)")
    if not dry:
        jsave(VOTES_FILE, vd)

    replies = write_replies(cfg, cands)
    posted = 0
    for c in cands:
        if posted >= limit:
            break
        text = (replies.get(c["thread_id"]) or "").strip()
        if not text or LINK.search(text) or len(text) > 300:
            done.add(c["thread_id"])
            continue
        if dry:
            log(f"[dry-run] {c['author']}: {c['text'][:80]!r} -> {text}")
            continue
        try:
            yt.comments().insert(part="snippet", body={"snippet": {"parentId": c["thread_id"], "textOriginal": text}}).execute()
            posted += 1
            done.add(c["thread_id"])
            log(f"replied to {c['author']}: {text}")
        except Exception as e:
            if type(e).__name__ != 'HttpError': raise
            if getattr(getattr(e, 'resp', None), 'status', 0) == 403:
                log("Reply blocked (403): check youtube.force-ssl scope.", scrub(e)[:150])
                break
            log("reply failed:", scrub(e)[:150])
    led["ids"] = sorted(done)[-3000:]
    if not dry:
        jsave(LEDGER, led)
    log(f"posted {posted} repl{'y' if posted == 1 else 'ies'}")


if __name__ == "__main__":
    main()
