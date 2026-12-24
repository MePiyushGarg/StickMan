"""Phase 4 - two-phase peak-time optimiser.

  python -m agents.peak_time_optimizer --snapshot    # log view counts of recent uploads (velocity)
  python -m agents.peak_time_optimizer --calibrate   # Phase A stays on baseline; Phase B recalibrates

IMPORTANT API LIMIT: the YouTube Analytics API has NO hour-of-day dimension (that chart exists only in
Studio). Peak windows are therefore inferred from *publish-hour performance*: each recent video's
views/day and watch-minutes/day are bucketed by the local hour it went live, shrunk toward the channel
mean so thin buckets don't win by luck. The best buckets become the peak windows; uploads are then
scheduled `lead_minutes` (default 30) before each window.
"""
import datetime as dt
import sys
from collections import defaultdict

from .common import CONFIG, DATA, iso_z, jload, jsave, local_tz, log, now_utc, parse_iso, posting

MIN_VIDEOS = 9          # need at least this many analysed videos to trust the data
MIN_GAP_HOURS = 3       # peak windows must be spread out


def fmt(minutes):
    minutes %= 1440
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def recent_uploads(yt, days):
    ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    cutoff = now_utc() - dt.timedelta(days=days)
    ids, token = [], None
    while True:
        r = yt.playlistItems().list(part="contentDetails", playlistId=pl, maxResults=50, pageToken=token).execute()
        stop = False
        for i in r["items"]:
            pub = parse_iso(i["contentDetails"]["videoPublishedAt"]) if i["contentDetails"].get("videoPublishedAt") else None
            if pub and pub < cutoff:
                stop = True
                continue
            ids.append(i["contentDetails"]["videoId"])
        token = r.get("nextPageToken")
        if stop or not token or len(ids) >= 200:
            break
    out = []
    for k in range(0, len(ids), 50):
        for v in yt.videos().list(part="snippet,status,statistics", id=",".join(ids[k:k + 50])).execute()["items"]:
            if v["status"].get("privacyStatus") != "public":
                continue
            pub = parse_iso(v["snippet"]["publishedAt"])
            if pub >= cutoff:
                out.append({"id": v["id"], "published": pub, "views": int(v["statistics"].get("viewCount", 0))})
    return out


def snapshot():
    from .yt_auth import youtube
    vids = recent_uploads(youtube(), 3)
    log_ = jload(DATA / "velocity_log.json", {"snapshots": []})
    now = iso_z(now_utc())
    for v in vids:
        age_h = (now_utc() - v["published"]).total_seconds() / 3600
        log_["snapshots"].append({"video_id": v["id"], "at": now, "age_hours": round(age_h, 1), "views": v["views"]})
    log_["snapshots"] = log_["snapshots"][-1500:]
    jsave(DATA / "velocity_log.json", log_)
    log(f"snapshot: {len(vids)} videos")


def calibrate():
    ps = posting()
    tz = local_tz()
    today = dt.datetime.now(tz).date()
    first = ps.get("experiment_start") or ps.get("first_publish_date")
    if not first or (today - dt.date.fromisoformat(first)).days < 28:
        ps["phase"] = "A"
        ps["updated_at"] = iso_z(now_utc())
        jsave(CONFIG / "posting_schedule.json", ps)
        log("Phase A (cold start): keeping baseline slots", [s["local_time"] for s in ps["slots"]])
        return

    from .yt_auth import analytics, youtube
    yt, an = youtube(), analytics()
    vids = [v for v in recent_uploads(yt, 28) if (now_utc() - v["published"]).days >= 2]
    if len(vids) < MIN_VIDEOS:
        ps["phase"] = "B"
        log(f"Only {len(vids)} usable videos (<{MIN_VIDEOS}); keeping current slots")
        jsave(CONFIG / "posting_schedule.json", ps)
        return

    start = min(v["published"] for v in vids).date().isoformat()
    metrics = {}
    for k in range(0, len(vids), 400):
        ids = ",".join(v["id"] for v in vids[k:k + 400])
        r = an.reports().query(ids="channel==MINE", startDate=start, endDate=today.isoformat(),
                               metrics="views,estimatedMinutesWatched", dimensions="video",
                               filters=f"video=={ids}", sort="-views", maxResults=200).execute()
        for row in r.get("rows", []):
            metrics[row[0]] = (row[1], row[2])

    rows = []
    for v in vids:
        views, mins = metrics.get(v["id"], (v["views"], 0))
        age = max(1.0, (now_utc() - v["published"]).total_seconds() / 86400)
        loc = v["published"].astimezone(tz)
        bucket = (loc.hour + (1 if loc.minute >= 30 else 0)) % 24  # 08:30 publish -> targets the 09:00 window
        rows.append((bucket, views / age, mins / age))
    mv = sum(r[1] for r in rows) / len(rows) or 1.0
    mm = sum(r[2] for r in rows) / len(rows) or 1.0
    by = defaultdict(list)
    for b, v, m in rows:
        by[b].append(0.5 * v / mv + 0.5 * m / mm)
    scored = []
    for b, s in by.items():
        shrunk = (sum(s) + 1.0) / (len(s) + 1)  # Bayesian shrinkage toward the mean (=1.0)
        scored.append({"hour_local": b, "score": round(shrunk, 3), "videos": len(s)})
    scored.sort(key=lambda x: x["score"], reverse=True)

    peaks = []
    for c in scored:
        if all(min(abs(c["hour_local"] - p["hour_local"]), 24 - abs(c["hour_local"] - p["hour_local"])) >= MIN_GAP_HOURS
               for p in peaks):
            peaks.append(c)
        if len(peaks) == 3:
            break
    if len(peaks) < 3:  # top up from the baseline windows
        for t in ps["baseline_slots"]:
            h = (int(t[:2]) + (1 if int(t[3:]) >= 30 else 0)) % 24
            if len(peaks) < 3 and all(min(abs(h - p["hour_local"]), 24 - abs(h - p["hour_local"])) >= MIN_GAP_HOURS for p in peaks):
                peaks.append({"hour_local": h, "score": 0.0, "videos": 0})
    peaks.sort(key=lambda p: p["hour_local"])

    lead = ps.get("lead_minutes", 30)
    ps["history"] = (ps.get("history", []) + [{"at": iso_z(now_utc()), "slots": ps["slots"],
                                              "peak_windows": ps.get("peak_windows", [])}])[-12:]
    ps["peak_windows"] = peaks
    ps["slots"] = [{"slot": i + 1, "local_time": fmt(p["hour_local"] * 60 - lead)} for i, p in enumerate(peaks)]
    ps.update(phase="B", source="analytics", updated_at=iso_z(now_utc()))
    jsave(CONFIG / "posting_schedule.json", ps)
    log("Phase B: peak hours", [p["hour_local"] for p in peaks], "-> slots", [s["local_time"] for s in ps["slots"]])


if __name__ == "__main__":
    if "--snapshot" in sys.argv:
        snapshot()
    if "--calibrate" in sys.argv or len(sys.argv) == 1:
        calibrate()
