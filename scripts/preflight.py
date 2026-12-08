"""Real-world checks before rendering. Prints a Markdown report (also to the Actions job summary).
Exit code 1 if a critical dependency (ffmpeg, LLM, YouTube login, speech) is broken."""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
rows, critical_fail = [], False


def add(name, ok, detail, critical=True):
    global critical_fail
    rows.append(f"| {'PASS' if ok else ('FAIL' if critical else 'WARN')} | {name} | {str(detail)[:300]} |")
    if not ok and critical:
        critical_fail = True


def scrub(s):
    for k in ("LLM_API_KEY", "TTS_API_KEY", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        v = os.getenv(k, "")
        if len(v) > 6:
            s = str(s).replace(v, "***")
    import re
    return re.sub(r"(key|token|secret)=[^&\s'\"]+", r"\1=***", str(s), flags=re.I)


add("ffmpeg / ffprobe", bool(shutil.which("ffmpeg") and shutil.which("ffprobe")), "installed")

try:
    from agents.llm import generate_json
    r = generate_json("Return JSON only.", 'Return {"ok": true}', retries=5)
    add("LLM call", bool(r), f"provider={os.getenv('LLM_PROVIDER', 'gemini')} reply={r}")
except Exception as e:
    add("LLM call", False, scrub(e))

try:
    from agents.yt_auth import analytics, youtube
    ch = youtube().channels().list(part="snippet", mine=True).execute()
    items = ch.get("items", [])
    add("YouTube login", bool(items), f"channel: {items[0]['snippet']['title']}" if items else "no channel for this token")
    try:
        import datetime as dt
        e = dt.date.today()
        analytics().reports().query(ids="channel==MINE", startDate=(e - dt.timedelta(days=7)).isoformat(),
                                    endDate=e.isoformat(), metrics="views").execute()
        add("YouTube Analytics", True, "ok", critical=False)
    except Exception as ex:
        add("YouTube Analytics", False, scrub(ex), critical=False)
    try:
        from agents.yt_auth import youtube as _yt
        v = _yt().videos().list(part="id", chart="mostPopular", maxResults=1, regionCode="US").execute()
        c = _yt().commentThreads().list(part="id", videoId=v["items"][0]["id"], maxResults=1).execute()
        add("Comment permission", True, "token can read comments (replies need youtube.force-ssl)", critical=False)
    except Exception as ex:
        add("Comment permission", False, scrub(ex)[:200] + "  -> re-create the refresh token with the youtube.force-ssl scope", critical=False)
except Exception as e:
    add("YouTube login", False, scrub(e))

try:
    from agents.common import theme
    from agents.voice_agent import tts_edge
    v = theme()["audio"]["voice"]
    out = os.path.join(tempfile.mkdtemp(), "t.mp3")
    words = tts_edge("Testing the voice. One two three four five.", out, v["edge_voice"], v.get("edge_rate", "+0%"))
    size = os.path.getsize(out)
    add("Speech (Edge-TTS)", size > 2000, f"{size} bytes audio, {len(words)} timed words")
except Exception as e:
    add("Speech (Edge-TTS)", False, scrub(e) + "  -> set repo variable TTS_PROVIDER=elevenlabs and secret TTS_API_KEY if Edge is blocked")

try:
    from agents.common import DATA, jload
    items = jload(DATA / "weekly_schedule.json", {"items": []})["items"]
    from collections import Counter
    add("Weekly plan", len(items) > 0, f"{len(items)} items {dict(Counter(i['status'] for i in items))}", critical=False)
except Exception as e:
    add("Weekly plan", False, scrub(e), critical=False)

report = "## Preflight\n\n| Result | Check | Detail |\n|---|---|---|\n" + "\n".join(rows) + "\n"
print(report)
if os.getenv("GITHUB_STEP_SUMMARY"):
    open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(report + "\n")
sys.exit(1 if critical_fail else 0)
