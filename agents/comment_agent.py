"""Agent 8 - Comment Reply Agent.

Finds new top-level comments on your recent public Shorts and posts short, funny, in-character replies.
Skips: your own comments, threads you already replied to, spam/links/abuse/hate/self-harm, anything the AI is unsure about.

Needs the OAuth scope  https://www.googleapis.com/auth/youtube.force-ssl  in YOUTUBE_REFRESH_TOKEN
(re-mint the token once with that extra scope; see README). Without it the agent logs a clear message and exits 0.

Env: COMMENT_DRY_RUN=1 (print replies, post nothing) | MAX_REPLIES (default 20 per run) | COMMENT_DAYS (default 14)
Ledger: data/replied_comments.json
"""
import os
import re
import sys

from googleapiclient.errors import HttpError

from .common import DATA, channel_cfg, jload, jsave, log, now_utc, parse_iso
from .llm import generate_json

LEDGER = DATA / "replied_comments.json"
SYSTEM = ("You run the comment section of a funny stickman comedy YouTube channel. You reply like a witty, warm human "
          "creator. Return ONLY valid JSON.")
LINK = re.compile(r"(https?://|www\.|\.com\b|t\.me/|whatsapp|telegram|subscribe to my|check my channel)", re.I)


def scrub(s):
    return re.sub(r"(key|token|secret)=[^&\s'\"]+", r"\1=***", str(s), flags=re.I)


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
        except HttpError as e:
            if e.resp.status == 403 and "commentsDisabled" in str(e):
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
            out.append({"thread_id": th["id"], "video": v["title"], "author": top.get("authorDisplayName", ""),
                        "text": text[:500]})
    return out


def write_replies(cfg, cands):
    prompt = f"""Channel: {cfg.get('niche')} | Audience: {cfg.get('audience')}
Reply style: {cfg.get('reply_style', 'witty, warm, short, playful; the voice of the stickman hero; 1-2 emojis max')}

Write a reply for each viewer comment below (id = thread id). Rules:
- 4 to 20 words, specific to what they said, funny but kind, never sarcastic at the viewer's expense.
- Thank people who praise; answer questions briefly; if they suggest a skit idea say you'll consider it.
- Do NOT promise things you can't do, do NOT share links, do NOT ask them to subscribe, do not repeat the same joke twice.
- Vary the wording across replies.
- Return "reply": null for spam, links, hate, harassment, politics/religion arguments, sexual content, self-harm,
  personal data, or anything you are unsure about.
Comments: {[{'id': c['thread_id'], 'video': c['video'], 'author': c['author'], 'comment': c['text']} for c in cands]}
Output: {{"replies": [{{"id": str, "reply": str|null}}]}}"""
    return {r["id"]: r.get("reply") for r in generate_json(SYSTEM, prompt, temperature=0.9).get("replies", [])}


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
    except HttpError as e:
        if e.resp.status in (401, 403):
            log("Comment agent skipped: no permission to read comments. Re-create YOUTUBE_REFRESH_TOKEN with the "
                "'youtube.force-ssl' scope (see README). Details:", scrub(e)[:200])
            return
        raise
    log(f"{len(vids)} recent video(s), {len(cands)} new comment(s) to consider")
    if not cands:
        return
    replies = write_replies(cfg, cands)
    posted = 0
    for c in cands:
        if posted >= limit:
            break
        text = (replies.get(c["thread_id"]) or "").strip()
        if not text or LINK.search(text) or len(text) > 300:
            done.add(c["thread_id"])  # skipped on purpose: do not re-evaluate every run
            continue
        if dry:
            log(f"[dry-run] {c['author']}: {c['text'][:80]!r}\n           -> {text}")
            continue
        try:
            yt.comments().insert(part="snippet", body={"snippet": {"parentId": c["thread_id"],
                                                                  "textOriginal": text}}).execute()
            posted += 1
            done.add(c["thread_id"])
            log(f"replied to {c['author']}: {text}")
        except HttpError as e:
            if e.resp.status == 403:
                log("Reply blocked (403): the token probably lacks the 'youtube.force-ssl' scope.", scrub(e)[:150])
                break
            log("reply failed:", scrub(e)[:150])
    led["ids"] = sorted(done)[-3000:]
    if not dry:
        jsave(LEDGER, led)
    log(f"posted {posted} repl{'y' if posted == 1 else 'ies'}")


if __name__ == "__main__":
    main()
