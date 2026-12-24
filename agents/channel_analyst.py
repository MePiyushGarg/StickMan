"""Phase 1 - channel audit + locked brand theme safeguard."""
import datetime as dt

from .common import CONFIG, DATA, channel_cfg, deep_merge, jload, jsave, log
from .llm import generate_json
from .yt_auth import analytics, youtube

DEFAULT_THEME = jload(CONFIG / "brand_theme.json", {}) or {}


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
        "swipe_away_note": "Public APIs do not expose Shorts swipe-away rate; averageViewPercentage is used as proxy.",
    }


def main():
    cfg = channel_cfg()
    audit = collect(youtube(), analytics())
    cid = cfg.get("channel_id")
    if cid and cid != audit["channel"]["id"] and not cid.startswith("@"):
        log(f"WARNING: channel_config id {cid} != authorised channel {audit['channel']['id']}")
    jsave(DATA / "channel_audit.json", audit)
    existing = jload(CONFIG / "brand_theme.json", {}) or {}
    if existing.get("locked"):
        log("Brand theme locked (Noir Dojo Blueprint) — audit refreshed only.")
        return
    merged = deep_merge(DEFAULT_THEME, {"locked": True})
    jsave(CONFIG / "brand_theme.json", merged)
    log("Brand theme locked:", merged.get("name"))


if __name__ == "__main__":
    main()
