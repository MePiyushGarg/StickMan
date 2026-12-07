"""Phase 1 - channel audit + brand theme lock.

Writes data/channel_audit.json every run, and config/brand_theme.json once
(then sets locked=true so it is never overwritten).
"""
import datetime as dt

from .common import CONFIG, DATA, channel_cfg, deep_merge, jload, jsave, log
from .llm import generate_json
from .yt_auth import analytics, youtube

DEFAULT_THEME = jload(CONFIG / "brand_theme.json") or {}


def _safe(fn, default):
    try:
        return fn()
    except Exception as e:
        log("analytics call skipped:", str(e)[:200])
        return default


def collect(yt, an):
    ch = yt.channels().list(part="snippet,statistics,brandingSettings,contentDetails", mine=True).execute()
    if not ch.get("items"):
        raise RuntimeError("No channel found for this OAuth token.")
    ch = ch["items"][0]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    pl = _safe(lambda: yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=50).execute(),
               {"items": []})
    ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
    vids = []
    if ids:
        vids = yt.videos().list(part="snippet,statistics,contentDetails", id=",".join(ids)).execute()["items"]
    vids.sort(key=lambda v: int(v["statistics"].get("viewCount", 0)), reverse=True)

    end = dt.date.today()
    start = end - dt.timedelta(days=90)
    q = dict(ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat())
    overall = _safe(lambda: an.reports().query(
        metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained",
        **q).execute(), {})
    geo = _safe(lambda: an.reports().query(
        metrics="views", dimensions="country", sort="-views", maxResults=10, **q).execute(), {})
    return {
        "generated_at": dt.datetime.utcnow().isoformat() + "Z",
        "channel": {
            "id": ch["id"],
            "title": ch["snippet"]["title"],
            "description": ch["snippet"].get("description", ""),
            "keywords": ch.get("brandingSettings", {}).get("channel", {}).get("keywords", ""),
            "stats": ch["statistics"],
        },
        "top_titles": [{"title": v["snippet"]["title"], "views": int(v["statistics"].get("viewCount", 0))}
                       for v in vids[:10]],
        "recent_titles": [v["snippet"]["title"] for v in vids[:20]],
        "last_90d": overall.get("rows", [[]])[0] if overall.get("rows") else None,
        "last_90d_columns": [c["name"] for c in overall.get("columnHeaders", [])],
        "geography": geo.get("rows", []),
        "swipe_away_note": ("The public APIs do not expose Shorts swipe-away rate. "
                            "averageViewPercentage is used as the closest retention proxy."),
    }


SYSTEM = ("You are a YouTube Shorts brand strategist for faceless stickman channels. "
          "Return ONLY valid JSON.")


def propose_theme(audit, cfg):
    prompt = f"""Channel audit: {audit}
Sub-niche: {cfg.get('niche')}
Audience: {cfg.get('audience')}
Requested visual theme (may be empty): {cfg.get('signature_visual_theme')}

Task:
1. "positioning": 3 sentences on what works on this channel vs proven stickman Shorts formats
   (curiosity gaps, 'vs' comparisons, money/psychology stories, relatable 3 AM skits).
2. "options": exactly 3 distinct brand themes. If a requested theme is given, option 1 must follow it.
   Each option has this exact shape:
   {{"name": str,
     "hero": {{"name": str, "accessory": "scarf"|"cap"|"glow_eyes", "stroke_width": 10-18, "head_radius": 60-80, "glow": bool}},
     "palette": {{"background": "#RRGGBB", "grid": "#RRGGBB", "stroke": "#RRGGBB", "accent": "#RRGGBB"}},
     "audio": {{"intro_sfx": "whoosh"|"pop"|"vine_boom"|"ding"|"scribble", "default_mood": "lofi"|"tense"|"funny"|"curious"|"uplifting"|"dark"}}}}
   Palette rule: dark background, high-contrast stroke, ONE vivid accent. Contrast must be strong.
3. "chosen": index (0-2) of the best option for this channel.
Output: {{"positioning": str, "options": [...], "chosen": int}}"""
    return generate_json(SYSTEM, prompt, temperature=0.7)


def main():
    cfg = channel_cfg()
    audit = collect(youtube(), analytics())
    cid = cfg.get("channel_id")
    if cid and cid != audit["channel"]["id"] and not cid.startswith("@"):
        log(f"WARNING: channel_config id {cid} != authorised channel {audit['channel']['id']}")

    existing = jload(CONFIG / "brand_theme.json", {})
    if existing.get("locked"):
        log("Brand theme locked - audit refreshed only.")
        jsave(DATA / "channel_audit.json", audit)
        return

    proposal = propose_theme(audit, cfg)
    audit["positioning"] = proposal.get("positioning")
    audit["theme_options"] = proposal.get("options")
    chosen = proposal["options"][int(proposal.get("chosen", 0))]
    theme = deep_merge(DEFAULT_THEME, chosen)
    theme["locked"] = True
    jsave(CONFIG / "brand_theme.json", theme)
    jsave(DATA / "channel_audit.json", audit)
    log(f"Brand theme locked: {theme['name']}")


if __name__ == "__main__":
    main()
